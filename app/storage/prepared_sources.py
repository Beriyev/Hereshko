import json
from io import BytesIO
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import BinaryIO
from urllib.parse import urlsplit
from uuid import uuid4

from app.core.normalization import SourceType
from app.storage.database import DATA_DIR


PREPARED_SOURCES_DIR = DATA_DIR / "prepared_sources"
UPLOAD_TYPES = {
    ".pdf": SourceType.PDF,
    ".pptx": SourceType.PPTX,
    ".docx": SourceType.DOCX,
    ".txt": SourceType.TXT,
    ".web": SourceType.WEBSITE,
}


def list_prepared_source_ids(notebook_id: str) -> set[str]:
    root = PREPARED_SOURCES_DIR.resolve()
    source_ids = set()
    for path in root.glob("*/source.json"):
        if path.resolve() != path:
            continue
        try:
            metadata = json.loads(path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            continue
        if isinstance(metadata, dict) and metadata.get("notebook_id") == notebook_id:
            source_ids.add(path.parent.name)
    return source_ids


def store_upload(file: BinaryIO, filename: str, notebook_id: str, metadata: dict | None = None) -> dict:
    name = Path(filename).name
    suffix = Path(name).suffix.lower()
    if suffix not in UPLOAD_TYPES:
        raise ValueError(f"Unsupported file extension: {suffix}")

    source_id = uuid4().hex
    directory = PREPARED_SOURCES_DIR / source_id
    directory.mkdir(parents=True, exist_ok=False)
    source_path = directory / name
    record = {
        "source_id": source_id,
        "notebook_id": notebook_id,
        "source_type": UPLOAD_TYPES[suffix].value,
        "filename": name,
        "stored_at": datetime.now(timezone.utc).isoformat(),
        "status": "stored",
    }
    if metadata:
        record.update(metadata)
    try:
        with source_path.open("xb") as destination:
            shutil.copyfileobj(file, destination)
        (directory / "source.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    except Exception:
        shutil.rmtree(directory, ignore_errors=True)
        raise
    return record


def store_website(page: dict, notebook_id: str) -> dict:
    content = page["content"].encode("utf-8")
    return store_upload(BytesIO(content), "website.web", notebook_id,
                        {"url": page.get("url"), "title": page.get("title")})


def store_youtube(url: str, notebook_id: str, *, transcript: bool = False) -> dict:
    url = url.strip()
    parsed = urlsplit(url)
    youtube_hosts = {"youtube.com", "www.youtube.com", "m.youtube.com", "youtu.be"}
    if parsed.scheme not in ("http", "https") or parsed.netloc.lower() not in youtube_hosts:
        raise ValueError("Enter a valid YouTube video URL.")

    source_id = uuid4().hex
    record = {
        "source_id": source_id,
        "notebook_id": notebook_id,
        "source_type": SourceType.YOUTUBE.value,
        "url": url,
        "transcript": transcript,
        "stored_at": datetime.now(timezone.utc).isoformat(),
        "status": "stored",
    }
    directory = PREPARED_SOURCES_DIR / source_id
    directory.mkdir(parents=True, exist_ok=False)
    try:
        (directory / "source.json").write_text(json.dumps(record, indent=2), encoding="utf-8")
    except Exception:
        shutil.rmtree(directory, ignore_errors=True)
        raise
    return record
