import torch
from torch.profiler import ProfilerActivity, profile

from app.services.rag.reranker import initialize_reranker

model = initialize_reranker()
documents = ["Cats are animals. They have fur and live in many environments. " * 20] * 20
model.rerank("What is a cat?", documents)

with profile(activities=[ProfilerActivity.CPU, ProfilerActivity.CUDA]) as trace:
    model.rerank("What is a cat?", documents)
    torch.cuda.synchronize()

for event in trace.key_averages():
    if "attention" in event.key.lower() or "flash" in event.key.lower():
        print(event.key)
