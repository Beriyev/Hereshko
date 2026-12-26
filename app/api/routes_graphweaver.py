import asyncio
from json import JSONDecodeError

from fastapi import APIRouter, HTTPException
from openai import APIConnectionError, APIStatusError, APITimeoutError
from pydantic import ValidationError

from app.core.exceptions import HereshkoError
from app.schemas.graphweaver import MindMap, MindMapRequest, SavedMindMap, SaveMindMapRequest
from app.services.graphweaver.generator import MindMapSummariesRequired, generate_mindmap
from app.storage.database import get_notebook, list_sources
from app.storage.persistence import list_mindmaps, load_mindmap, persist_mindmap

router = APIRouter()

def require_source(notebook_id: str, document_id: str) -> None:
    if get_notebook(notebook_id=notebook_id) is None:
        raise HTTPException(404, "Notebook not found.")
    if not any(source["document_id"] == document_id for source in list_sources(notebook_id)):
        raise HTTPException(404, "Document not found in the notebook.")


@router.get("/notebooks/{notebook_id}/sources/{document_id}/maps")
def get_mindmaps(notebook_id: str, document_id: str) -> dict[str, list[str]]:
    require_source(notebook_id, document_id)
    return {"maps": list_mindmaps(document_id)}


@router.get("/notebooks/{notebook_id}/sources/{document_id}/maps/{name}", response_model=SavedMindMap)
def get_mindmap(notebook_id: str, document_id: str, name: str) -> SavedMindMap:
    require_source(notebook_id, document_id)
    try:
        return load_mindmap(document_id, name)
    except (FileNotFoundError, ValueError) as error:
        raise HTTPException(404, "Saved map not found.") from error


@router.post("/notebooks/{notebook_id}/sources/{document_id}/save_map", response_model=SavedMindMap, status_code=201)
def save_map(notebook_id: str, document_id: str, request: SaveMindMapRequest) -> SavedMindMap:
    require_source(notebook_id, document_id)
    try:
        return persist_mindmap(document_id, request)
    except FileExistsError as error:
        raise HTTPException(409, "A map already has this title. Enter a unique title.") from error
    except ValueError as error:
        raise HTTPException(400, str(error)) from error


@router.post("/notebooks/{notebook_id}/mindmap", response_model=MindMap)
async def create_mindmap(notebook_id: str, request: MindMapRequest) -> dict:
    require_source(notebook_id, request.document_id)

    try:
        return await asyncio.to_thread(
            generate_mindmap,
            document_id=request.document_id,
            query=request.query,
        )
    except MindMapSummariesRequired as error:
        raise HTTPException(status_code=409, detail=str(error)) from error
    except APIStatusError as error:
        messages = {
            400: "OpenRouter rejected the request. Check the configured model and summary size.",
            401: "OpenRouter authentication failed. Check OPENROUTER_API_KEY on the backend.",
            402: "OpenRouter has insufficient credits. Check the account balance.",
            403: "OpenRouter access was denied. Check the API key and model access.",
            404: "The configured OpenRouter model is unavailable. Check OPENROUTER_STUDY_MODEL.",
            429: "OpenRouter's rate limit or quota was reached. Try again later.",
            503: "OpenRouter is temporarily unavailable. Try again in a moment.",
            504: "OpenRouter timed out. Please try again.",
        }
        raise HTTPException(
            status_code=error.status_code if error.status_code in (429, 503, 504) else 502,
            detail=messages.get(error.status_code, "OpenRouter could not generate the map. Please try again."),
        ) from error
    except APITimeoutError as error:
        raise HTTPException(status_code=504, detail="OpenRouter timed out. Please try again.") from error
    except APIConnectionError as error:
        raise HTTPException(
            status_code=503,
            detail="Could not connect to OpenRouter. Check the backend's internet connection and try again.",
        ) from error
    except (JSONDecodeError, ValidationError) as error:
        raise HTTPException(
            status_code=422,
            detail="The saved summaries or generated map have an invalid format. Regenerate the source summaries or try generating the map again.",
        ) from error
    except HereshkoError as error:
        raise HTTPException(
            status_code=502,
            detail=str(error),
        ) from error
