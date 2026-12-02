import json
from datetime import datetime, timezone
from pathlib import Path

from docx import Document as WordDocument
from docx.table import Table
from docx.text.paragraph import Paragraph

from app.core.exceptions import IngestionError
from app.core.normalization import Block, Document, SourceType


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
