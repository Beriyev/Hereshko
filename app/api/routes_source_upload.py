import asyncio

from fastapi import APIRouter, File, Form, HTTPException, UploadFile

from app.storage.database import get_notebook
from app.storage.prepared_sources import store_upload, store_website, store_youtube
from app.services.scraper.scraper import scrape


router = APIRouter(prefix="/sources/prepared", tags=["source preparation"])


@router.post("/upload", status_code=201)
async def upload_source(file: UploadFile = File(...), notebook_id: str = Form(...)) -> dict:
    if not file.filename:
        raise HTTPException(status_code=400, detail="Filename is missing.")
    if await asyncio.to_thread(get_notebook, notebook_id) is None:
        raise HTTPException(status_code=404, detail="Notebook not found.")
    try:
        return await asyncio.to_thread(store_upload, file.file, file.filename, notebook_id)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    finally:
        await file.close()


@router.post("/website", status_code=201)
async def upload_website(url: str = Form(...), notebook_id: str = Form(...)) -> dict:
    if await asyncio.to_thread(get_notebook, notebook_id) is None:
        raise HTTPException(status_code=404, detail="Notebook not found.")
    page = await scrape(url)
    if not page or not page.get("content"):
        raise HTTPException(status_code=400, detail="Could not extract website content.")
    return await asyncio.to_thread(store_website, page, notebook_id)


@router.post("/youtube", status_code=201)
async def upload_youtube(url: str = Form(...), notebook_id: str = Form(...), transcript: bool = Form(False)) -> dict:
    if await asyncio.to_thread(get_notebook, notebook_id) is None:
        raise HTTPException(status_code=404, detail="Notebook not found.")
    try:
        return await asyncio.to_thread(store_youtube, url, notebook_id, transcript=transcript)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
