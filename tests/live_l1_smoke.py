import gc
import tempfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.clients.weaviate_client import get_weaviate_service
from app.main import app
from app.storage import database, persistence, prepared_sources
from app.api import routes_extraction


def main() -> None:
    source_id = None
    overview_failed = False
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as temporary:
        root = Path(temporary)
        with patch.object(database, "DATABASE_PATH", root / "test.db"), \
             patch.object(prepared_sources, "PREPARED_SOURCES_DIR", root / "prepared"), \
             patch.object(routes_extraction, "PREPARED_SOURCES_DIR", root / "prepared"), \
             patch.object(persistence, "persist_dir", root / "persist"):
            with TestClient(app, raise_server_exceptions=False) as client:
                try:
                    notebook = client.post("/notebooks", json={"title": "L1 smoke test"})
                    notebook.raise_for_status()
                    notebook_id = notebook.json()["notebook_id"]
                    session_id = "live-smoke-test"
                    print("Notebook created", flush=True)

                    text = (
                        "The imaginary Marigold research project studies ocean tides. "
                        "Its lead scientist is Mira Chen. The project uses blue sensors "
                        "to measure water levels every fifteen minutes."
                    )
                    upload = client.post(
                        "/sources/prepared/upload",
                        data={"notebook_id": notebook_id},
                        files={"file": ("marigold.txt", text.encode("utf-8"), "text/plain")},
                    )
                    upload.raise_for_status()
                    source_id = upload.json()["source_id"]
                    extraction = client.post(f"/sources/prepared/{source_id}/extract")
                    extraction.raise_for_status()
                    print("Source uploaded, extracted, and indexed", flush=True)

                    overview = client.post(f"/notebooks/{notebook_id}/summary", params={"session_id": session_id})
                    if not overview.is_success:
                        print(f"Overview failed: {overview.status_code} {overview.text}", flush=True)
                        overview_failed = True
                    if overview.is_success:
                        if not overview.json().get("summary"):
                            raise RuntimeError("Notebook overview was empty")
                        cached = client.get(f"/notebooks/{notebook_id}/summary", params={"session_id": session_id})
                        cached.raise_for_status()
                        if cached.json()["summary"] != overview.json()["summary"]:
                            raise RuntimeError("Saved notebook overview did not match")
                        print("Notebook overview generated and loaded", flush=True)

                    response = client.post("/chat/l1", json={
                        "notebook_id": notebook_id,
                        "session_id": session_id,
                        "query": "Who leads the Marigold research project? Cite the source.",
                    })
                    response.raise_for_status()
                    answer = response.json()
                    if "mira" not in answer["answer"].lower() or not answer["sources"]:
                        raise RuntimeError(f"Unexpected first answer: {answer}")
                    print("L1 answer and citation returned", flush=True)

                    followup = client.post("/chat/l1", json={
                        "notebook_id": notebook_id,
                        "session_id": session_id,
                        "query": "What does her project measure, and how often?",
                    })
                    followup.raise_for_status()
                    result = followup.json()
                    if not result.get("answer") or len(database.get_window(notebook_id, session_id)) != 2:
                        raise RuntimeError("Follow-up or conversation memory failed")
                    print("Follow-up answered and both exchanges saved", flush=True)
                finally:
                    if source_id:
                        get_weaviate_service().delete_document_chunks(source_id)
                        print("Temporary Weaviate chunks removed", flush=True)
                if overview_failed:
                    raise RuntimeError("The notebook overview failed during the live test.")
            gc.collect()


if __name__ == "__main__":
    main()
