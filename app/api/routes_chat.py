import logging

from fastapi import APIRouter, Depends, HTTPException
from openai import APIError

from app.clients.weaviate_client import get_weaviate_service
from app.core.exceptions import RetrievalError
from app.schemas.chat import ChatRequest, ChatResponse
from app.services.rag.l1 import l1
from app.services.rag.weaviate_service import WeaviateService
from app.storage.persistence import document_directory

from uuid import UUID
from app.services.rag.l2 import l2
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

@router.post("/chat/l1", response_model=ChatResponse)
async def chat_l1(
    request: ChatRequest,
    weaviate_service: WeaviateService = Depends(get_weaviate_service),
) -> ChatResponse:
    if not request.query.strip():
        raise HTTPException(status_code=400, detail="The question cannot be empty.")

    try:
        return await l1(request=request, weaviate_service=weaviate_service)
    except HTTPException:
        raise
    except RetrievalError as error:
        logger.exception("L1 retrieval failed")
        raise HTTPException(status_code=503, detail="Retrieval failed. Please try again.") from error
    except APIError as error:
        logger.exception("L1 answer generation failed")
        raise HTTPException(status_code=502, detail="Answer generation failed. Please try again.") from error
    except Exception as error:
        logger.exception("L1 request failed")
        raise HTTPException(status_code=500, detail="The question could not be answered.") from error

@router.post("/chat/l2", response_model=ChatResponse)
async def chat_l2(
    request: ChatRequest,
    weaviate_service: WeaviateService = Depends(get_weaviate_service),
):
    if not request.query.strip():
        raise HTTPException(status_code=400, detail="The question cannot be empty.")

    async def event_stream():
        try:
            async for event in l2(
                session_id=request.session_id,
                request=request,
                weaviate_service=weaviate_service
            ):
                yield json.dumps(event) + "\n"
        except Exception:
            yield json.dumps(
                {
                    "type" : "error",
                    "message" : "The question could not be answered."
                }
            ) + "\n"
    return StreamingResponse(
        event_stream(),
        media_type="application/x-ndjson"
    )


