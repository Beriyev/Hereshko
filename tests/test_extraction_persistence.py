import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from app.api import routes_extraction, routes_notebooks


class ExtractionPersistenceTests(unittest.IsolatedAsyncioTestCase):
    def test_chapter_summary_view_preserves_paragraphs_and_locations(self):
        saved = (
            "Headings: ['Intro']\nBlock IDs: ['block-1']\n"
            "Locations: [{'page_number': 2}, {'page_number': 2}]\n"
            "Summary: First paragraph.\n\nSecond paragraph.\n\n"
            "Headings: []\nBlock IDs: ['block-2']\n"
            "Locations: [{'slide_number': 5}]\nSummary: Another section."
        )
        with patch.object(routes_notebooks, "list_sources", return_value=[{"document_id": "source"}]), \
             patch.object(routes_notebooks, "load_chapter_summaries", return_value=saved):
            result = routes_notebooks.get_source_chapter_summaries("notebook", "source")
        self.assertEqual(result["sections"], [
            {"title": "Intro", "pages": [2], "slides": [], "summary": "First paragraph.\n\nSecond paragraph."},
            {"title": "Section 2", "pages": [], "slides": [5], "summary": "Another section."},
        ])

    async def test_extracted_document_is_indexed_and_saved(self):
        source_id = uuid4()
        document = SimpleNamespace(document_id=source_id.hex, blocks=[])
        with tempfile.TemporaryDirectory() as directory:
            source_dir = Path(directory) / source_id.hex
            source_dir.mkdir()
            (source_dir / "source.json").write_text(json.dumps({
                "filename": "source.txt", "notebook_id": "notebook", "source_type": "txt"
            }), encoding="utf-8")
            with patch.object(routes_extraction, "PREPARED_SOURCES_DIR", Path(directory)), \
                 patch.object(routes_extraction.mode_b, "extract", return_value=document), \
                 patch.object(routes_extraction, "index_document") as index, \
                 patch.object(routes_extraction, "persist_document") as persist, \
                 patch.object(routes_extraction, "save_source") as save:
                result = await routes_extraction.extract_source(source_id, "weaviate")
            self.assertIs(result, document)
            index.assert_awaited_once_with(document, "weaviate")
            persist.assert_called_once_with(document)
            save.assert_called_once_with(document)


if __name__ == "__main__":
    unittest.main()
