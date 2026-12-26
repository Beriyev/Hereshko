import json
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import HTTPException

from app.api.routes_chat import chat_l1, enabled_source_ids
from app.core.exceptions import RetrievalError
from app.schemas.chat import ChatRequest
from app.services.rag.l2 import load_notebook_summaries


class ChatErrorTests(unittest.IsolatedAsyncioTestCase):
    async def test_disabled_sources_narrow_saved_session_or_notebook(self):
        request = ChatRequest(
            notebook_id="nb", query="Question", session_id="session", disabled_source_ids=["off"],
        )
        with (
            patch("app.api.routes_chat.get_session_source_ids", side_effect=[["off"], None]),
            patch(
                "app.api.routes_chat.list_sources",
                return_value=[{"document_id": "off"}, {"document_id": "on"}],
            ) as list_sources,
        ):
            self.assertEqual(await enabled_source_ids(request), [])
            list_sources.assert_not_called()
            self.assertEqual(await enabled_source_ids(request), ["on"])

    def test_planning_loads_only_enabled_summaries(self):
        sources = [{"document_id": "off", "title": "Disabled"}, {"document_id": "on", "title": "Enabled"}]
        summaries = [SimpleNamespace(section_name="Section", description="Summary")]
        with (
            patch("app.services.rag.l2.list_sources", return_value=sources),
            patch("app.services.rag.l2.load_summaries", return_value=summaries) as load,
        ):
            self.assertIn("Enabled", load_notebook_summaries("nb", ["on"]))
            self.assertEqual(load_notebook_summaries("nb", []), "")
        load.assert_called_once_with(document_id="on")

    async def test_empty_question(self):
        request = ChatRequest(notebook_id="notebook", query="  ")
        with self.assertRaises(HTTPException) as caught:
            await chat_l1(request, None)
        self.assertEqual(caught.exception.status_code, 400)

    async def test_retrieval_failure(self):
        request = ChatRequest(notebook_id="notebook", query="Question")

        async def failing_stream(**kwargs):
            yield {"type": "delta", "text": "Partial answer"}
            raise RetrievalError("failure")

        with patch("app.api.routes_chat.l1", failing_stream):
            response = await chat_l1(request, None)
            events = [json.loads(line) async for line in response.body_iterator]
        self.assertEqual(events, [
            {"type": "delta", "text": "Partial answer"},
            {"type": "error", "message": "The question could not be answered."},
        ])


if __name__ == "__main__":
    unittest.main()
