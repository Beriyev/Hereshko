import asyncio

from app.core.chunking import ChildChunk, ParentChunk
from app.core.exceptions import IngestionError
from app.core.normalization import Document
from app.services.rag import mode_b_chunker
from app.services.rag.chunker import build_children, build_parents
from app.services.rag.embeddings import embed_children
from app.services.rag.weaviate_service import WeaviateService


def _insert_parent_and_children(
    service: WeaviateService,
    parent: ParentChunk,
    children: list[ChildChunk],
    embeddings: list[list[float]],
    parent_ids: list[str],
    child_ids: list[str],
) -> None:
    parent_ids.append(parent.parent_id)
    service.insert_parent(parent=parent)
    for child, embedding in zip(children, embeddings):
        child_ids.append(child.child_id)
        service.insert_child(child=child, embedding=embedding)


def _rollback_index(
    service: WeaviateService, parent_ids: list[str], child_ids: list[str]
) -> None:
    parent_collection = service.client.collections.get("ParentChunks")
    child_collection = service.client.collections.get("ChildChunks")
    for child_id in child_ids:
        child_collection.data.delete_by_id(child_id)
    for parent_id in parent_ids:
        parent_collection.data.delete_by_id(parent_id)


async def index_document(document: Document, weaviate_service: WeaviateService) -> None:
    parent_builder = build_parents
    child_builder = build_children
    if document.source_type in mode_b_chunker.SOURCE_TYPES:
        parent_builder = mode_b_chunker.build_parents
        child_builder = mode_b_chunker.build_children
    parents = await asyncio.to_thread(parent_builder, document=document)
    if not parents:
        raise IngestionError("The document has no parent chunks.")

    parent_ids: list[str] = []
    child_ids: list[str] = []

    try:
        for parent in parents:
            children = await asyncio.to_thread(child_builder, parent=parent)
            if not children:
                raise IngestionError("A parent produced no child chunks.")

            embeddings = await embed_children(children=children)
            if len(children) != len(embeddings):
                raise IngestionError("The number of children and embeddings does not match.")

            write = asyncio.create_task(
                asyncio.to_thread(
                    _insert_parent_and_children,
                    weaviate_service,
                    parent,
                    children,
                    embeddings,
                    parent_ids,
                    child_ids,
                )
            )
            try:
                await asyncio.shield(write)
            except asyncio.CancelledError:
                await asyncio.gather(write, return_exceptions=True)
                raise
    except (Exception, asyncio.CancelledError) as error:
        try:
            if parent_ids or child_ids:
                await asyncio.to_thread(_rollback_index, weaviate_service, parent_ids, child_ids)
        except Exception as cleanup_error:
            raise IngestionError(f"Indexing failed: {error}. Cleanup also failed: {cleanup_error}") from error
        raise

