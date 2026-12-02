import torch
from transformers import AutoModel, PreTrainedModel
from typing import Any

from app.core.chunking import ChildChunk

_reranker = None

def initialize_reranker() -> PreTrainedModel:
    global _reranker

    if _reranker is None:
        device = "cuda" if torch.cuda.is_available() else "cpu"

        model = AutoModel.from_pretrained(
            "jinaai/jina-reranker-v3.5",
            dtype=torch.bfloat16,
            attn_implementation="sdpa",
            trust_remote_code=True
        )
        model.to(device)
        model.eval()

        _reranker = model

    return _reranker

def rerank_chunks(
        query: str, 
        chunks: list[ChildChunk],
) -> list[ChildChunk]:
    if not chunks:
        return []
    
    model: Any = initialize_reranker()

    chunk_contents = [chunk.content for chunk in chunks]

    ranked_results = model.rerank(
        query,
        chunk_contents
    )

    ranked_children = []

    for result in ranked_results:
        ranked_children.append(chunks[result["index"]])

    return ranked_children
