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
        for inputs in (
            {"children": [child("a2", "a", 2), child("a1", "a", 1), child("b1", "b", 1)]},
            {"parent_ids": ["a", "a", "b"], "limit": None},
        ):
            with self.subTest(inputs=inputs):
                query.fetch_objects.reset_mock()
                query.fetch_objects.side_effect = responses
                result = service.get_ordered_children(notebook_id="nb", **inputs)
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
            service.get_ordered_children([child("a", "a", None)], notebook_id="nb")


class L1ChildTests(unittest.IsolatedAsyncioTestCase):
    async def test_l1_passes_ordered_children_to_answer(self):
        ordered = [child("one", "a", 1), child("two", "a", 2)]
        service = Mock(spec=WeaviateService)
        service.retrieve_l1_chunks.return_value = ordered
        expected = {"type": "done", "response": ChatResponse(answer="answer", sources=[]).model_dump()}

        async def answer_stream():
            yield expected

        request = ChatRequest(notebook_id="nb", query="question", session_id="session")
        with (
            patch.object(l1, "resolve", new=AsyncMock(return_value="resolved question")),
            patch.object(l1, "embed_query", new=AsyncMock(return_value=[0.1])) as embed,
            patch.object(l1, "answer_l1", return_value=answer_stream()) as answer,
        ):
            events = [event async for event in l1.l1(request, service)]

        self.assertEqual(events, [expected])
        embed.assert_awaited_once_with("resolved question")
        service.retrieve_l1_chunks.assert_awaited_once_with(
            query="resolved question", notebook_id="nb", embedding=[0.1],
        )
        answer.assert_called_once_with(
            notebook_id="nb", session_id="session", query="resolved question",
            chunks=ordered, thinking="off",
        )

    async def test_l1_empty_retrieval_keeps_error_behavior(self):
        service = Mock(spec=WeaviateService)
        service.retrieve_l1_chunks.return_value = []
        request = ChatRequest(notebook_id="nb", query="question")
        with (
            patch.object(l1, "embed_query", new=AsyncMock(return_value=[0.1])),
            patch.object(l1, "answer_l1") as answer,
            self.assertRaises(RetrievalError),
        ):
            await anext(l1.l1(request, service))
        answer.assert_not_called()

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
