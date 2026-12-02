import unittest
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException

from app.api.routes_chat import chat_l1
from app.core.exceptions import RetrievalError
from app.schemas.chat import ChatRequest


class ChatErrorTests(unittest.IsolatedAsyncioTestCase):
    async def test_empty_question(self):
        request = ChatRequest(notebook_id="notebook", query="  ")
        with self.assertRaises(HTTPException) as caught:
            await chat_l1(request, None)
        self.assertEqual(caught.exception.status_code, 400)

    async def test_retrieval_failure(self):
        request = ChatRequest(notebook_id="notebook", query="Question")
        with patch("app.api.routes_chat.l1", new_callable=AsyncMock, side_effect=RetrievalError("failure")):
            with patch("app.api.routes_chat.logger.exception"):
                with self.assertRaises(HTTPException) as caught:
                    await chat_l1(request, None)
        self.assertEqual(caught.exception.status_code, 503)


if __name__ == "__main__":
    unittest.main()
