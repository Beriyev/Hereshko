import json
import logging
from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from threading import Lock
from uuid import uuid4

import torch
from openai import APIError, APIStatusError, AsyncOpenAI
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
from PIL.Image import Image

from app.clients.openrouter_client import response_text
from app.config import settings
from app.core.exceptions import IngestionError
from app.core.normalization import Block, Document, SourceLocation, SourceType
from app.storage.persistence import document_directory

import asyncio

logger = logging.getLogger(__name__)

EXCLUDED_PICTURE_LABELS = {
    "logo", "icon", "stamp", "signature", "qr_code", "bar_code",
    "calendar", "crossword_puzzle", "music", "other",
}
MIN_EXCLUSION_CONFIDENCE = 0.8
SKIP_IMAGE = "SKIP_IMAGE"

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

picture_client = AsyncOpenAI(
    api_key=settings.openrouter_api_key.get_secret_value() or "missing-openrouter-api-key",
    base_url="https://openrouter.ai/api/v1",
)

async def _describe_images(image: Image, heading_path: str, caption: str) -> str|None:
    resized_image = image.copy()
    resized_image.thumbnail((1280,1280))

    buffer = BytesIO()
    resized_image.save(buffer,format="PNG")
    encoded_image = b64encode(buffer.getvalue()).decode("ascii")
    response = await picture_client.chat.completions.create(
        model=settings.openrouter_vlm_model,
        max_tokens=600,
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "text",
                        "text": (
                            "Only describe images with substantive content useful for document retrieval, "
                            "such as a diagram, chart, informative photograph, or readable source material. "
                            "If the image is blank or contains only decoration, a logo, a watermark, "
                            f"or slide background graphics, return exactly {SKIP_IMAGE}. "
                            "Judge the visible image itself. A caption or section heading alone does not "
                            "make the image informative. For informative images, describe them concisely. "
                            "Include visible labels, arrows, and relationships. "
                            "Distinguish visible details from inferences, and "
                            "say when a detail is unclear.\n\n"
                            f"Section: {heading_path}\n"
                            f"Caption: {caption}"
                        ),
                    },
                    {
                        "type": "image_url",
                        "image_url": {
                            "url": f"data:image/png;base64,{encoded_image}"
                        },
                    },
                ],
            }
        ],
    )
    if not response.choices:
        return None
    description = response.choices[0].message.content
    return (description or "").strip() or None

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
    job_list = []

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
        heading = ""
        caption=""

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
            heading = "->".join(heading_path)
            caption = item.caption_text(document)
        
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
                caption = caption or ""
                block = Block(
                    block_id=block_id,
                    type="text",
                    text=f"|image|{source_id}:{block_id}|/image|\n{caption or 'Figure from the source document.'}",
                    heading_level=None,
                    heading_path=heading_path,
                    locations=locations
                )
                blocks_list.append(block)

                task = asyncio.create_task(_describe_images(image=image, heading_path=heading, caption=caption))
                job_list.append((block, image, task))
    descriptions = await asyncio.gather(*(job for _, _, job in job_list), return_exceptions=True)
    skipped_descriptions = 0
    discarded_image_ids = set()
    for (block, image, _), description in zip(job_list, descriptions):
        if description == SKIP_IMAGE:
            discarded_image_ids.add(block.block_id)
            continue
        if isinstance(description, APIStatusError) and description.status_code == 402:
            skipped_descriptions += 1
        elif isinstance(description, APIError):
            logger.warning("Could not describe figure %s in source %s: %s", block.block_id, source_id, description)
        elif isinstance(description, BaseException):
            raise description

        image_directory = document_directory(source_id) / "images"
        image_directory.mkdir(parents=True, exist_ok=True)
        image.save(image_directory / f"{block.block_id}.png", format="PNG")
        if isinstance(description, str):
            block.text = f"|image|{source_id}:{block.block_id}|/image|\n{description}"
            description_path = image_directory / f"{block.block_id}_description.txt"
            description_path.write_text(description,encoding="utf-8")
    if skipped_descriptions:
        logger.warning("OpenRouter returned 402 for %d figure descriptions in source %s", skipped_descriptions, source_id)

    blocks_list = [block for block in blocks_list if block.block_id not in discarded_image_ids]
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

            
                
        

