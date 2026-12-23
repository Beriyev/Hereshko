import asyncio
import httpx
from app.config import settings
from app.core.chunking import ChildChunk

_openrouter_embeddings_client: httpx.AsyncClient | None = None
_embedding_semaphore = asyncio.Semaphore(settings.embed_max_concurrency)
_document_embedding_timeout = httpx.Timeout(15.0, connect=5.0, read=60.0)


def _get_client() -> httpx.AsyncClient:
    global _openrouter_embeddings_client
    if _openrouter_embeddings_client is None or _openrouter_embeddings_client.is_closed:
        _openrouter_embeddings_client = httpx.AsyncClient(
            base_url="https://openrouter.ai/api/v1",
            headers={
                "Authorization": f"Bearer {settings.openrouter_api_key.get_secret_value()}",
                "Content-Type": "application/json",
            },
            http2=True,
            timeout=httpx.Timeout(15.0, connect=5.0, read=30.0),
            limits=httpx.Limits(max_connections=50, max_keepalive_connections=20),
        )
    return _openrouter_embeddings_client


async def embed_queries(queries: list[str], *, is_query: bool = True) -> list[list[float]]:
    if not queries:
        return []
    client = _get_client()
    inputs = queries
    if is_query:
        inputs = [f"{settings.query_instruction}{text.strip() or ' '}" for text in queries]
    batch_size = settings.embed_batch_size
    batches = [inputs[i : i + batch_size] for i in range(0, len(inputs), batch_size)]

    async def post_batch(batch: list[str]) -> httpx.Response:
        async with _embedding_semaphore:
            return await client.post(
                "/embeddings",
                timeout=client.timeout if is_query else _document_embedding_timeout,
                json={
                    "model": settings.embed_model,
                    "input": batch,
                    "dimensions": settings.embed_dimensions,
                },
            )

    async def embed_batch(batch: list[str]) -> httpx.Response:
        try:
            return await post_batch(batch)
        except httpx.ReadTimeout:
            if is_query:
                raise
            await asyncio.sleep(0.5)
            return await post_batch(batch)

    responses = await asyncio.gather(*(embed_batch(batch) for batch in batches))
    vectors: list[list[float]] = []
    for response in responses:
        response.raise_for_status()
        sorted_items = sorted(response.json()["data"], key=lambda item: item["index"])
        vectors.extend(sorted_item["embedding"] for sorted_item in sorted_items)
    return vectors


async def embed_query(query: str) -> list[float]:
    vector, = await embed_queries([query], is_query=True)
    return vector


async def close_embeddings_client() -> None:
    if _openrouter_embeddings_client is not None and not _openrouter_embeddings_client.is_closed:
        await _openrouter_embeddings_client.aclose()


async def embed_children(children: list[ChildChunk]) -> list[list[float]]:
    return await embed_queries([child.content for child in children], is_query=False)
