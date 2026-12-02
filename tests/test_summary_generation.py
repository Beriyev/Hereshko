import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from app.core.exceptions import ChatError
from app.services.rag.llm import generate_preview_summary


class SummaryGenerationTests(unittest.IsolatedAsyncioTestCase):
    async def generate(self, answer):
        completion = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=answer))])
        with patch("app.services.rag.llm.client.chat.completions.create", new_callable=AsyncMock, return_value=completion) as create:
            overview = await generate_preview_summary([{"title": "Source", "preview_text": "Source text"}])
        return overview, create.call_args.kwargs

    async def test_requests_json_and_parses_it_directly(self):
        overview, arguments = await self.generate('{"title": "Notebook", "summary": "Overview"}')
        self.assertEqual(overview.title, "Notebook")
        self.assertEqual(overview.summary, "Overview")
        self.assertEqual(arguments["response_format"], {"type": "json_object"})

    async def test_invalid_json_or_missing_fields_raise_chat_error(self):
        for answer in ("not json", '{"title": "Missing summary"}', None):
            with self.subTest(answer=answer), self.assertRaises(ChatError):
                await self.generate(answer)

    async def test_empty_previews_do_not_call_llm(self):
        with patch("app.services.rag.llm.client.chat.completions.create") as create:
            with self.assertRaises(ChatError):
                await generate_preview_summary([])
        create.assert_not_called()

    async def test_limits_each_source_to_2000_tokens(self):
        completion = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content='{"title":"T","summary":"S"}'))])
        with patch("app.services.rag.llm.tokenizer") as tokenizer:
            tokenizer.encode.side_effect = [list(range(2100)), list(range(2200))]
            tokenizer.decode.side_effect = lambda tokens, **kwargs: str(len(tokens))
            with patch("app.services.rag.llm.client.chat.completions.create", new_callable=AsyncMock, return_value=completion) as create:
                await generate_preview_summary([
                    {"title": "First", "preview_text": "first"},
                    {"title": "Second", "preview_text": "second"},
                ])
            content = create.call_args.kwargs["messages"][1]["content"]
        self.assertIn("Source: First\n2000", content)
        self.assertIn("Source: Second\n2000", content)


if __name__ == "__main__":
    unittest.main()
