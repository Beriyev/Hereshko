import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.main import app
from app.storage import prepared_sources


class SourceUploadTests(unittest.TestCase):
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
