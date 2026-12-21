import json
from datetime import datetime, timezone
from pathlib import Path
from threading import Lock
from uuid import uuid4

import torch
from docling.datamodel.accelerator_options import AcceleratorDevice, AcceleratorOptions
from docling.datamodel.base_models import InputFormat
from docling.datamodel.pipeline_options import HeadingHierarchyOptions, PdfPipelineOptions
from docling.document_converter import DocumentConverter, PdfFormatOption, PowerpointFormatOption
from docling.datamodel.backend_options import MsPowerpointBackendOptions
from docling_core.types.doc.items.node import DocItem
from docling_core.types.doc.items.picture.picture import PictureItem
from docling_core.types.doc.items.table.table import TableItem
from docling_core.types.doc.items.text import SectionHeaderItem, TextItem
from docling.datamodel.pipeline_options import ConvertPipelineOptions
from app.core.exceptions import IngestionError
from app.core.normalization import Block, Document, SourceLocation, SourceType
from app.storage.persistence import document_directory

import asyncio

EXCLUDED_PICTURE_LABELS = {
    "logo", "icon", "stamp", "signature", "qr_code", "bar_code",
    "calendar", "crossword_puzzle", "music", "other",
}
MIN_EXCLUSION_CONFIDENCE = 0.8

pdf_pipeline_options = PdfPipelineOptions(
    accelerator_options=AcceleratorOptions(
        device=AcceleratorDevice.CUDA if torch.cuda.is_available() else AcceleratorDevice.CPU,
    ),
    heading_hierarchy_options=HeadingHierarchyOptions(
        enabled=True,
        max_level=6,
    ),
    do_formula_enrichment=True,
    do_picture_classification=True,
    generate_picture_images=True,
    images_scale=2.0
)

ppt_pipeline_options = PowerpointFormatOption(
    pipeline_options=ConvertPipelineOptions(
        do_picture_classification=True,
        accelerator_options=AcceleratorOptions(
            device=(
                AcceleratorDevice.CUDA if torch.cuda.is_available() else AcceleratorDevice.CPU
            )
        )
    ),
    backend_options=MsPowerpointBackendOptions(
        render_chart_images=True,
        enable_local_fetch=False,
        enable_remote_fetch=False,
        kind='pptx'
    )
)

pdf_converter_lock = Lock()
pdf_converters: dict[bool, DocumentConverter] = {}

ppt_converter = DocumentConverter(
    format_options={
        InputFormat.PPTX: ppt_pipeline_options
    }
)
ppt_converter_lock = Lock()

def _sync_convert_pdf(path: Path, ocr_enabled: bool = False):
    with pdf_converter_lock:
        if ocr_enabled not in pdf_converters:
            options = pdf_pipeline_options.model_copy(deep=True)
            options.do_ocr = ocr_enabled
            pdf_converters[ocr_enabled] = DocumentConverter(
                format_options={InputFormat.PDF: PdfFormatOption(pipeline_options=options)}
            )
        return pdf_converters[ocr_enabled].convert(path).document

def _sync_convert_pptx(path: Path):
    with ppt_converter_lock:
        return ppt_converter.convert(path).document

async def ingest_pdf(path: Path, source_id: str, notebook_id: str, filename: str, ocr_enabled: bool = False) -> Document:
    suff = path.suffix.lower()
    metadata_path = path.parent/"source.json"

    metadata = json.loads(metadata_path.read_text(encoding="utf-8"))

    if suff != ".pdf":
        raise IngestionError("The uploaded file is not a PDF.")

    document = await asyncio.to_thread(_sync_convert_pdf, path=path, ocr_enabled=ocr_enabled)
    return await _build_document(document, source_id, notebook_id, filename, metadata, SourceType.PDF)


async def ingest_pptx(path: Path, source_id: str, notebook_id: str, filename: str) -> Document:
    if path.suffix.lower() != ".pptx":
        raise IngestionError("The uploaded file is not a PPTX.")

    metadata = json.loads((path.parent / "source.json").read_text(encoding="utf-8"))
    document = await asyncio.to_thread(_sync_convert_pptx,path=path)
    return await _build_document(document, source_id, notebook_id, filename, metadata, SourceType.PPTX)


async def _build_document(document, source_id: str, notebook_id: str, filename: str,
                    metadata: dict, source_type: SourceType) -> Document:
    blocks_list = []

    active_headings: list[tuple[int,str]] = [] 

    for item,_ in document.iterate_items():
        block_id = str(uuid4())

        if isinstance(item,SectionHeaderItem):
            current_level = item.level
            while active_headings and active_headings[-1][0]>=current_level:
                active_headings.pop()
            active_headings.append((current_level,item.text))

        heading_path = [lvl for _,lvl in active_headings]

        image = None

        if isinstance(item,PictureItem):
            classification = item.meta.classification if item.meta else None
            if classification and classification.predictions:
                prediction = classification.get_main_prediction()
                if (
                    prediction.class_name in EXCLUDED_PICTURE_LABELS
                    and prediction.confidence is not None
                    and prediction.confidence >= MIN_EXCLUSION_CONFIDENCE
                ):
                    continue
            image = item.get_image(document)
            if image is None:
                continue
        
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
            elif label == "picture":
                block_type = "image"
            elif label in ("text", "paragraph", "title", "caption", "formula"):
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
                    block_id=block_id,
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
                    block_id=block_id,
                    type=block_type,
                    text=text,
                    heading_level=None,
                    heading_path=heading_path,
                    locations=locations,
                )
                blocks_list.append(block)   
            elif block_type == "image" and isinstance(item, PictureItem) and image is not None:
                caption = item.caption_text(document) or "Figure from the source document."
                block = Block(
                    block_id=block_id,
                    type="image",
                    text=f"|image|{source_id}:{block_id}|/image|\n{caption}",
                    heading_level=None,
                    heading_path=heading_path,
                    locations=locations
                )
                image_directory = document_directory(source_id) / "images"
                image_directory.mkdir(parents=True, exist_ok=True)
                image.save(image_directory / f"{block_id}.png", format="PNG")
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

            
                
        

