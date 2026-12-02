import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

from app.api import routes_extraction


class ExtractionPersistenceTests(unittest.IsolatedAsyncioTestCase):
    async def test_extracted_document_is_indexed_and_saved(self):
        source_id = uuid4()
        document = object()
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
            index.assert_called_once_with(document, "weaviate")
            persist.assert_called_once_with(document)
            save.assert_called_once_with(document)


if __name__ == "__main__":
    unittest.main()
