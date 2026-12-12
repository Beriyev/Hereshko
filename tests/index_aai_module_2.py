"""Index the saved AAI Module 2 document for manual retrieval testing."""
import asyncio
import json
from pathlib import Path
from uuid import uuid4

from app.core.normalization import Block, Document, SourceLocation
from app.services.ingestion.indexing import index_document
from app.services.rag.embeddings import close_embeddings_client
from app.services.rag.weaviate_service import WeaviateService

for path in Path("data/persist").glob("*/document.json"):
    document = Document.model_validate(json.loads(path.read_text(encoding="utf-8")))
    if document.title.startswith("AAI_Module_2_Complete"):
        break
else:
    raise RuntimeError("AAI Module 2 was not found.")

document.document_id = str(uuid4())
document.notebook_id = str(uuid4())
document.blocks = []
for boundary in document.raw_metadata.get("boundaries", []):
    content = document.content[boundary["start"]:boundary["end"]]
    if content.strip():
        document.blocks.append(Block(
            type="text",
            text=content,
            locations=[SourceLocation(page_number=boundary.get("page_number"))],
        ))

async def main() -> None:
    service = WeaviateService()
    try:
        await index_document(document, service)
        print(f"Notebook ID: {document.notebook_id}", flush=True)
        print(f"Document ID: {document.document_id}", flush=True)
    finally:
        try:
            await close_embeddings_client()
        finally:
            service.close()


if __name__ == "__main__":
    asyncio.run(main())
