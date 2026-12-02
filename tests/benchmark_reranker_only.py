import json
import statistics
import time
from pathlib import Path

from app.core.normalization import Block, Document
from app.services.rag.chunker import build_children, build_parents
from app.services.rag.reranker import initialize_reranker, rerank_chunks

for path in Path("data/persist").glob("*/document.json"):
    document = Document.model_validate(json.loads(path.read_text(encoding="utf-8")))
    if document.title.startswith("AAI_Module_2_Complete"):
        break
else:
    raise RuntimeError("Benchmark document not found")

document.blocks = []
for boundary in document.raw_metadata.get("boundaries", []):
    content = document.content[boundary["start"]:boundary["end"]]
    if content.strip():
        document.blocks.append(Block(type="text", text=content))

children = []
for parent in build_parents(document):
    children.extend(build_children(parent))
children = children[:20]
if len(children) != 20:
    raise RuntimeError("Expected 20 children")

initialize_reranker()
query = "What components define an automated planning problem?"
rerank_chunks(query, children)
times = []
for _ in range(5):
    started = time.perf_counter()
    rerank_chunks(query, children)
    times.append(time.perf_counter() - started)
    print(f"Reranking: {times[-1]:.2f}s", flush=True)
print(f"Mean: {statistics.mean(times):.2f}s; median: {statistics.median(times):.2f}s", flush=True)
