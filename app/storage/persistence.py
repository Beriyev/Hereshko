import json
import re
import tempfile
from pathlib import Path, PureWindowsPath
from threading import Lock
from uuid import NAMESPACE_URL, uuid5

from pydantic import TypeAdapter

from app.core.normalization import Document
from app.schemas.graphweaver import SaveMindMapRequest, SavedMindMap
from app.core.summarization import Section
from app.storage.database import DATA_DIR

persist_dir = DATA_DIR / "persist"
mindmap_write_lock = Lock()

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

def load_summaries(document_id: str) -> list[Section]:
    path = document_directory(document_id=document_id) / "summaries.json"
    summaries = json.loads(path.read_bytes())
    if isinstance(summaries,list):
        for index, summary in enumerate(summaries):
            if isinstance(summary,dict) and "section_id" not in summary:
                summary["section_id"] = uuid5(NAMESPACE_URL,f"hereshko:{document_id}:section:{index}")
    return TypeAdapter(list[Section]).validate_python(summaries)


def list_mindmaps(document_id: str) -> list[str]:
    directory = document_directory(document_id) / "maps"
    return sorted((path.stem for path in directory.glob("*.json") if path.is_file()), key=str.casefold)


def validate_map_title(title: str) -> None:
    if (
        not title or not title.isprintable() or title.endswith(".")
        or len(title.encode("utf-8")) > 240
        or any(character in '<>:"/\\|?*' for character in title)
        or PureWindowsPath(title).is_reserved()
    ):
        raise ValueError("Enter a title that can be used as a filename.")


def load_mindmap(document_id: str, name: str) -> SavedMindMap:
    validate_map_title(name)
    path = document_directory(document_id) / "maps" / f"{name}.json"
    return SavedMindMap.model_validate_json(path.read_bytes())


def persist_mindmap(document_id: str, request: SaveMindMapRequest) -> SavedMindMap:
    title = request.title.strip()
    validate_map_title(title)
    directory = document_directory(document_id) / "maps"
    saved = SavedMindMap(name=title, query=(request.query or "").strip() or None, nodes=request.nodes)
    with mindmap_write_lock:
        directory.mkdir(parents=True, exist_ok=True)
        if any(name.casefold() == title.casefold() for name in list_mindmaps(document_id)):
            raise FileExistsError(title)
        write_atomic(directory / f"{title}.json", saved.model_dump_json(indent=2).encode("utf-8"), replace=False)
    return saved


def write_atomic(path: Path, data: bytes, *, replace: bool = True) -> None:
    file = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temporary_path = Path(file.name)
    try:
        with file:
            file.write(data)
        if replace:
            temporary_path.replace(path)
        else:
            path.hardlink_to(temporary_path)
    finally:
        temporary_path.unlink(missing_ok=True)


def persist_summaries(document_id: str, summaries: list[Section], formulae: str) -> Path:
    directory = document_directory(document_id=document_id)
    summaries_path = directory / "summaries.json"
    files = (
        (summaries_path, TypeAdapter(list[Section]).dump_json(summaries, indent=2)),
        (directory / "formulae.txt", formulae.encode("utf-8")),
    )
    for path, data in files:
        write_atomic(path, data)
    return summaries_path

