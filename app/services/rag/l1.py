import asyncio

from app.schemas.chat import ChatRequest
from app.services.rag.embeddings import embed_query
from app.services.rag.llm import answer_l1
from app.services.rag.reranker import rerank_chunks
from app.services.rag.resolver import resolve
from app.services.rag.weaviate_service import WeaviateService

from collections.abc import AsyncGenerator
from typing import Any

async def l1(request: ChatRequest, weaviate_service: WeaviateService) -> AsyncGenerator[dict[str,Any], None]:
    query = request.query
    if request.session_id:
        query = await resolve(request.notebook_id, request.session_id, query)
    embedded_query = await embed_query(query)

    retrieved_chunks = await asyncio.to_thread(
        weaviate_service.retrieve_chunks,
        query=query,
        embeddings=embedded_query,
        notebook_id=request.notebook_id,
        limit=30,
    )

    condensed_children = []

    parent_count_map = {}

    for chunk in retrieved_chunks:
        count = parent_count_map.get(chunk.parent_id,0)
        if count < 3:
            condensed_children.append(chunk)
            parent_count_map[chunk.parent_id] = count+1

    reranked_children = await rerank_chunks(query=query,chunks=condensed_children)

    children = await asyncio.to_thread(
        weaviate_service.get_ordered_children, reranked_children,
        notebook_id=request.notebook_id, limit=3,
    )

    stream = answer_l1(notebook_id=request.notebook_id,session_id=request.session_id,query=query,chunks=children,thinking=request.thinking if request.thinking else "off")

    try:
        async for event in stream:
            yield event
    finally:
        await stream.aclose()
