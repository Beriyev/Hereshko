"""Compare warm query embedding latency without changing the RAG pipeline."""
import argparse
import statistics
import time

import torch


QUERIES = [
    "What components define an automated planning problem?",
    "How does planning differ from problem solving?",
    "How do syntax and semantics differ in knowledge representation?",
    "What are the three parts of a STRIPS action?",
    "What assumptions does classical planning make about the environment and actions?",
    "How does hierarchical task network planning break down tasks?",
    "How does A star use a heuristic and the cost already incurred?",
]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("model", choices=["qwen", "jina"])
    args = parser.parse_args()

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA is required for this benchmark.")

    started = time.perf_counter()
    if args.model == "qwen":
        from app.services.rag.embeddings import get_embedding_model

        model = get_embedding_model()
    else:
        from transformers import AutoModel

        model = AutoModel.from_pretrained(
            "jinaai/jina-embeddings-v5-text-small",
            trust_remote_code=True,
            dtype=torch.bfloat16,
        ).to("cuda")
        model.eval()
    torch.cuda.synchronize()
    print(f"Load time: {time.perf_counter() - started:.2f} s", flush=True)

    times = []
    for query in QUERIES + QUERIES:
        torch.cuda.synchronize()
        started = time.perf_counter()
        if args.model == "qwen":
            vector = model.encode(query, prompt_name="query", normalize_embeddings=True)
        else:
            vector = model.encode(texts=[query], task="retrieval", prompt_name="query")
        torch.cuda.synchronize()
        elapsed = time.perf_counter() - started
        times.append(elapsed)
        print(f"Query {len(times)}: {elapsed * 1000:.1f} ms", flush=True)

    measured = times[len(QUERIES):]
    print(f"Warm median: {statistics.median(measured) * 1000:.1f} ms", flush=True)
    print(f"Warm mean: {statistics.mean(measured) * 1000:.1f} ms", flush=True)
    print(f"Vector shape: {vector.shape}", flush=True)
    print(f"Peak PyTorch reserved: {torch.cuda.max_memory_reserved() / 1024**2:.0f} MiB", flush=True)


if __name__ == "__main__":
    main()
