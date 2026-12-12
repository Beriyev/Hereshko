"""Run basic L1 retrieval for an indexed notebook.

Example: python -m tests.mock_l1 NOTEBOOK_ID
"""
import argparse
import asyncio
import sys

from app.services.rag.embeddings import close_embeddings_client, embed_query
from app.services.rag.reranker import rerank_chunks
from app.services.rag.weaviate_service import WeaviateService


async def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("notebook_id")
    args = parser.parse_args()

    service = WeaviateService()
    try:
        while True:
            query = input("\nQuestion (or 'exit'): ").strip()
            if query.lower() == "exit":
                break
            if not query:
                continue

            embedding = await embed_query(query)
            children = service.retrieve_chunks(query, embedding, args.notebook_id, limit=15)
            ranked_children = await rerank_chunks(query, children)
            parents = service.get_parents(ranked_children, limit=3)

            if not parents:
                print("No matching chunks found for this notebook.")
                continue

            for number, parent in enumerate(parents, start=1):
                print(f"\n--- Result {number}: {parent.source_name} ---")
                print(parent.content)
    finally:
        await close_embeddings_client()
        service.close()


if __name__ == "__main__":
    asyncio.run(main())
