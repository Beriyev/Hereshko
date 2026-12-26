import asyncio
import json
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from app.clients.weaviate_client import get_weaviate_service
from app.core.exceptions import IngestionError
from app.core.normalization import Document, SourceType
from app.services.ingestion import mode_a, mode_b
from app.services.ingestion.indexing import index_document
from app.services.rag.weaviate_service import WeaviateService
from app.storage.database import save_source
from app.storage.persistence import document_directory, persist_document
from app.storage.prepared_sources import PREPARED_SOURCES_DIR



router = APIRouter(prefix="/sources/prepared", tags=["source extraction"])


@router.post("/{source_id}/extract", response_model=Document)
async def extract_source(
    source_id: UUID,
    weaviate_service: WeaviateService = Depends(get_weaviate_service),
    ocr_enabled: bool = False,
) -> Document:
    directory = PREPARED_SOURCES_DIR / source_id.hex
    metadata_path = directory / "source.json"
    if not metadata_path.is_file():
        raise HTTPException(status_code=404, detail="Source not found.")

    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    source_type = metadata["source_type"]

    try:
        if source_type == SourceType.YOUTUBE:
            extract_video = mode_b.extract_video_transcript if metadata.get("transcript") else mode_b.extract_video
            document = await asyncio.to_thread(
                extract_video,
                metadata["url"],
                metadata["notebook_id"],
                source_id=source_id.hex,
                title=metadata.get("title"),
            )
        else:
            filename = metadata["filename"]
            path = directory / filename
            if source_type == SourceType.PDF:
                document = await mode_a.ingest_pdf(
                    path, source_id.hex, metadata["notebook_id"], filename, ocr_enabled=ocr_enabled
                )
            elif source_type == SourceType.PPTX:
                document = await mode_a.ingest_pptx(path, source_id.hex, metadata["notebook_id"], filename)
            elif source_type in (SourceType.DOCX, SourceType.TXT, SourceType.WEBSITE):
                document = await asyncio.to_thread(
                    mode_b.extract, path, source_id.hex, metadata["notebook_id"], filename
                )
            else:
                raise HTTPException(status_code=400, detail="Unsupported source type.")
        try:
            await index_document(document, weaviate_service)
        except httpx.TimeoutException as error:
            raise HTTPException(status_code=504, detail="The embedding service timed out. Please try again.") from error
        await asyncio.to_thread(persist_document, document)
        await asyncio.to_thread(save_source, document)
        return document
    except IngestionError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

@router.get("/{source_id}/images/{block_id}")
async def access_image(source_id: UUID, block_id: UUID):
    image_path = document_directory(source_id.hex) / "images" / f"{block_id}.png"
    if not image_path.is_file():
        raise HTTPException(status_code=404,detail="Image not found.")
    return FileResponse(image_path, media_type="image/png")
