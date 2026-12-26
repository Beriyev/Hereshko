import asyncio
import shutil
from threading import Lock

from fastapi import APIRouter, Depends, HTTPException

from app.core.exceptions import ChatError, IngestionError
from app.api.routes_chat import delete_saved_chat
from app.core.notebook import (
    ChatSessionListResponse,
    ChatSessionCreateRequest,
    ChatSessionResponse,
    NotebookTitleUpdate,
    NotebookResponse,
    SourceListResponse,
    SummaryResponse,
    NotebookListResponse,
    NotebookCreateRequest
)
from app.services.rag.llm import generate_preview_summary
from app.storage.database import delete_all_sources, delete_notebook, delete_source, get_notebook, list_chat_sessions, list_sources, update_notebook_title, notebook_summaries, save_notebook, get_notebooks, get_notebook_overview, save_notebook_overview
from app.storage.database import create_chat_session, get_chat_session, get_session_messages, get_session_source_ids
from app.storage.persistence import document_directory, load_document, load_summaries
from app.storage import prepared_sources
from app.storage.prepared_sources import list_prepared_source_ids
from app.clients.weaviate_client import get_weaviate_service
from app.services.rag.weaviate_service import WeaviateService
from app.core.notebook import SourceResponse
from uuid import uuid4

from datetime import datetime, timezone

router = APIRouter(
    prefix="/notebooks",
    tags=["notebooks"]
)
source_changes_lock = Lock()

@router.get("/{notebook_id}",response_model=NotebookResponse)
def get_notebook_details(notebook_id: str) -> NotebookResponse:
    notebook = get_notebook(notebook_id=notebook_id)

    if notebook is None:
        raise HTTPException(
            status_code=404,
            detail="Notebook not found."
        )

    return NotebookResponse(
        notebook_id=notebook_id,
        title = notebook["title"],
        created_at=notebook["created_at"],
        updated_at=notebook["updated_at"],
        source_count=notebook["source_count"]
    )


@router.patch("/{notebook_id}", response_model=NotebookResponse)
def rename_notebook(notebook_id: str, payload: NotebookTitleUpdate) -> NotebookResponse:
    title = payload.title.strip()

    if not title:
        raise HTTPException(status_code=400, detail="Notebook name cannot be empty.")
    if len(title) > 120:
        raise HTTPException(status_code=400, detail="Notebook name must be 120 characters or fewer.")

    notebook = get_notebook(notebook_id=notebook_id)
    if notebook is None:
        raise HTTPException(status_code=404, detail="Notebook not found.")

    updated = update_notebook_title(notebook_id, title)
    if updated is None:
        raise HTTPException(status_code=404, detail="Notebook not found.")

    return NotebookResponse(
        notebook_id=notebook_id,
        title=updated["title"],
        created_at=updated["created_at"],
        updated_at=updated["updated_at"],
        source_count=updated["source_count"],
    )

@router.get("/{notebook_id}/sessions", response_model=ChatSessionListResponse)
def get_notebook_sessions(notebook_id: str) -> dict:
    if get_notebook(notebook_id) is None:
        raise HTTPException(status_code=404, detail="Notebook not found.")

    return {"sessions": list_chat_sessions(notebook_id)}


@router.post("/{notebook_id}/sessions", response_model=ChatSessionResponse, status_code=201)
def new_notebook_session(notebook_id: str, request: ChatSessionCreateRequest) -> dict:
    name = request.name.strip()
    if not 1 <= len(name) <= 120:
        raise HTTPException(400, "Enter a session name between 1 and 120 characters.")

    with source_changes_lock:
        if get_notebook(notebook_id) is None:
            raise HTTPException(404, "Notebook not found.")
        source_ids = {source["document_id"] for source in list_sources(notebook_id)}
        if not source_ids.issuperset(request.source_ids):
            raise HTTPException(400, "Choose sources that belong to this notebook.")
        session_id = create_chat_session(notebook_id, name, request.source_ids)
    return {"notebook_id": notebook_id, "session_id": session_id, "name": name}


