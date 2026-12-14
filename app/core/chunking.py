from pydantic import BaseModel,Field
from app.core.normalization import Block,SourceType,SourceLocation

class Chunk(BaseModel):
    chunk_id: str
    document_id: str
    notebook_id: str
    content: str
    position_type: SourceType
    page_number: int | None = None
    timestamp_seconds: float | None = None
    paragraph_index: int | None = None
    slide_number: int | None = None
    metadata: dict = {}
    source_name: str | None = None

class ParentChunk(BaseModel):
    parent_id: str
    document_id: str
    notebook_id: str
    content: str
    source_type: SourceType
    source_name: str
    source_identifier: str
    blocks: list[Block] = Field(default_factory=list)
    locations: list[SourceLocation] = Field(default_factory=list)


class ChildChunk(BaseModel):
    child_id: str
    parent_id: str
    order: int | None = None
    document_id: str
    notebook_id: str
    content: str
    source_type: SourceType
    source_name: str
    source_identifier: str
    locations: list[SourceLocation] = Field(default_factory=list)
