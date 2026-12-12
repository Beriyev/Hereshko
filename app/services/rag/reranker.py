import torch
from transformers import AutoModel, PreTrainedModel
from typing import Any
import os
import httpx
from app.config import settings
from app.core.exceptions import RetrievalError

from app.core.chunking import ChildChunk  

_openrouter_reranking_client: httpx.AsyncClient | None = None

def _get_client() -> httpx.AsyncClient:
	global _openrouter_reranking_client
	if _openrouter_reranking_client is None or _openrouter_reranking_client.is_closed:
		_openrouter_reranking_client = httpx.AsyncClient(
            base_url="https://openrouter.ai/api/v1",
            headers={
                "Authorization" : f"Bearer {settings.openrouter_api_key.get_secret_value()}",
                "Content-Type" : "application/json"
            },
            timeout=httpx.Timeout(15.0,connect=5.0),
            limits=httpx.Limits(max_connections=50,max_keepalive_connections=20)
        )
	return _openrouter_reranking_client


async def rerank_chunks(
        query: str, 
        chunks: list[ChildChunk],
) -> list[ChildChunk]:
	n = len(chunks)
	if n==0:
		raise RetrievalError("No chunks being passed to the reranker.")
	client = _get_client()
	contents = [chunk.content for chunk in chunks]
	response = await client.post(
		"/rerank",
		json={
			"model" : "cohere/rerank-5-fast",
			"query" : query,
			"documents" : contents,
			"top_n" : n
		}
	)
	response.raise_for_status()
	results = response.json()["results"]
	ranked_chunks: list[ChildChunk] = []
	for result in results:
		ranked_chunks.append(chunks[result["index"]])
	return ranked_chunks
