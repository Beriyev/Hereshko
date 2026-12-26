import json
import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import httpx

from app.core.exceptions import IngestionError
from app.core.normalization import Block, Document, SourceType
from app.services.ingestion import indexing
from app.services.rag import embeddings


class AsyncIndexingTests(unittest.IsolatedAsyncioTestCase):
    async def test_indexing_splits_a_website_block_before_embedding(self):
        text = "A website paragraph that needs to be split before embedding.\n" * 350
        document = Document(
            document_id="web", notebook_id="nb", content=text, title="Website",
            source_type=SourceType.WEBSITE, source_identifier="https://example.test",
            ingested_at=datetime.now(timezone.utc), raw_metadata={},
            blocks=[Block(type="text", text=text)],
        )
        service = Mock()

        async def embed(children):
            for child in children:
                self.assertLessEqual(indexing.mode_b_chunker._get_token_count(child.content), 256)
            return [[0.1] for _ in children]

        with patch.object(indexing, "embed_children", side_effect=embed):
            await indexing.index_document(document, service)

        self.assertGreater(service.insert_parent.call_count, 1)
        prefix = "Website\n\n"
        self.assertEqual(
            "".join(call.kwargs["child"].content.removeprefix(prefix) for call in service.insert_child.call_args_list),
            text,
        )

    async def test_child_text_and_vector_order_are_preserved(self):
        parent = SimpleNamespace(parent_id="parent")
        children = [
            SimpleNamespace(child_id="first", content=" First passage "),
            SimpleNamespace(child_id="second", content="Second passage"),
        ]
        service = Mock()

        def respond(request):
            self.assertEqual(json.loads(request.content)["input"], [child.content for child in children])
            return httpx.Response(200, json={"data": [
                {"index": 1, "embedding": [0.2]},
                {"index": 0, "embedding": [0.1]},
            ]})

        async with httpx.AsyncClient(
            base_url="https://example.test", transport=httpx.MockTransport(respond)
        ) as client:
            with (
                patch.object(embeddings, "_openrouter_embeddings_client", client),
                patch.object(indexing, "build_parents", return_value=[parent]),
                patch.object(indexing, "build_children", return_value=children),
            ):
                await indexing.index_document(Mock(), service)

        service.insert_parent.assert_called_once_with(parent=parent)
        self.assertEqual(service.insert_child.call_args_list, [
            call(child=children[0], embedding=[0.1]),
            call(child=children[1], embedding=[0.2]),
        ])

    async def test_later_embedding_count_mismatch_rolls_back_earlier_parent(self):
        parents = [SimpleNamespace(parent_id="first"), SimpleNamespace(parent_id="second")]
        first = SimpleNamespace(child_id="first-child")
        second = SimpleNamespace(child_id="second-child")
        collections = {"ParentChunks": Mock(), "ChildChunks": Mock()}
        service = Mock()
        service.client.collections.get.side_effect = collections.__getitem__

        with (
            patch.object(indexing, "build_parents", return_value=parents),
            patch.object(indexing, "build_children", side_effect=[[first], [second]]),
            patch.object(indexing, "embed_children", side_effect=[[[0.1]], []]),
        ):
            with self.assertRaisesRegex(IngestionError, "does not match"):
                await indexing.index_document(Mock(), service)

        service.insert_parent.assert_called_once_with(parent=parents[0])
        service.insert_child.assert_called_once_with(child=first, embedding=[0.1])
        collections["ChildChunks"].data.delete_by_id.assert_called_once_with("first-child")
        collections["ParentChunks"].data.delete_by_id.assert_called_once_with("first")
