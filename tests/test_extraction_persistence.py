import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4

from app.api import routes_extraction, routes_notebooks
from app.core.summarization import Section


class ExtractionPersistenceTests(unittest.IsolatedAsyncioTestCase):
    def test_chapter_summary_view_returns_saved_sections(self):
        saved = [Section(
            section_id=uuid4(), section_name="Intro", type="mode_a",
            description="First paragraph.\n\nSecond paragraph.", character_range=(0, 40),
        )]
        with patch.object(routes_notebooks, "list_sources", return_value=[{"document_id": "source"}]), \
             patch.object(routes_notebooks, "load_summaries", return_value=saved) as load:
            result = routes_notebooks.get_source_chapter_summaries("notebook", "source")
        load.assert_called_once_with("source")
        self.assertEqual(result, {"sections": saved})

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
