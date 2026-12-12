"""Test-only retrieval benchmark using an existing saved document.

Run: .venv/Scripts/python.exe -m tests.benchmark_parent_retrieval
Requires local Weaviate and the Qwen/Jina models. Temporary benchmark chunks
are inserted under a new document ID and removed after the run.
"""
import json
import argparse
import asyncio
import statistics
import sys
import time
from pathlib import Path
from uuid import uuid4

from app.core.normalization import Block, Document, SourceLocation
from app.services.ingestion.indexing import index_document
from app.services.rag.embeddings import close_embeddings_client, embed_query
from app.services.rag.reranker import rerank_chunks
from app.services.rag.weaviate_service import WeaviateService
from app.services.rag.chunker import build_parents, build_children
import torch


PROBES = [
    ("What components define an automated planning problem?", 6, ["states", "actions", "initial state", "goal"]),
    ("How does planning differ from problem solving?", 7, ["preconditions", "effects"]),
    ("How do syntax and semantics differ in knowledge representation?", 10, ["structure", "meaning"]),
    ("What are the three parts of a STRIPS action?", 13, ["preconditions", "add", "delete"]),
    ("What assumptions does classical planning make about the environment and actions?", 16, ["fully observable", "deterministic"]),
    ("How does hierarchical task network planning break down tasks?", 20, ["decompose", "subtasks", "primitive"]),
    ("How does A star use a heuristic and the cost already incurred?", 25, ["heuristic", "cost"]),
]


async def run() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--embedding", choices=["qwen", "jina"], default="qwen")
    args = parser.parse_args()
    model = None
    if args.embedding == "jina":
        from transformers import AutoModel
        model = AutoModel.from_pretrained(
            "jinaai/jina-embeddings-v5-text-small", trust_remote_code=True, dtype=torch.bfloat16
        ).to("cuda")
        model.eval()
    sources = []
    for path in Path("data/persist").glob("*/document.json"):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data["title"].startswith(("AAI_Module_2_Complete", "AAI_Module_1_Complete", "mod_4_Part2")):
            sources.append(Document.model_validate(data))
    source = next((item for item in sources if item.title.startswith("AAI_Module_2_Complete")), None)
    if source is None or len(sources) < 2:
        raise RuntimeError("The saved benchmark source or its comparison documents were not found.")

    notebook_id = str(uuid4())
    for document in sources:
        document.document_id = str(uuid4())
        document.notebook_id = notebook_id
        document.blocks = []
        for boundary in document.raw_metadata.get("boundaries", []):
            content = document.content[boundary["start"]:boundary["end"]]
            if content.strip():
                document.blocks.append(Block(type="text", text=content,
                                             locations=[SourceLocation(page_number=boundary.get("page_number"))]))

    service = WeaviateService()
    try:
        print(f"Indexing {len(sources)} saved documents in an isolated test notebook...", flush=True)
        started = time.perf_counter()
        for document in sources:
            if model is None:
                await index_document(document, service)
            else:
                for parent in build_parents(document):
                    children = build_children(parent)
                    vectors = model.encode(
                        texts=[child.content for child in children], task="retrieval", prompt_name="document"
                    )
                    vectors = torch.nn.functional.normalize(torch.as_tensor(vectors).float(), dim=-1).tolist()
                    service.insert_parent(parent)
                    for child, vector in zip(children, vectors):
                        service.insert_child(child, vector)
        print(f"Indexing completed in {time.perf_counter() - started:.1f}s", flush=True)
        warm_query = PROBES[0][0]
        if model is None:
            warm_vector = await embed_query(warm_query)
        else:
            vector = model.encode(texts=[warm_query], task="retrieval", prompt_name="query")
            warm_vector = torch.nn.functional.normalize(torch.as_tensor(vector).float(), dim=-1)[0].tolist()
        warm_children = service.retrieve_chunks(warm_query, warm_vector, notebook_id, limit=15)
        service.get_parents(await rerank_chunks(warm_query, warm_children), limit=3)
        print("Warm-up complete", flush=True)

        page_hits = 0
        evidence_hits = 0
        times = []
        rerank_times = []
        for query, expected_page, phrases in PROBES:
            started = time.perf_counter()
            if model is None:
                query_vector = await embed_query(query)
            else:
                vector = model.encode(texts=[query], task="retrieval", prompt_name="query")
                query_vector = torch.nn.functional.normalize(torch.as_tensor(vector).float(), dim=-1)[0].tolist()
            candidates = service.retrieve_chunks(query, query_vector, notebook_id, limit=15)
            rerank_started = time.perf_counter()
            ranked = await rerank_chunks(query, candidates)
            rerank_elapsed = time.perf_counter() - rerank_started
            rerank_times.append(rerank_elapsed)
            parents = service.get_parents(ranked, limit=3)
            matching = [parent for parent in parents if parent.document_id == source.document_id
                        and any(location.page_number == expected_page for location in parent.locations)]
            evidence = " ".join(parent.content.lower() for parent in matching)
            page_hit = bool(matching)
            evidence_hit = all(phrase in evidence for phrase in phrases)
            page_hits += page_hit
            evidence_hits += evidence_hit
            elapsed = time.perf_counter() - started
            times.append(elapsed)
            print(f"page={expected_page} page_hit={page_hit} evidence_hit={evidence_hit} "
                  f"children={len(candidates)} parents={len(parents)} seconds={elapsed:.2f} rerank={rerank_elapsed:.2f} "
                  f"query={query}", flush=True)
        print(f"Page hit: {page_hits}/{len(PROBES)}; full evidence: {evidence_hits}/{len(PROBES)}", flush=True)
        print(f"Mean: {statistics.mean(times):.2f}s; median: {statistics.median(times):.2f}s", flush=True)
        print(f"Rerank mean: {statistics.mean(rerank_times):.2f}s; median: {statistics.median(rerank_times):.2f}s", flush=True)
    finally:
        try:
            for document in sources:
                service.delete_document_chunks(document.document_id)
        finally:
            await close_embeddings_client()
            service.close()


if __name__ == "__main__":
    asyncio.run(run())
