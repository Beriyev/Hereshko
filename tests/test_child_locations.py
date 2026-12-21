import unittest
from unittest.mock import patch

from app.core.chunking import ParentChunk
from app.core.normalization import Block, SourceLocation
from app.services.rag.chunker import build_children


class ChildLocationTests(unittest.TestCase):
    def test_whole_blocks_are_grouped_with_their_locations(self):
        parent = ParentChunk(
            parent_id="parent", document_id="doc", notebook_id="notebook",
            content="content", source_type="pdf", source_name="source",
            source_identifier="source-id", blocks=[
                Block(type="text", text="first", locations=[SourceLocation(page_number=1)]),
                Block(type="text", text="second", locations=[SourceLocation(page_number=2)]),
                Block(type="table", text="a long table", locations=[SourceLocation(page_number=3)]),
                Block(
                    block_id="image-id", type="image", text="|image|doc:image-id|/image|\nCaption",
                    heading_path=["Figures"], locations=[SourceLocation(page_number=4)],
                ),
            ],
        )
        with patch("app.services.rag.chunker._get_token_count", side_effect=len):
            children = build_children(parent, max_tokens=10)
        self.assertEqual([child.order for child in children], [1, 2, 3])
        self.assertEqual([[loc.page_number for loc in child.locations] for child in children],
                         [[1, 2], [3], [4]])
        self.assertIn("first\n\nsecond", children[0].content)
        self.assertIn("a long table", children[1].content)
        self.assertEqual(children[2].content, "|image|doc:image-id|/image|")
        self.assertEqual(children[2].child_id, "image-id")


if __name__ == "__main__":
    unittest.main()