@router.get("/{notebook_id}/sessions/{session_id}")
def get_notebook_session(notebook_id: str, session_id: str) -> dict:
    session = get_chat_session(notebook_id, session_id)
    if session is None:
        raise HTTPException(404, "Session not found.")
    return {
        **session,
        "source_ids": get_session_source_ids(notebook_id, session_id),
        "messages": get_session_messages(notebook_id, session_id),
    }


@router.delete("/{notebook_id}/sessions/{session_id}")
def remove_notebook_session(notebook_id: str, session_id: str) -> dict[str, str]:
    delete_saved_chat(notebook_id, session_id)
    return {"status": "deleted", "session_id": session_id}


@router.get("/{notebook_id}/sources",response_model=SourceListResponse)
def get_notebook_sources(notebook_id: str) -> SourceListResponse:
    notebook = get_notebook(notebook_id=notebook_id)

    if notebook is None:
        raise HTTPException(
            status_code=404,
            detail="Notebook not found."
        )

    sources = list_sources(notebook_id=notebook_id)

    sources_list: list[SourceResponse] = []

    for source in sources:
        sources_list.append(
            SourceResponse(
                document_id=source["document_id"],
                notebook_id=source["notebook_id"],
                title=source["title"],
                source_type=source["source_type"],
                source_identifier=source["source_identifier"],
                ingested_at=source["ingested_at"],
                metadata=source["metadata"]
            )
        )

    return SourceListResponse(
        sources=sources_list
    )


@router.get("/{notebook_id}/sources/{document_id}/chapter-summaries")
def get_source_chapter_summaries(notebook_id: str, document_id: str) -> dict:
    if not any(source["document_id"] == document_id for source in list_sources(notebook_id)):
        raise HTTPException(status_code=404, detail="Source not found.")

    try:
        return {"sections": load_summaries(document_id)}
    except FileNotFoundError:
        return {"sections": []}


@router.delete("/{notebook_id}")
def remove_notebook(
    notebook_id: str,
    weaviate_service: WeaviateService = Depends(get_weaviate_service),
) -> dict[str, str]:
    if get_notebook(notebook_id) is None:
        raise HTTPException(status_code=404, detail="Notebook not found.")

    source_ids = {source["document_id"] for source in list_sources(notebook_id)}
    try:
        source_ids.update(list_prepared_source_ids(notebook_id))
    except (OSError, ValueError) as error:
        raise HTTPException(status_code=500, detail=f"Could not locate notebook files: {error}") from error

    try:
        weaviate_service.delete_notebook_chunks(notebook_id)
    except IngestionError as error:
        raise HTTPException(status_code=500, detail=f"Notebook removal failed in Weaviate: {error}") from error

    try:
        for source_id in source_ids:
            for directory in (document_directory(source_id), prepared_sources.PREPARED_SOURCES_DIR / source_id):
                if directory.resolve() != directory.parent.resolve() / directory.name:
                    raise ValueError("Source directory points outside its expected location.")
                try:
                    shutil.rmtree(directory)
                except FileNotFoundError:
                    if directory.exists():
                        raise
    except (OSError, ValueError) as error:
        raise HTTPException(status_code=500, detail=f"Could not remove notebook files: {error}") from error

    delete_notebook(notebook_id)
    return {"status": "deleted", "notebook_id": notebook_id}


@router.delete("/{notebook_id}/sources/{document_id}")
def remove_notebook_source(
    notebook_id: str,
    document_id: str,
    weaviate_service: WeaviateService = Depends(get_weaviate_service),
) -> dict[str, str]:
    notebook = get_notebook(notebook_id=notebook_id)
    if notebook is None:
        raise HTTPException(status_code=404, detail="Notebook not found.")

    source = next(
        (item for item in list_sources(notebook_id=notebook_id) if item["document_id"] == document_id),
        None,
    )
    if source is None:
        raise HTTPException(status_code=404, detail="Source not found.")

    with source_changes_lock:
        try:
            weaviate_service.delete_document_chunks(document_id=document_id)
        except IngestionError as error:
            raise HTTPException(
                status_code=500,
                detail=f"Source removal failed in Weaviate: {error}",
            ) from error
        delete_source(document_id=document_id, notebook_id=notebook_id)

    return {"status": "deleted", "document_id": document_id}


