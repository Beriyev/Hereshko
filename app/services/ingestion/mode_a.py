from app.core.normalization import Document, Block, SourceType
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from app.core.exceptions import IngestionError
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import HeadingHierarchyOptions, PdfPipelineOptions
from docling.document_converter import DocumentConverter, PdfFormatOption
from docling_core.types.doc.items.text import SectionHeaderItem
from docling_core.types.doc.items.node import DocItem
from docling_core.types.doc.items.text import TextItem
from docling_core.types.doc.items.table.table import TableItem
from app.core.normalization import SourceLocation
import json

pipeline_options = PdfPipelineOptions(
    heading_hierarchy_options=HeadingHierarchyOptions(
        enabled=True,
        max_level=6,
    )
)

pdf_converter = DocumentConverter(
    format_options={
        InputFormat.PDF: PdfFormatOption(pipeline_options=pipeline_options)
    }
)
pdf_converter_lock = Lock()

def ingest_pdf(path: Path, source_id: str, notebook_id: str, filename: str) -> Document:
    suff = path.suffix.lower()
    metadata_path = path.parent/"source.json"

    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))

    if suff != ".pdf":
        raise IngestionError("The uploaded file is not a PDF.")

    with pdf_converter_lock:
        document = pdf_converter.convert(path).document
    return _build_document(document, source_id, notebook_id, filename, metadata, SourceType.PDF)


def ingest_pptx(path: Path, source_id: str, notebook_id: str, filename: str) -> Document:
    if path.suffix.lower() != ".pptx":
        raise IngestionError("The uploaded file is not a PPTX.")

    metadata = json.loads((path.parent / "source.json").read_text(encoding="utf-8"))
    document = DocumentConverter().convert(path).document
    return _build_document(document, source_id, notebook_id, filename, metadata, SourceType.PPTX)


def _build_document(document, source_id: str, notebook_id: str, filename: str,
                    metadata: dict, source_type: SourceType) -> Document:
    blocks_list = []

    active_headings: list[tuple[int,str]] = [] 

    for item,level in document.iterate_items():
        if isinstance(item,SectionHeaderItem):
            current_level = item.level
            while active_headings and active_headings[-1][0]>=current_level:
                active_headings.pop()
            active_headings.append((current_level,item.text))
        heading_path = [lvl for _,lvl in active_headings]

        block_type = "null"

        if isinstance(item,DocItem):
            label = item.label.value

            if label == "section_header":
                block_type = "heading"
            elif label == "list_item":
                block_type = "list"
            elif label == "code":
                block_type = "code"
            elif label == "table":
                block_type = "table"
            elif label in ("text", "paragraph", "title", "caption"):
                block_type = "text"
            else:
                continue

            locations = [
                SourceLocation(slide_number=provenance.page_no) if source_type == SourceType.PPTX
                else SourceLocation(page_number=provenance.page_no)
                for provenance in item.prov
            ]

            if block_type in ["heading","list","code","text"] and isinstance(item,TextItem):
                text = item.text
                block = Block(
                    type=block_type,
                    text=text,
                    heading_level=item.level if isinstance(item, SectionHeaderItem) else None,
                    heading_path=heading_path,
                    locations=locations,
                )
                blocks_list.append(block)
            elif block_type == "table" and isinstance(item,TableItem):
                text = item.export_to_html(doc = document)
                block = Block(
                    type=block_type,
                    text=text,
                    heading_level=None,
                    heading_path=heading_path,
                    locations=locations,
                )
                blocks_list.append(block)           

    document = Document(
        document_id=source_id,
        notebook_id=notebook_id,
        content="\n\n".join(block.text for block in blocks_list),
        source_type=source_type,
        source_identifier=filename,
        title=filename,
        ingested_at=datetime.now(timezone.utc),
        raw_metadata=metadata,
        blocks=blocks_list,
    )     

    return document

            
                
        

