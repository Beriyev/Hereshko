import json
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from uuid import uuid4

import httpx
from docx import Document as WordDocument
from docx.table import Table
from docx.text.paragraph import Paragraph
from openai import OpenAIError
from pydantic import ValidationError
from requests.exceptions import RequestException
from youtube_transcript_api import CouldNotRetrieveTranscript, YouTubeTranscriptApi

from app.clients.openrouter_client import openrouter_client, response_text
from app.config import settings
from app.core.exceptions import HereshkoError, IngestionError
from app.core.normalization import Block, Document, SourceLocation, SourceType
from app.schemas.video import Video, VideoSegment


def extract(path: Path, source_id: str, notebook_id: str, filename: str) -> Document:
    metadata = json.loads((path.parent / "source.json").read_text(encoding="utf-8"))
    suffix = path.suffix.lower()
    source_types = {".docx": SourceType.DOCX, ".txt": SourceType.TXT, ".web": SourceType.WEBSITE}
    if suffix not in source_types:
        raise IngestionError(f"Unsupported source type: {suffix}")

    blocks: list[Block] = []
    if suffix == ".docx":
        for item in WordDocument(str(path)).iter_inner_content():
            if isinstance(item, Paragraph) and item.text.strip():
                blocks.append(Block(type="text", text=item.text))
            elif isinstance(item, Table):
                rows = []
                for row in item.rows:
                    rows.append("\t".join(cell.text for cell in row.cells))
                blocks.append(Block(type="table", text="\n".join(rows)))
    else:
        text = path.read_text(encoding="utf-8")
        for paragraph in text.split("\n\n"):
            if paragraph.strip():
                blocks.append(Block(type="text", text=paragraph.strip()))

    if not blocks:
        raise IngestionError("The source contains no text.")

    return Document(
        document_id=source_id,
        notebook_id=notebook_id,
        content="\n\n".join(block.text for block in blocks),
        source_type=source_types[suffix],
        source_identifier=metadata.get("url") or filename,
        title=metadata.get("title") or filename,
        ingested_at=datetime.now(timezone.utc),
        raw_metadata=metadata,
        blocks=blocks,
    )

def _get_youtube_title(link: str) -> str | None:
    try:
        response = httpx.get(
            "https://www.youtube.com/oembed",
            params={"url": link, "format": "json"},
            timeout=5.0,
        )
        response.raise_for_status()
        metadata = response.json()
    except (httpx.HTTPError, ValueError):
        return None

    title = metadata.get("title") if isinstance(metadata, dict) else None
    return title.strip() if isinstance(title, str) else None


def extract_video(
    link: str, notebook_id: str, *, source_id: str | None = None, title: str | None = None
) -> Document:
    messages = [
        {
            "role": "system",
            "content": (
                "Extract study material from the supplied video. Divide it into short, "
                "chronological segments, each covering one coherent topic or step. "
                "Use numeric timestamps in seconds from the beginning of the video, with "
                "0 <= start_seconds < end_seconds <= the video duration. "
                "Write a concise, standalone explanation of each segment, preserving relevant "
                "spoken details and information shown on screen. Use only details supported "
                "by the video. Return only a JSON object with a nonempty segments array. "
                "Each item must have exactly start_seconds, end_seconds, and explanation."
            ),
        },
        {
            "role": "user",
            "content": [
                {"type": "text", "text": "Analyze this video and extract its study segments."},
                {"type": "video_url", "video_url": {"url": link}},
            ],
        },
    ]

    try:
        completion = openrouter_client.chat.completions.create(
            model=settings.gemini_video_model,
            service_tier=settings.gemini_video_service_tier,
            messages=messages,
            response_format={
                "type": "json_schema",
                "json_schema": {"name": "Video", "schema": Video.model_json_schema()},
            },
        )
        text = response_text(completion, empty_message="The model returned no video segments.")
        video = Video.model_validate_json(text)
    except OpenAIError as error:
        raise IngestionError("The video model request failed.") from error
    except HereshkoError as error:
        raise IngestionError(str(error)) from error
    except ValidationError as error:
        raise IngestionError("The model returned invalid video segments.") from error

    return _build_video_document(link, notebook_id, video.segments, source_id=source_id, title=title)


def extract_video_transcript(
    link: str, notebook_id: str, *, source_id: str | None = None, title: str | None = None,
) -> Document:
    url = urlsplit(link)
    if url.hostname == "youtu.be" or url.path.startswith(("/shorts/", "/embed/", "/live/")):
        video_id = url.path.rstrip("/").rsplit("/", 1)[-1]
    else:
        video_id = parse_qs(url.query).get("v", [""])[0]
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", video_id):
        raise IngestionError("Enter a YouTube link to a specific video.")

    unavailable = "Could not load a transcript for this video. Turn off Transcript to use video analysis."
    try:
        track = next(iter(YouTubeTranscriptApi().list(video_id)), None)
        if track is None:
            raise IngestionError(unavailable)
        segments = [
            VideoSegment(
                start_seconds=snippet.start,
                end_seconds=snippet.start + snippet.duration,
                explanation=snippet.text,
            )
            for snippet in track.fetch()
            if snippet.duration > 0 and snippet.text.strip()
        ]
    except (CouldNotRetrieveTranscript, RequestException, ValidationError) as error:
        raise IngestionError(unavailable) from error
    if not segments:
        raise IngestionError(unavailable)

    document = _build_video_document(link, notebook_id, segments, source_id=source_id, title=title)
    document.raw_metadata["transcript"] = True
    return document


def _build_video_document(
    link: str, notebook_id: str, segments: list[VideoSegment], *,
    source_id: str | None, title: str | None,
) -> Document:
    segments = sorted(segments, key=lambda segment: segment.start_seconds)
    blocks = [
        Block(
            type="text",
            text=segment.explanation,
            locations=[
                SourceLocation(
                    timestamp_seconds=segment.start_seconds,
                    end_timestamp_seconds=segment.end_seconds,
                )
            ],
        )
        for segment in segments
    ]
    return Document(
        document_id=source_id or uuid4().hex,
        notebook_id=notebook_id,
        content="\n\n".join(block.text for block in blocks),
        source_type=SourceType.YOUTUBE,
        source_identifier=link,
        title=title or _get_youtube_title(link) or link,
        ingested_at=datetime.now(timezone.utc),
        raw_metadata={"url": link},
        blocks=blocks,
        video_segments=segments,
    )