@router.delete("/{notebook_id}/sources")
def remove_all_notebook_sources(
    notebook_id: str,
    weaviate_service: WeaviateService = Depends(get_weaviate_service),
) -> dict[str, int | str]:
    notebook = get_notebook(notebook_id=notebook_id)
    if notebook is None:
        raise HTTPException(status_code=404, detail="Notebook not found.")

    with source_changes_lock:
        try:
            weaviate_service.delete_notebook_chunks(notebook_id=notebook_id)
        except IngestionError as error:
            raise HTTPException(
                status_code=500,
                detail=f"Source removal failed in Weaviate: {error}",
            ) from error
        deleted_count = delete_all_sources(notebook_id=notebook_id)
    return {"status": "deleted", "deleted_count": deleted_count}


@router.get("/{notebook_id}/summary", response_model=SummaryResponse | None)
async def get_saved_notebook_summary(notebook_id: str) -> SummaryResponse | None:
    notebook = await asyncio.to_thread(get_notebook, notebook_id)
    if notebook is None:
        raise HTTPException(status_code=404, detail="Notebook not found.")
    overview = await asyncio.to_thread(get_notebook_overview, notebook_id)
    if overview is None:
        return None
    return SummaryResponse(
        title=overview["title"],
        summary=overview["summary"],
        source_count=notebook["source_count"],
        updated_at=notebook["updated_at"],
    )


@router.post(
    "/{notebook_id}/summary",
    response_model=SummaryResponse,
)
async def generate_notebook_summary(
    notebook_id: str, force: bool = False
) -> SummaryResponse:
    if not force:
        saved = await get_saved_notebook_summary(notebook_id)
        if saved is not None:
            return saved

    notebook = get_notebook(notebook_id=notebook_id)

    if notebook is None:
        raise HTTPException(
            status_code=404,
            detail="Notebook not found.",
        )

    if notebook["source_count"] == 0:
        raise HTTPException(
            status_code=400,
            detail="Notebook has no indexed sources.",
        )

    sources = list_sources(notebook_id=notebook_id)
    source_previews = []
    for source in sources:
        text = source["metadata"].get("preview_text", "")
        if source.get("document_id"):
            try:
                text = load_document(source["document_id"]).content
            except FileNotFoundError:
                pass
        source_previews.append({"title": source["title"], "preview_text": text})

    try:
        summary = await generate_preview_summary(source_previews)
    except ChatError as error:
        raise HTTPException(
            status_code=500,
            detail=f"Summary generation failed: {error}",
        ) from error

    notebook_summaries[notebook_id] = summary.summary
    await asyncio.to_thread(save_notebook_overview, notebook_id, "", summary.title, summary.summary)

    return SummaryResponse(
        title=summary.title,
        summary=summary.summary,
        source_count=notebook["source_count"],
        updated_at=notebook["updated_at"],
    )

@router.post("",response_model=NotebookResponse,status_code=201)
def create_notebook(request: NotebookCreateRequest) -> NotebookResponse:
    notebook_id = str(uuid4())
    title = request.title.strip()

    if not title:
        raise HTTPException(status_code=400, detail="Notebook name cannot be empty.")
    if len(title) > 120:
        raise HTTPException(status_code=400, detail="Notebook name must be 120 characters or fewer.")
    
    now = datetime.now(timezone.utc)

    save_notebook(
        notebook_id=notebook_id,
        title=title,
        created_at=now.isoformat(),
        updated_at=now.isoformat()
    )
    return NotebookResponse(
        notebook_id=notebook_id,
        title=title,
        created_at=now,
        updated_at=now,
        source_count=0
    )

@router.get("",response_model=NotebookListResponse,status_code=200)
def list_notebooks() -> NotebookListResponse:
    notebooks_list = get_notebooks()
    notebook_response_list = []
    for notebook in notebooks_list:
        notebook_response_list.append(
            NotebookResponse(
                notebook_id=notebook["notebook_id"],
                title=notebook["title"],
                created_at=notebook["created_at"],
                updated_at=notebook["updated_at"],
                source_count=notebook["source_count"]
            )
        )
    response = NotebookListResponse(notebooks=notebook_response_list)
    return response
