import json
import re
import tempfile
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from pydantic import TypeAdapter

from app.core.normalization import Document
from app.core.summarization import Section
from app.storage.database import DATA_DIR

persist_dir = DATA_DIR / "persist"

def document_directory(document_id: str) -> Path:
    if not re.fullmatch(r"[A-Za-z0-9-_]+",document_id):
        raise ValueError("Invalid Document ID")
    return persist_dir / document_id

def persist_document(document: Document) -> Path:
    directory = document_directory(document_id=document.document_id)
    directory.mkdir(parents=True,exist_ok=True)
    path = directory / "document.json"
    path.write_text(
        data=document.model_dump_json(indent=2),
        encoding="utf-8"
    )
    return path

def load_document(document_id: str) -> Document:
    directory = document_directory(document_id=document_id)
    path = Path(directory / "document.json")
    return Document.model_validate_json(path.read_text(encoding="utf-8"))

def persist_image_description(directory: Path, block_id: str, description: str) -> None:
    path = directory / f"{block_id}_description.txt"
    path.write_text(description, encoding="utf-8")

def load_chapter_summaries(document_id: str) -> str:
    directory = document_directory(document_id=document_id)
    path = directory / "chapter_summaries.txt"
    return path.read_text(encoding="utf-8")

def load_summaries(document_id: str) -> list[Section]:
    path = document_directory(document_id=document_id) / "summaries.json"
    summaries = json.loads(path.read_bytes())
    if isinstance(summaries,list):
        for index, summary in enumerate(summaries):
            if isinstance(summary,dict) and "section_id" not in summary:
                summary["section_id"] = uuid5(NAMESPACE_URL,f"hereshko:{document_id}:section:{index}")
    return TypeAdapter(list[Section]).validate_python(summaries)

def persist_summaries(document_id: str, summaries: list[Section], formulae: str) -> Path:
    directory = document_directory(document_id=document_id)
    summaries_path = directory / "summaries.json"
    files = (
        (summaries_path, TypeAdapter(list[Section]).dump_json(summaries, indent=2)),
        (directory / "formulae.txt", formulae.encode("utf-8")),
    )
    for path, data in files:
        file = tempfile.NamedTemporaryFile(dir=directory, delete=False)
        temporary_path = Path(file.name)
        try:
            with file:
                file.write(data)
            temporary_path.replace(path)
        finally:
            temporary_path.unlink(missing_ok=True)
    return summaries_path

