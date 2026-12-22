from collections.abc import AsyncGenerator
from contextlib import aclosing
from typing import Any

from app.schemas.chat import ChatRequest
from app.services.rag.llm import answer_l1
from app.services.rag.resolver import resolve


DIRECT_ANSWER_PROMPT = """
You are Hereshko, a helpful study assistant. Answer the user's question directly
and clearly. Adjust the level of detail to the question and acknowledge uncertainty
when relevant. Use Markdown, with KaTeX-compatible LaTeX for equations.
""".strip()


async def l0(request: ChatRequest) -> AsyncGenerator[dict[str, Any], None]:
    query = request.query
    if request.session_id:
        query = await resolve(request.notebook_id, request.session_id, query, disable_reasoning=True)

    stream = answer_l1(
        notebook_id=request.notebook_id,
        session_id=request.session_id,
        query=query,
        chunks=None,
        thinking=request.thinking or "off",
        web=request.web,
        system_prompt=DIRECT_ANSWER_PROMPT,
    )
    async with aclosing(stream):
        async for event in stream:
            yield event
