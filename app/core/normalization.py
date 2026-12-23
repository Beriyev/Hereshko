from enum import Enum
from pydantic import BaseModel, Field
from datetime import datetime
from typing import Literal
from uuid import uuid4

from app.schemas.video import VideoSegment

class SourceType(str, Enum):
    PDF = "pdf"
    DOCX = "docx"
    TXT = "txt"
    WEBSITE = "website"
    YOUTUBE = "youtube"
    PPTX = "pptx"

class SourceLocation(BaseModel):
    page_number: int | None = None
    slide_number: int | None = None
    paragraph_index: int | None = None
    timestamp_seconds: float | None = None
    end_timestamp_seconds: float | None = None


class Block(BaseModel):
    block_id: str = Field(default_factory=lambda: str(uuid4()))
    type: Literal["heading", "text", "list", "code", "table", "image"]
    text: str
    heading_level: int | None = Field(default=None, ge=1, le=6)
    heading_path: list[str] = Field(default_factory=list)
    locations: list[SourceLocation] = Field(default_factory=list)

class Document(BaseModel):
    document_id: str
    notebook_id: str
    content: str
    source_type: SourceType
    source_identifier: str
    title: str
    ingested_at: datetime
    raw_metadata: dict
    blocks: list[Block] = Field(default_factory=list)
    video_segments: list[VideoSegment] = Field(default_factory=list)
