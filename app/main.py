from contextlib import asynccontextmanager
import asyncio
from typing import Any
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from app.api.routes_chat import router as chat_router
from app.api.routes_notebooks import router as notebooks_router
from app.api.routes_graphweaver import router as graphweaver_router
from app.api.routes_testweaver import router as testweaver_router
from app.api.routes_source_upload import router as source_upload_router
from app.api.routes_extraction import router as extraction_router
from app.clients.weaviate_client import close_weaviate_service
from app.storage.database import init_db
from app.services.rag.embeddings import embed_query
from app.services.rag.reranker import initialize_reranker

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    await asyncio.to_thread(embed_query, "Warm-up query")
    reranker: Any = await asyncio.to_thread(initialize_reranker)
    await asyncio.to_thread(reranker.rerank, "Warm-up query", ["Warm-up text"])
    yield 
    close_weaviate_service()

app = FastAPI(title="Hereshko", lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:4173",
        "http://127.0.0.1:4173",
        "http://localhost:5173",
        "http://127.0.0.1:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(chat_router)
app.include_router(notebooks_router)
app.include_router(graphweaver_router)
app.include_router(testweaver_router)
app.include_router(source_upload_router)
app.include_router(extraction_router)
