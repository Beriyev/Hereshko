from app.core.chunking import ChildChunk
from app.core.exceptions import RetrievalError
from app.schemas.chat import ChatRequest
from app.services.rag.embeddings import embed_query
from app.services.rag.llm import answer_l1
from app.services.rag.resolver import resolve
from app.services.rag.weaviate_service import WeaviateService

from collections.abc import AsyncGenerator
from typing import Any


async def L1_testweaver(
    topic: str,
    notebook_id: str,
    weaviate_service: WeaviateService,
) -> list[ChildChunk]:
    embedding = await embed_query(topic)
    return await weaviate_service.retrieve_l1_chunks(
        query=topic, notebook_id=notebook_id, embedding=embedding,
    )


async def l1(
    request: ChatRequest, weaviate_service: WeaviateService, *, source_ids: list[str] | None = None,
) -> AsyncGenerator[dict[str, Any], None]:
    query = request.query
    if request.session_id:
        query = await resolve(request.notebook_id, request.session_id, query)
    embedded_query = await embed_query(query)

    children = await weaviate_service.retrieve_l1_chunks(
        query=query,
        notebook_id=request.notebook_id,
        embedding=embedded_query,
        source_ids=source_ids,
    )
    if not children and not request.web:
        raise RetrievalError("No chunks retrieved for L1.")

    stream = answer_l1(
        notebook_id=request.notebook_id,
        session_id=request.session_id,
        query=query,
        chunks=children,
        thinking=request.thinking or "off",
        web=request.web,
    )

    try:
        async for event in stream:
            yield event
    finally:
        await stream.aclose()
