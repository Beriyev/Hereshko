import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from app.core.normalization import Block, Document, SourceLocation, SourceType
from app.services.rag import mode_b_chunker
from app.services.rag.chunker import build_parents


class ChunkerTests(unittest.TestCase):
    def document(self, blocks):
        return Document(
            document_id="test-document", notebook_id="test-notebook", title="Test source",
            content="\n\n".join(block.text for block in blocks), source_type=SourceType.PDF,
            source_identifier="https://example.com/source", ingested_at=datetime.now(timezone.utc),
            raw_metadata={}, blocks=blocks,
        )

    def test_parent_chunks_keep_whole_blocks_and_locations(self):
        blocks = [
            Block(type="text", text="First page", locations=[SourceLocation(page_number=1)]),
            Block(type="text", text="Second page", locations=[SourceLocation(page_number=2)]),
        ]
        with patch("app.services.rag.chunker._get_token_count", side_effect=len):
            chunks = build_parents(self.document(blocks), max_tokens=8)
        self.assertEqual([chunk.content.strip() for chunk in chunks], ["First page", "Second page"])
        self.assertEqual([chunk.locations[0].page_number for chunk in chunks], [1, 2])
        self.assertEqual([chunk.blocks[0] for chunk in chunks], blocks)
        for chunk in chunks:
            self.assertEqual(chunk.document_id, "test-document")
            self.assertEqual(chunk.notebook_id, "test-notebook")
            self.assertEqual(chunk.source_name, "Test source")
            self.assertEqual(chunk.source_identifier, "https://example.com/source")

    def test_empty_document_has_no_chunks(self):
        self.assertEqual(build_parents(self.document([])), [])

    def test_mode_b_preserves_text_and_bounds_both_levels(self):
        for text in (
            "First passage from a website.\nSecond passage with more detail.\n" * 240,
            "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789" * 320,
        ):
            with self.subTest(line_breaks="\n" in text):
                document = self.document([Block(type="text", text=text)]).model_copy(
                    update={"source_type": SourceType.WEBSITE}
                )
                parents = mode_b_chunker.build_parents(document)
                self.assertGreater(len(parents), 1)
                self.assertEqual("".join(parent.content for parent in parents), text)
                for parent in parents:
                    self.assertLessEqual(mode_b_chunker._get_token_count(parent.content), 1500)
                    children = mode_b_chunker.build_children(parent)
                    self.assertEqual([child.order for child in children], list(range(1, len(children) + 1)))
                    self.assertTrue(all(child.parent_id == parent.parent_id for child in children))
                    self.assertTrue(all(child.document_id == document.document_id for child in children))
                    self.assertTrue(all(mode_b_chunker._get_token_count(child.content) <= 256 for child in children))
                    prefix = f"{document.title}\n\n"
                    self.assertEqual("".join(child.content.removeprefix(prefix) for child in children), parent.content)


if __name__ == "__main__":
    unittest.main()
