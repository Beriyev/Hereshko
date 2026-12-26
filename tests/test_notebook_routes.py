import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch
from uuid import UUID

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api import routes_chat
from app.api.routes_notebooks import router
from app.clients.weaviate_client import get_weaviate_service
from app.core.exceptions import IngestionError
from app.core.normalization import Document, SourceType
from app.storage import database, persistence, prepared_sources


class NotebookRouteTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        path = root / "notebooks.db"
        self.prepared_root = root / "prepared_sources"
        self.persist_root = root / "persist"
        for module, name, location in (
            (prepared_sources, "PREPARED_SOURCES_DIR", self.prepared_root),
            (persistence, "persist_dir", self.persist_root),
        ):
            directory_patch = patch.object(module, name, location)
            directory_patch.start()
            self.addCleanup(directory_patch.stop)
        connections = []

        def test_connection():
            connection = sqlite3.connect(path, check_same_thread=False)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            connections.append(connection)
            return connection

        connection_patch = patch.object(database, "get_connection", side_effect=test_connection)
        connection_patch.start()
        self.addCleanup(connection_patch.stop)
        self.addCleanup(lambda: [connection.close() for connection in connections])
        cache_patch = patch.dict(database.notebook_summaries, {}, clear=True)
        cache_patch.start()
        self.addCleanup(cache_patch.stop)
        database.init_db()
        app = FastAPI()
        app.include_router(router)
        self.weaviate = Mock()
        app.dependency_overrides[get_weaviate_service] = lambda: self.weaviate
        self.client = TestClient(app)
        self.addCleanup(self.client.close)

    def create(self, title="Test notebook"):
        response = self.client.post("/notebooks", json={"title": title})
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def add_source(self, notebook_id, document_id):
        database.save_source(Document(
            document_id=document_id, notebook_id=notebook_id, title="Test source",
            content="Synthetic test text", source_type=SourceType.TXT,
            source_identifier="test.txt", ingested_at=datetime.now(timezone.utc), raw_metadata={},
        ))

    def test_create_returns_uuid_dates_and_persists_notebook(self):
        notebook = self.create("  My notebook  ")
        self.assertEqual(notebook["title"], "My notebook")
        self.assertEqual(UUID(notebook["notebook_id"]).version, 4)
        self.assertEqual(notebook["source_count"], 0)
        for field in ("created_at", "updated_at"):
            self.assertIsNotNone(datetime.fromisoformat(notebook[field]).tzinfo)
        fetched = self.client.get(f'/notebooks/{notebook["notebook_id"]}')
        self.assertEqual(fetched.status_code, 200)
        self.assertEqual(fetched.json(), notebook)

    def test_same_title_creates_separate_notebooks(self):
        first = self.create()
        second = self.create()
        self.assertNotEqual(first["notebook_id"], second["notebook_id"])

    def test_invalid_titles_are_rejected_without_inserting(self):
        before = self.client.get("/notebooks").json()
        for title in ("", "   ", "x" * 121):
            with self.subTest(title=title):
                response = self.client.post("/notebooks", json={"title": title})
                self.assertEqual(response.status_code, 400)
        self.assertEqual(self.client.get("/notebooks").json(), before)

    def test_missing_title_is_rejected_and_max_length_is_accepted(self):
        self.assertEqual(self.client.post("/notebooks", json={}).status_code, 422)
        self.assertEqual(len(self.create("x" * 120)["title"]), 120)

    def test_list_includes_empty_notebooks_and_separate_source_counts(self):
        empty = self.create("Empty")
        populated = self.create("Populated")
        self.add_source(populated["notebook_id"], "source-a")
        self.add_source(populated["notebook_id"], "source-b")
        response = self.client.get("/notebooks")
        self.assertEqual(response.status_code, 200)
        notebooks = {item["notebook_id"]: item for item in response.json()["notebooks"]}
        self.assertEqual(notebooks[empty["notebook_id"]]["source_count"], 0)
        self.assertEqual(notebooks[populated["notebook_id"]]["source_count"], 2)
        database.delete_source("source-a", populated["notebook_id"])
        notebooks = {item["notebook_id"]: item for item in self.client.get("/notebooks").json()["notebooks"]}
        self.assertEqual(notebooks[populated["notebook_id"]]["source_count"], 1)

    def test_empty_database_returns_empty_list(self):
        with database.get_connection() as connection:
            connection.execute("DELETE FROM notebooks WHERE notebook_id = ?", ("nb-1",))
        response = self.client.get("/notebooks")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"notebooks": []})

    def test_list_is_ordered_by_latest_update(self):
        database.save_notebook("old", "Old", "2020-01-01T00:00:00+00:00", "2020-01-01T00:00:00+00:00")
        database.save_notebook("new", "New", "2030-01-01T00:00:00+00:00", "2030-01-01T00:00:00+00:00")
        response = self.client.get("/notebooks")
        ids = [notebook["notebook_id"] for notebook in response.json()["notebooks"]]
        self.assertEqual(ids[0], "new")
        self.assertEqual(ids[-1], "old")

    def test_created_notebook_can_be_renamed(self):
        notebook = self.create()
        response = self.client.patch(f'/notebooks/{notebook["notebook_id"]}', json={"title": "Renamed"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["title"], "Renamed")
        self.assertEqual(response.json()["source_count"], 0)

    def test_list_sessions_returns_only_sessions_in_the_notebook(self):
        notebook_id = self.create("Biology")["notebook_id"]
        other_id = self.create("Physics")["notebook_id"]
        review = database.create_chat_session(notebook_id, "Review", [])
        chapter = database.create_chat_session(notebook_id, "chapter one", [])
        database.create_chat_session(other_id, "Other session", [])

        response = self.client.get(f"/notebooks/{notebook_id}/sessions")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"sessions": [
            {"notebook_id": notebook_id, "session_id": chapter, "name": "chapter one"},
            {"notebook_id": notebook_id, "session_id": review, "name": "Review"},
        ]})

    def test_list_sessions_distinguishes_empty_and_missing_notebooks(self):
        notebook_id = self.create("Empty")["notebook_id"]
        empty = self.client.get(f"/notebooks/{notebook_id}/sessions")
        missing = self.client.get("/notebooks/missing/sessions")
        self.assertEqual(empty.status_code, 200)
        self.assertEqual(empty.json(), {"sessions": []})
        self.assertEqual(missing.status_code, 404)

    def test_create_open_and_record_session(self):
        notebook_id = self.create()["notebook_id"]
        other_id = self.create()["notebook_id"]
        self.add_source(notebook_id, "source-a")
        self.add_source(other_id, "source-b")
        sessions = f"/notebooks/{notebook_id}/sessions"
        invalid = self.client.post(sessions, json={"name": "Review", "source_ids": ["source-b"]})
        self.assertEqual(invalid.status_code, 400)
        created = self.client.post(sessions, json={"name": " Review ", "source_ids": ["source-a"]})
        self.assertEqual(created.status_code, 201, created.text)
        session_id = created.json()["session_id"]
        path = f"{sessions}/{session_id}"
        self.assertEqual(self.client.get(path).json()["source_ids"], ["source-a"])
        self.assertEqual(self.client.get(f"/notebooks/{other_id}/sessions/{session_id}").status_code, 404)

        self.client.app.include_router(routes_chat.router)

        async def answer(request):
            yield {"type": "done", "response": {"answer": "Reply", "sources": [{"marker": 1}], "images": {}}}

        with patch.object(routes_chat, "l0", answer):
            response = self.client.post("/chat/l0", json={
                "notebook_id": notebook_id, "session_id": session_id, "query": "Original prompt",
            })
        self.assertEqual(json.loads(response.text)["type"], "done")
        detail = self.client.get(path).json()
        self.assertEqual(detail["name"], "Review")
        self.assertEqual([(row["position"], row["content"]) for row in detail["messages"]],
                         [(1, "Original prompt"), (2, "Reply")])
        self.assertEqual(detail["messages"][1]["metadata"]["sources"], [{"marker": 1}])

        second = database.create_chat_session(notebook_id, "Other review", ["source-a"])
        other_session = database.create_chat_session(other_id, "Other notebook", ["source-b"])
        self.assertEqual(self.client.delete(f"/notebooks/{notebook_id}/sources/source-a").status_code, 200)
        self.weaviate.delete_document_chunks.assert_called_once_with(document_id="source-a")
        self.assertEqual(self.client.get(path).json()["source_ids"], [])
        self.assertEqual(self.client.get(path).json()["messages"], detail["messages"])
        self.assertEqual(database.get_session_source_ids(notebook_id, second), [])
        self.assertEqual(database.get_session_source_ids(other_id, other_session), ["source-b"])

        database.save_exchange(notebook_id, session_id, "Original prompt", "Reply")
        self.assertEqual(self.client.delete(f"/notebooks/{other_id}/sessions/{session_id}").status_code, 404)
        self.assertEqual(self.client.delete(path).status_code, 200)
        self.assertEqual(self.client.get(path).status_code, 404)
        self.assertEqual(database.get_window(notebook_id, session_id), [])
        self.assertEqual(database.get_session_messages(notebook_id, session_id), [])
        self.assertEqual([row["session_id"] for row in self.client.get(sessions).json()["sessions"]], [second])

    def test_delete_all_sources_detaches_them_from_every_session(self):
        notebook_id = self.create()["notebook_id"]
        self.add_source(notebook_id, "source-a")
        self.add_source(notebook_id, "source-b")
        first = database.create_chat_session(notebook_id, "First", ["source-a", "source-b"])
        second = database.create_chat_session(notebook_id, "Second", ["source-b"])

        response = self.client.delete(f"/notebooks/{notebook_id}/sources")
        self.assertEqual(response.json(), {"status": "deleted", "deleted_count": 2})
        self.assertEqual(database.get_session_source_ids(notebook_id, first), [])
        self.assertEqual(database.get_session_source_ids(notebook_id, second), [])

    def test_delete_removes_notebook_and_its_sources_and_chat(self):
        notebook_id = self.create()["notebook_id"]
        self.add_source(notebook_id, "test-source")
        database.save_exchange(notebook_id, "test-session", "Question", "Answer")
        for source_id, owner in (("test-source", notebook_id), ("unindexed", notebook_id), ("other", "nb-1")):
            prepared = self.prepared_root / source_id
            prepared.mkdir(parents=True)
            (prepared / "source.json").write_text(json.dumps({"notebook_id": owner}), encoding="utf-8")
            (prepared / "upload.txt").write_text("upload", encoding="utf-8")
            persisted = self.persist_root / source_id / "images"
            persisted.mkdir(parents=True)
            (persisted / "description.txt").write_text("description", encoding="utf-8")

        response = self.client.delete(f"/notebooks/{notebook_id}")

        self.assertEqual(response.status_code, 200, response.text)
        self.weaviate.delete_notebook_chunks.assert_called_once_with(notebook_id)
        self.assertEqual(self.client.get(f"/notebooks/{notebook_id}").status_code, 404)
        self.assertEqual(database.list_sources(notebook_id), [])
        self.assertEqual(database.get_window(notebook_id, "test-session"), [])
        self.assertEqual(self.client.get("/notebooks/nb-1").status_code, 200)
        for root in (self.prepared_root, self.persist_root):
            self.assertEqual([path.name for path in root.iterdir()], ["other"])

    def test_index_failure_keeps_notebook_and_retry_can_delete_it(self):
        self.weaviate.delete_notebook_chunks.side_effect = IngestionError("Index unavailable")
        self.assertEqual(self.client.delete("/notebooks/nb-1").status_code, 500)
        self.assertEqual(self.client.get("/notebooks/nb-1").status_code, 200)

        self.weaviate.delete_notebook_chunks.side_effect = None
        self.assertEqual(self.client.delete("/notebooks/nb-1").status_code, 200)
        database.init_db()
        self.assertEqual(self.client.get("/notebooks/nb-1").status_code, 404)


if __name__ == "__main__":
    unittest.main()
