import asyncio
import json
import logging
from collections import Counter
from collections.abc import AsyncGenerator
from contextlib import aclosing
from threading import Lock
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app.clients.weaviate_client import get_weaviate_service
from app.core.exceptions import ChatError
from app.schemas.chat import ChatRequest, ChatResponse
from app.schemas.l3_state import LayerState
from app.services.rag.l0 import l0
from app.services.rag.l1 import l1
from app.services.rag.l2 import l2, load_notebook_summaries
from app.services.rag.l3 import build_graph, finalize, planner_conditionality
from app.services.rag.resolver import resolve
from app.services.rag.weaviate_service import WeaviateService
from app.storage.database import delete_chat_session, get_chat_session, get_session_source_ids, list_sources, save_message
from app.storage.persistence import document_directory

router = APIRouter()
logger = logging.getLogger(__name__)
session_stream_lock = Lock()
active_session_streams: Counter[tuple[str, str]] = Counter()


def delete_saved_chat(notebook_id: str, session_id: str) -> None:
    with session_stream_lock:
        if active_session_streams[(notebook_id, session_id)]:
            raise HTTPException(409, "Wait for the session's reply to finish before deleting it.")
        if get_chat_session(notebook_id, session_id) is None:
            raise HTTPException(404, "Session not found.")
        delete_chat_session(notebook_id, session_id)


async def enabled_source_ids(request: ChatRequest) -> list[str] | None:
    source_ids = None
    if request.session_id:
        source_ids = await asyncio.to_thread(get_session_source_ids, request.notebook_id, request.session_id)
    if not request.disabled_source_ids:
        return source_ids

    if source_ids is None:
        sources = await asyncio.to_thread(list_sources, request.notebook_id)
        source_ids = [source["document_id"] for source in sources]
    disabled = set(request.disabled_source_ids)
    return [source_id for source_id in source_ids if source_id not in disabled]


def stream_chat(events: AsyncGenerator[dict[str, Any], None], layer: str, request: ChatRequest) -> StreamingResponse:
    async def event_stream():
        session_key = None
        try:
            async with aclosing(events) as stream:
                if request.session_id:
                    with session_stream_lock:
                        if get_chat_session(request.notebook_id, request.session_id):
                            session_key = (request.notebook_id, request.session_id)
                            active_session_streams[session_key] += 1
                if session_key:
                    await asyncio.to_thread(
                        save_message, *session_key, "user", request.query,
                    )
                async for event in stream:
                    if session_key and event["type"] == "done":
                        response = event["response"]
                        await asyncio.to_thread(
                            save_message, *session_key, "assistant",
                            response["answer"],
                            {key: response[key] for key in ("sources", "images", "reasoning") if key in response},
                        )
                    yield json.dumps(event) + "\n"
        except Exception as error:
            message = "The question could not be answered."
            if layer == "L3" and isinstance(error, ChatError):
                message = str(error)
            elif layer in ("L0", "L3"):
                logger.exception("%s chat failed", layer)
            yield json.dumps({"type": "error", "message": message}) + "\n"
        finally:
            if session_key:
                with session_stream_lock:
                    active_session_streams[session_key] -= 1
                    if not active_session_streams[session_key]:
                        del active_session_streams[session_key]

    return StreamingResponse(event_stream(), media_type="application/x-ndjson")


@router.get("/chat/images/{document_id}/{block_id}")
def image_description(document_id: UUID, block_id: UUID) -> dict:
    description_path = document_directory(document_id=document_id.hex) / "images" / f"{block_id}_description.txt"

    try:
        description = description_path.read_text(encoding="utf-8")
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail="Description not found.") from error
    
    return {
        "description" : description,
        "image" : f"/sources/prepared/{document_id}/images/{block_id}"
    }

@router.post("/chat/l0", response_model=ChatResponse)
async def chat_l0(request: ChatRequest) -> StreamingResponse:
    if not request.query.strip():
        raise HTTPException(status_code=400, detail="The question cannot be empty.")

    return stream_chat(l0(request), "L0", request)


@router.post("/chat/l1", response_model=ChatResponse)
async def chat_l1(
    request: ChatRequest,
    weaviate_service: WeaviateService = Depends(get_weaviate_service),
) -> StreamingResponse:
    if not request.query.strip():
        raise HTTPException(status_code=400, detail="The question cannot be empty.")

    source_ids = await enabled_source_ids(request)
    return stream_chat(
        l1(request=request, weaviate_service=weaviate_service, source_ids=source_ids),
        "L1",
        request,
    )


@router.post("/chat/l2", response_model=ChatResponse)
async def chat_l2(
    request: ChatRequest,
    weaviate_service: WeaviateService = Depends(get_weaviate_service),
):
    if not request.query.strip():
        raise HTTPException(status_code=400, detail="The question cannot be empty.")

    source_ids = await enabled_source_ids(request)
    return stream_chat(
        l2(session_id=request.session_id, request=request, weaviate_service=weaviate_service, source_ids=source_ids),
        "L2",
        request,
    )

@router.post("/chat/l3",response_model=ChatResponse)
async def chat_l3(
    request: ChatRequest,
    weaviate_service: WeaviateService = Depends(get_weaviate_service)
):
    if not request.query.strip():
        raise HTTPException(status_code=400, detail="The question cannot be empty.") 

    query = request.query
    if request.session_id:
        query = await resolve(request.notebook_id, request.session_id, query, disable_reasoning=True)

    source_ids = await enabled_source_ids(request)
    state = LayerState(
        query=query,
        structured_summary=await asyncio.to_thread(load_notebook_summaries, request.notebook_id, source_ids),
        notebook_id=request.notebook_id,
        session_id=request.session_id,
        source_ids=source_ids,
        max_hops=request.max_hops,
    )

    graph = build_graph(weaviate_service=weaviate_service)

    async def graph_events():
        final_state = state
        async for mode,data in graph.astream(state,stream_mode=["updates","values"]):
            if mode=="updates":
                for node in data:
                    yield {"type": "graph_node", "node": node}
            elif mode=="values":
                final_state = LayerState.model_validate(data)
                snapshot = final_state.model_dump(
                    mode="json",
                    include={"hop_count", "max_hops", "current_queries", "requirements", "facts", "is_satisfied"},
                )
                if planner_conditionality(final_state) != "retrieve":
                    snapshot["current_queries"] = []
                yield {"type": "graph_state", **snapshot}

        stream = finalize(
            state=final_state,
            weaviate_service=weaviate_service,
            thinking=request.thinking or "off",
            web=request.web,
        )

        async with aclosing(stream):
            async for event in stream:
                yield event

    return stream_chat(graph_events(), "L3", request)

