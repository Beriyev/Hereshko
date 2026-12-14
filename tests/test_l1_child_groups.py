import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from app.core.chunking import ChildChunk
from app.core.exceptions import RetrievalError
from app.core.normalization import SourceLocation
from app.schemas.chat import ChatRequest, ChatResponse
from app.services.rag import l1, llm
from app.services.rag.weaviate_service import WeaviateService


def child(identifier, parent, order):
    return ChildChunk(child_id=identifier, parent_id=parent, order=order,
                      document_id="doc", notebook_id="nb", content=identifier,
                      source_type="pdf", source_name="source", source_identifier="file")


class OrderedGroupsTests(unittest.TestCase):
    def test_fetches_each_selected_group_in_ranked_order(self):
        service = WeaviateService.__new__(WeaviateService)
        service.client = Mock()
        query = service.client.collections.get.return_value.query
        responses = [
            SimpleNamespace(objects=[SimpleNamespace(properties=child("a1", "a", 1).model_dump(mode="json")),
                                     SimpleNamespace(properties=child("a2", "a", 2).model_dump(mode="json"))]),
            SimpleNamespace(objects=[SimpleNamespace(properties=child("b1", "b", 1).model_dump(mode="json"))]),
        ]
        # Stored locations use JSON text, like the parent collection.
        for response in responses:
            for obj in response.objects:
                obj.properties["locations"] = "[]"
        query.fetch_objects.side_effect = responses
        result = service.get_ordered_children([child("a2", "a", 2), child("a1", "a", 1), child("b1", "b", 1)], "nb")
        self.assertEqual([item.child_id for item in result], ["a1", "a2", "b1"])
        self.assertEqual(query.fetch_objects.call_count, 2)
        for call in query.fetch_objects.call_args_list:
            self.assertIsNotNone(call.kwargs["sort"])
            self.assertIsNotNone(call.kwargs["filters"])

    def test_unordered_legacy_children_require_reindexing(self):
        service = WeaviateService.__new__(WeaviateService)
        service.client = Mock()
        obj = child("a", "a", None).model_dump(mode="json")
        obj["locations"] = "[]"
        service.client.collections.get.return_value.query.fetch_objects.return_value.objects = [SimpleNamespace(properties=obj)]
        with self.assertRaisesRegex(RetrievalError, "reindex"):
            service.get_ordered_children([child("a", "a", None)], "nb")


class L1ChildTests(unittest.IsolatedAsyncioTestCase):
    async def test_l1_passes_ordered_children_to_answer(self):
        ranked = [child("one", "a", 1)]
        ordered = [child("one", "a", 1), child("two", "a", 2)]
        service = Mock()
        service.retrieve_chunks.return_value = ranked
        service.get_ordered_children.return_value = ordered
        expected = ChatResponse(answer="answer", sources=[])
        with patch.object(l1, "embed_query", new=AsyncMock(return_value=[0.1])), \
             patch.object(l1, "rerank_chunks", new=AsyncMock(return_value=ranked)), \
             patch.object(l1, "answer_l1", new=AsyncMock(return_value=expected)) as answer:
            result = await l1.l1(ChatRequest(notebook_id="nb", query="question"), service)
        self.assertIs(result, expected)
        self.assertEqual(answer.await_args.kwargs["chunks"], ordered)
        service.get_ordered_children.assert_called_once_with(ranked, notebook_id="nb", limit=3)

    async def test_citation_uses_child_id_and_locations(self):
        chunk = child("child-id", "parent-id", 1)
        chunk.locations = [SourceLocation(page_number=4)]
        completion = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="Answer ||[1]||"))])
        with patch.object(llm.client.chat.completions, "create", new=AsyncMock(return_value=completion)):
            response = await llm.answer_l1("nb", None, "question", [chunk])
        self.assertEqual(response.sources[0].chunk_id, "child-id")
        self.assertEqual(response.sources[0].locations[0].page_number, 4)


if __name__ == "__main__":
    unittest.main()
