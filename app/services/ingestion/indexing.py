from app.core.normalization import Document
from app.services.rag.chunker import build_children, build_parents
from app.services.rag.embeddings import embed_children
from app.services.rag.weaviate_service import WeaviateService
from app.core.exceptions import IngestionError

def index_document(document: Document, weaviate_service: WeaviateService) -> None:
    parents = build_parents(document=document)
    if not parents:
        raise IngestionError("The document has no parent chunks.")

    parent_ids = []
    child_ids = []

    try:
        for parent in parents:
            children = build_children(parent=parent)
            if not children:
                raise IngestionError("A parent produced no child chunks.")

            embeddings = embed_children(children=children)
            if len(children) != len(embeddings):
                raise IngestionError("The number of children and embeddings does not match.")

            parent_ids.append(parent.parent_id)
            weaviate_service.insert_parent(parent=parent)
            for child, embedding in zip(children, embeddings):
                child_ids.append(child.child_id)
                weaviate_service.insert_child(child=child, embedding=embedding)
    except Exception as error:
        try:
            parent_collection = weaviate_service.client.collections.get("ParentChunks")
            child_collection = weaviate_service.client.collections.get("ChildChunks")
            for child_id in child_ids:
                child_collection.data.delete_by_id(child_id)
            for parent_id in parent_ids:
                parent_collection.data.delete_by_id(parent_id)
        except Exception as cleanup_error:
            raise IngestionError(f"Indexing failed: {error}. Cleanup also failed: {cleanup_error}") from error
        raise

