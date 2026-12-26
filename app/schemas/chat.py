from pydantic import BaseModel, Field
from typing import Literal
from app.core.normalization import SourceLocation


class ChatRequest(BaseModel):
    notebook_id: str
    query: str
    session_id: str | None = None
    disabled_source_ids: list[str] = Field(default_factory=list)
    mode: Literal["l0", "l1", "l2", "l3"] = "l1"
    web: bool = False
    thinking: Literal["off","low","medium","high"] | None = "off"
    max_queries: int = Field(default=6, ge=1, le=10)
    max_hops: int = Field(default=5, ge=1, le=10)

class Citation(BaseModel):
    marker: int
    chunk_id: str
    content: str
    source_type: str
    source_name: str | None = None
    locations: list[SourceLocation] = Field(default_factory=list)
    page_number: int | None = None
    paragraph_index: int | None = None
    slide_number: int | None = None
    timestamp_seconds: float | None = None
    source_url: str | None = None

class ChatResponse(BaseModel):
    answer: str
    reasoning: str | None = None
    sources: list[Citation]
    images: dict[str, str] = Field(default_factory=dict)

class QueryList(BaseModel):
    queries: list[str] = Field(description="Self-contained search queries for the next retrieval batch.")
