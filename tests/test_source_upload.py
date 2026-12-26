import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient

from app.api import routes_extraction
from app.main import app
from app.storage import persistence, prepared_sources


class SourceUploadTests(unittest.TestCase):
    def test_youtube_url_is_prepared_and_extracted(self):
        oembed_url = "https://www.youtube.com/oembed"
        video_metadata = httpx.Response(200, json={"title": "Example lecture"}, request=httpx.Request("GET", oembed_url))
        completion = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({
            "segments": [{"start_seconds": 0, "end_seconds": 12, "explanation": "First topic."}],
        })))])
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            prepared = root / "prepared"
            with patch.object(prepared_sources, "PREPARED_SOURCES_DIR", prepared), \
                 patch.object(routes_extraction, "PREPARED_SOURCES_DIR", prepared), \
                 patch.object(persistence, "persist_dir", root / "persist"), \
                 patch("app.api.routes_source_upload.get_notebook", return_value={"notebook_id": "nb-1"}), \
                 patch.dict(app.dependency_overrides, {routes_extraction.get_weaviate_service: lambda: None}), \
                 patch.object(routes_extraction, "index_document") as index, \
                 patch.object(routes_extraction, "save_source") as save, \
                 patch.object(routes_extraction.mode_b.httpx, "get", return_value=video_metadata) as metadata, \
                 patch.object(routes_extraction.mode_b.openrouter_client.chat.completions, "create", return_value=completion) as create:
                client = TestClient(app)
                response = client.post("/sources/prepared/youtube", data={
                    "url": "https://youtu.be/dQw4w9WgXcQ?t=30", "notebook_id": "nb-1",
                })
                self.assertEqual(response.status_code, 201, response.text)
                record = response.json()
                source_id = record["source_id"]
                directory = prepared / source_id
                self.assertEqual({path.name for path in directory.iterdir()}, {"source.json"})
                self.assertEqual(record["source_type"], "youtube")
                self.assertEqual(record["url"], "https://youtu.be/dQw4w9WgXcQ?t=30")

                response = client.post(f"/sources/prepared/{source_id}/extract")
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["title"], "Example lecture")
                document = persistence.load_document(source_id)
                self.assertEqual(document.title, "Example lecture")
                self.assertEqual(document.video_segments[0].end_seconds, 12)
                metadata.assert_called_once_with(oembed_url, params={"url": record["url"], "format": "json"}, timeout=5.0)
                save.assert_called_once_with(document)
                index.assert_awaited_once()
                video_part = create.call_args.kwargs["messages"][1]["content"][1]
                self.assertEqual(video_part["video_url"]["url"], record["url"])

                response = client.post("/sources/prepared/youtube", data={
                    "url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ", "notebook_id": "nb-1", "transcript": "true",
                })
                transcript_record = response.json()
                self.assertEqual(response.status_code, 201, response.text)
                self.assertTrue(transcript_record["transcript"])
                transcript_id = transcript_record["source_id"]
                track = SimpleNamespace(fetch=lambda: [
                    SimpleNamespace(text="Second caption", start=65.0, duration=2.5),
                    SimpleNamespace(text="First caption", start=0.0, duration=4.0),
                ])
                with patch.object(routes_extraction.mode_b.YouTubeTranscriptApi, "list", return_value=[track]) as tracks:
                    response = client.post(f"/sources/prepared/{transcript_id}/extract")
                self.assertEqual(response.status_code, 200, response.text)
                tracks.assert_called_once_with("dQw4w9WgXcQ")
                document = persistence.load_document(transcript_id)
                self.assertEqual(document.content, "First caption\n\nSecond caption")
                self.assertEqual(document.blocks[1].locations[0].timestamp_seconds, 65.0)
                self.assertEqual(document.video_segments[1].end_seconds, 67.5)
                self.assertEqual(document.source_type.value, "youtube")
                index.assert_awaited_with(document, None)
                save.assert_called_with(document)
                create.assert_called_once()

                with patch.object(routes_extraction.mode_b.YouTubeTranscriptApi, "list", return_value=[]):
                    response = client.post(f"/sources/prepared/{transcript_id}/extract")
                self.assertEqual(response.status_code, 400)
                self.assertIn("Turn off Transcript", response.json()["detail"])
                create.assert_called_once()

    def test_youtube_rejects_invalid_links(self):
        with tempfile.TemporaryDirectory() as temp_dir, \
             patch.object(prepared_sources, "PREPARED_SOURCES_DIR", Path(temp_dir)), \
             patch("app.api.routes_source_upload.get_notebook", return_value={"notebook_id": "nb-1"}):
            client = TestClient(app)
            for url in ("https://youtube.com.example/watch?v=dQw4w9WgXcQ", "ftp://www.youtube.com/watch?v=dQw4w9WgXcQ"):
                with self.subTest(url=url):
                    response = client.post("/sources/prepared/youtube", data={"url": url, "notebook_id": "nb-1"})
                    self.assertEqual(response.status_code, 400)
            self.assertEqual(list(Path(temp_dir).iterdir()), [])

    def test_website_is_scraped_and_stored(self):
        page = {"title": "Example", "url": "https://example.com/", "content": "Page text"}
        with tempfile.TemporaryDirectory() as temp_dir, \
             patch.object(prepared_sources, "PREPARED_SOURCES_DIR", Path(temp_dir)), \
             patch("app.api.routes_source_upload.get_notebook", return_value={"notebook_id": "nb-1"}), \
             patch("app.api.routes_source_upload.scrape", new_callable=AsyncMock, return_value=page) as scraper:
            response = TestClient(app).post("/sources/prepared/website", data={"url": page["url"], "notebook_id": "nb-1"})
            self.assertEqual(response.status_code, 201)
            record = response.json()
            saved = Path(temp_dir) / record["source_id"] / record["filename"]
            self.assertEqual(saved.suffix, ".web")
            self.assertEqual(saved.read_text(encoding="utf-8"), page["content"])
            self.assertEqual(record["url"], page["url"])
            self.assertEqual(record["title"], page["title"])
            self.assertEqual(record["source_type"], "website")
            self.assertEqual(record["notebook_id"], "nb-1")
            scraper.assert_awaited_once_with(page["url"])

    def test_website_without_content_is_not_saved(self):
        with tempfile.TemporaryDirectory() as temp_dir, \
             patch.object(prepared_sources, "PREPARED_SOURCES_DIR", Path(temp_dir)), \
             patch("app.api.routes_source_upload.get_notebook", return_value={"notebook_id": "nb-1"}), \
             patch("app.api.routes_source_upload.scrape", new_callable=AsyncMock, return_value={}):
            response = TestClient(app).post("/sources/prepared/website", data={"url": "https://example.com/", "notebook_id": "nb-1"})
            self.assertEqual(response.status_code, 400)
            self.assertEqual(list(Path(temp_dir).iterdir()), [])

    def test_upload_stores_contents_and_notebook_metadata(self):
        with tempfile.TemporaryDirectory() as temp_dir, \
             patch.object(prepared_sources, "PREPARED_SOURCES_DIR", Path(temp_dir)), \
             patch("app.api.routes_source_upload.get_notebook", return_value={"notebook_id": "nb-1"}):
            client = TestClient(app)
            response = client.post(
                "/sources/prepared/upload",
                data={"notebook_id": "nb-1"},
                files={"file": ("../notes.PDF", io.BytesIO(b"example pdf"), "application/pdf")},
            )
            self.assertEqual(response.status_code, 201)
            record = response.json()
            directory = Path(temp_dir) / record["source_id"]
            self.assertEqual((directory / "notes.PDF").read_bytes(), b"example pdf")
            self.assertEqual(json.loads((directory / "source.json").read_text(encoding="utf-8")), record)
            self.assertEqual(record["filename"], "notes.PDF")
            self.assertEqual(record["notebook_id"], "nb-1")
            self.assertEqual(record["source_type"], "pdf")
            self.assertEqual(record["status"], "stored")

    def test_unknown_notebook_and_extension_are_rejected(self):
        with tempfile.TemporaryDirectory() as temp_dir, \
             patch.object(prepared_sources, "PREPARED_SOURCES_DIR", Path(temp_dir)), \
             patch("app.api.routes_source_upload.get_notebook", return_value=None):
            client = TestClient(app)
            response = client.post("/sources/prepared/upload", data={"notebook_id": "missing"},
                                   files={"file": ("file.pdf", b"test")})
            self.assertEqual(response.status_code, 404)
            with patch("app.api.routes_source_upload.get_notebook", return_value={"notebook_id": "nb"}):
                response = client.post("/sources/prepared/upload", data={"notebook_id": "nb"},
                                       files={"file": ("file.exe", b"test")})
            self.assertEqual(response.status_code, 400)
            self.assertEqual(list(Path(temp_dir).iterdir()), [])
