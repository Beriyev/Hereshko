import torch
from sentence_transformers import SentenceTransformer
from transformers import BitsAndBytesConfig
from app.core.chunking import ChildChunk

_model: SentenceTransformer | None = None

def get_embedding_model() -> SentenceTransformer:
    global _model

    if _model is None:
        quantization = BitsAndBytesConfig(
            load_in_4bit=True,
            bnb_4bit_compute_dtype=torch.bfloat16
        )

        _model = SentenceTransformer(
            "Qwen/Qwen3-Embedding-4B",
            truncate_dim=1024,
            model_kwargs={
                "quantization_config": quantization,
                "device_map": "auto",
            },
        )

    return _model

def embed_query(query: str) -> list[float]:
    model = get_embedding_model()
    query_embeddings = model.encode(
        query,
        prompt_name="query",
        normalize_embeddings=True
    )
    return query_embeddings.tolist()


def embed_children(children: list[ChildChunk]) -> list[list[float]]:
    if not children:
        return []

    model = get_embedding_model()
    embeddings = model.encode(
        [child.content for child in children],
        normalize_embeddings=True,
    )
    return embeddings.tolist()
