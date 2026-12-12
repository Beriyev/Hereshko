import asyncio
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path

from app.core.summarization import Section
from app.services.ingestion.summary_generation import summarize_sections
from app.storage.persistence import load_document, load_summaries, persist_summaries

router = APIRouter(prefix="/sources", tags=["source summaries"])


@router.get("/{source_id}/summaries", response_model=list[Section])
def get_source_summaries(
    source_id: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]+$")],
) -> list[Section]:
    try:
        return load_summaries(source_id)
    except FileNotFoundError:
        return []


@router.post("/{source_id}/summaries", response_model=list[Section])
async def generate_source_summaries(
    source_id: Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]+$")],
) -> list[Section]:
    try:
        document = await asyncio.to_thread(load_document, source_id)
    except FileNotFoundError as error:
        raise HTTPException(status_code=404, detail="No saved document found for this source.") from error

    summaries = await summarize_sections(document)
    if not summaries:
        raise HTTPException(status_code=502, detail="No summaries were generated for this source.")

    formulae = []
    for section in summaries:
        for formula in section.formulas:
            chapter = formula.chapter_name or section.section_name
            formulae.append(f"{formula.formula_name}\n{chapter}\n{formula.expression}\n{formula.description}")

    await asyncio.to_thread(persist_summaries, source_id, summaries, "\n\n".join(formulae))
    return summaries
