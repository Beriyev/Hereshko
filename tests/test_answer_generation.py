import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.core.chunking import ParentChunk
from app.core.normalization import SourceLocation
from app.services.rag import llm


class AnswerGenerationTests(unittest.IsolatedAsyncioTestCase):
    async def test_saves_exchange_and_checks_memory(self):
        completion = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content="Answer"))])
        with patch.object(llm.client.chat.completions, "create", new=AsyncMock(return_value=completion)), \
             patch.object(llm, "get_chat_summaries", return_value=[]), \
             patch.object(llm, "get_window", return_value=[]), \
             patch.object(llm, "save_exchange") as save, \
             patch.object(llm, "check_window", new_callable=AsyncMock) as check_window, \
             patch.object(llm, "check_summaries", new_callable=AsyncMock) as check_summaries:
            result = await llm.answer_l1("nb-1", "session-1", "Question?", [])
        self.assertEqual(result.answer, "Answer")
        save.assert_called_once_with("nb-1", "session-1", "Question?", "Answer")
        check_window.assert_awaited_once_with("nb-1", "session-1")
        check_summaries.assert_awaited_once_with("nb-1", "session-1")

    async def test_citations_match_parents_and_keep_locations(self):
        chunk = ParentChunk(
            parent_id="parent-1", document_id="doc-1", notebook_id="nb-1",
            content="Source text", source_type="pdf", source_name="source.pdf",
            source_identifier="source.pdf",
            locations=[SourceLocation(page_number=1), SourceLocation(page_number=2)],
        )
        completion = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
            content="Answer ||[1]|| again ||[1]|| invalid ||[99]||"
        ))])
        create = AsyncMock(return_value=completion)
        with patch.object(llm.client.chat.completions, "create", create):
            result = await llm.answer_l1("nb-1", None, "Question?", [chunk])

        self.assertEqual(len(result.sources), 1)
        self.assertEqual(result.sources[0].marker, 1)
        self.assertEqual([location.page_number for location in result.sources[0].locations], [1, 2])
        self.assertIn("Source 1: source.pdf", create.await_args.kwargs["messages"][1]["content"])


if __name__ == "__main__":
    unittest.main()
