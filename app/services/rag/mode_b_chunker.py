from collections.abc import Iterator
from uuid import uuid4

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.core.chunking import ChildChunk, ParentChunk
from app.core.exceptions import IngestionError
from app.core.normalization import Block, Document, SourceType
from app.services.rag.chunker import _get_token_count


SOURCE_TYPES = {SourceType.WEBSITE, SourceType.TXT, SourceType.DOCX}


def _split_text(text: str, max_tokens: int, prefix: str = "") -> Iterator[str]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=max_tokens - _get_token_count(prefix),
        chunk_overlap=0,
        length_function=_get_token_count,
        strip_whitespace=False,
    )

    def fit(piece: str) -> Iterator[str]:
        # Check the actual combined text because adjacent parts can tokenize differently.
        if _get_token_count(prefix + piece) <= max_tokens:
            yield piece
            return
        if len(piece) <= 1:
            raise IngestionError("The chunk token limit is too small for a character in this source.")
        middle = len(piece) // 2
        yield from fit(piece[:middle])
        yield from fit(piece[middle:])

    for piece in splitter.split_text(text):
        yield from fit(piece)


def build_parents(document: Document, max_tokens: int = 1500) -> list[ParentChunk]:
    if not document.content.strip():
        return []
    return [
        ParentChunk(
            parent_id=str(uuid4()),
            document_id=document.document_id,
            notebook_id=document.notebook_id,
            content=text,
            source_type=document.source_type,
            source_name=document.title,
            source_identifier=document.source_identifier,
            blocks=[Block(type="text", text=text)],
        )
        for text in _split_text(document.content, max_tokens)
    ]


def build_children(parent: ParentChunk, max_tokens: int = 256) -> list[ChildChunk]:
    prefix = f"{parent.source_name}\n\n"
    if _get_token_count(prefix) >= max_tokens // 2:
        prefix = ""
    return [
        ChildChunk(
            child_id=str(uuid4()),
            parent_id=parent.parent_id,
            order=order,
            document_id=parent.document_id,
            notebook_id=parent.notebook_id,
            content=prefix + text,
            source_type=parent.source_type,
            source_name=parent.source_name,
            source_identifier=parent.source_identifier,
        )
        for order, text in enumerate(_split_text(parent.content, max_tokens, prefix), start=1)
    ]
