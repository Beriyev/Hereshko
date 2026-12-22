import asyncio
import logging
from contextlib import aclosing

from fastapi import APIRouter, Depends, HTTPException
from openai import APIError

from app.clients.weaviate_client import get_weaviate_service
from app.core.exceptions import ChatError, RetrievalError
from app.schemas.chat import ChatRequest, ChatResponse
from app.schemas.l3_state import LayerState
from app.services.rag.l0 import l0
from app.services.rag.l1 import l1
from app.services.rag.l3 import build_graph, finalize, planner_conditionality
from app.services.rag.resolver import resolve
from app.services.rag.weaviate_service import WeaviateService
from app.storage.persistence import document_directory
from app.storage.persistence import load_summaries

from uuid import UUID
from app.services.rag.l2 import l2, load_notebook_summaries
from fastapi.responses import StreamingResponse

import json

router = APIRouter()
logger = logging.getLogger(__name__)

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

    async def event_stream():
        try:
            async with aclosing(l0(request)) as stream:
                async for event in stream:
                    yield json.dumps(event) + "\n"
        except Exception:
            logger.exception("L0 chat failed")
            yield json.dumps({"type": "error", "message": "The question could not be answered."}) + "\n"

    return StreamingResponse(event_stream(), media_type="application/x-ndjson")


@router.post("/chat/l1", response_model=ChatResponse)
async def chat_l1(
    request: ChatRequest,
    weaviate_service: WeaviateService = Depends(get_weaviate_service),
) -> StreamingResponse:
    if not request.query.strip():
        raise HTTPException(status_code=400, detail="The question cannot be empty.")

    async def event_stream():
        stream = l1(request=request,weaviate_service=weaviate_service)
        try:
            async for event in stream:
                yield json.dumps(event) + '\n'
        except Exception:
            yield json.dumps(
                {
                    "type" : "error",
                    "message" : "The question could not be answered."
                }
            ) + '\n'
        finally:
            await stream.aclose()

    return StreamingResponse(
        event_stream(),
        media_type="application/x-ndjson"
    )
    

@router.post("/chat/l2", response_model=ChatResponse)
async def chat_l2(
    request: ChatRequest,
    weaviate_service: WeaviateService = Depends(get_weaviate_service),
):
    if not request.query.strip():
        raise HTTPException(status_code=400, detail="The question cannot be empty.")

    async def event_stream():
        stream = l2(session_id=request.session_id, request=request, weaviate_service=weaviate_service)
        try:
            async for event in stream:
                yield json.dumps(event) + "\n"
        except Exception:
            yield json.dumps(
                {
                    "type" : "error",
                    "message" : "The question could not be answered."
                }
            ) + "\n"
        finally:
            await stream.aclose()
    return StreamingResponse(
        event_stream(),
        media_type="application/x-ndjson"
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

    state = LayerState(
        query=query,
        structured_summary=await asyncio.to_thread(load_notebook_summaries, request.notebook_id),
        notebook_id=request.notebook_id,
        session_id=request.session_id,
        max_hops=request.max_hops,
    )

    graph = build_graph(weaviate_service=weaviate_service)

    async def graph_events():
        final_state = state
        async for mode,data in graph.astream(state,stream_mode=["updates","values"]):
            if mode=="updates":
                for node in data:
                    yield json.dumps({"type":"graph_node","node":node}) + "\n"
            elif mode=="values":
                final_state = LayerState.model_validate(data)
                snapshot = final_state.model_dump(
                    mode="json",
                    include={"hop_count", "max_hops", "current_queries", "requirements", "facts", "is_satisfied"},
                )
                if planner_conditionality(final_state) != "retrieve":
                    snapshot["current_queries"] = []
                yield json.dumps({"type":"graph_state",**snapshot}) + "\n"

        stream = finalize(
            state=final_state,
            weaviate_service=weaviate_service,
            thinking=request.thinking or "off",
            web=request.web,
        )

        try:
            async for event in stream:
                yield json.dumps(event) + "\n"
        finally:
            await stream.aclose()

    async def event_stream():
        stream = graph_events()
        try:
            async for event in stream:
                yield event
        except ChatError as error:
            yield json.dumps({"type": "error", "message": str(error)}) + "\n"
        except Exception:
            logger.exception("L3 chat failed")
            yield json.dumps({"type": "error", "message": "The question could not be answered."}) + "\n"
        finally:
            await stream.aclose()

    return StreamingResponse(event_stream(),media_type="application/x-ndjson")

