from transformers import AutoTokenizer, PreTrainedTokenizerBase

from app.core.normalization import Block, Document
from app.core.chunking import ParentChunk, ChildChunk

from langchain_text_splitters import RecursiveCharacterTextSplitter

from uuid import uuid4

tokenizer: PreTrainedTokenizerBase = AutoTokenizer.from_pretrained("Qwen/Qwen3-Embedding-4B")

def _get_token_count(text: str) -> int:
    token_count = len(tokenizer.encode(text,add_special_tokens=False))
    return token_count

def build_parents(document: Document, max_tokens: int = 1500) -> list[ParentChunk]:
    blocks = document.blocks

    parent_chunk_list = []
    current_chunk_locations = []
    current_blocks = []
    current_chunk_text = ""

    for block in blocks:
        if _get_token_count(current_chunk_text) >= max_tokens:
            parent_chunk = ParentChunk(
                parent_id=str(uuid4()),
                document_id=document.document_id,
                notebook_id=document.notebook_id,
                content=current_chunk_text,
                source_identifier=document.source_identifier,
                locations=current_chunk_locations,
                source_type=document.source_type,
                source_name=document.title,
                blocks=current_blocks,
            )
            parent_chunk_list.append(parent_chunk)
            current_chunk_text = ""
            current_chunk_locations = []
            current_blocks = []
        current_chunk_text += "\n\n" + block.text
        current_chunk_locations.extend(block.locations)
        current_blocks.append(block)
    if current_chunk_text:
        parent_chunk_list.append(
            ParentChunk(
                parent_id=str(uuid4()),
                document_id=document.document_id,
                notebook_id=document.notebook_id,
                content=current_chunk_text,
                source_identifier=document.source_identifier,
                locations=current_chunk_locations,
                source_type=document.source_type,
                source_name=document.title,
                blocks=current_blocks,
            )
        )

    return parent_chunk_list

def split_text_blocks(text_blocks: list[str], max_tokens: int):
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=max_tokens,
        chunk_overlap=0,
        length_function=_get_token_count,
    )
    return splitter.split_text("\n\n".join(text_blocks))


def build_children(parent: ParentChunk, max_tokens: int = 256):
    blocks = parent.blocks
    child_chunk_list = []
    parent_content_string_blocks = []

    for block in blocks:
        if block.type in ["text","heading","list","code"]:
            parent_content_string_blocks.append(block.text)
        elif block.type == "table":
            previous_parts = []
            if parent_content_string_blocks:
                previous_parts = split_text_blocks(parent_content_string_blocks, max_tokens=max_tokens)
            for part in previous_parts:
                text_child = ChildChunk(
                    child_id=str(uuid4()),
                    parent_id=parent.parent_id,
                    document_id=parent.document_id,
                    notebook_id=parent.notebook_id,
                    content=f"{parent.source_name}\n\n{part}",
                    source_type=parent.source_type,
                    source_name=parent.source_name,
                    source_identifier=parent.source_identifier,
                )
                child_chunk_list.append(text_child)
            parent_content_string_blocks.clear()
            table_child = ChildChunk(
                child_id=str(uuid4()),
                parent_id=parent.parent_id,
                document_id=parent.document_id,
                notebook_id=parent.notebook_id,
                content=f"{parent.source_name}\n\n{block.text}",
                source_type=parent.source_type,
                source_name=parent.source_name,
                source_identifier=parent.source_identifier,
            )
            child_chunk_list.append(table_child)

    if parent_content_string_blocks:
        remaining_parts = split_text_blocks(parent_content_string_blocks, max_tokens=max_tokens)
        for part in remaining_parts:
            text_child = ChildChunk(
                child_id=str(uuid4()),
                parent_id=parent.parent_id,
                document_id=parent.document_id,
                notebook_id=parent.notebook_id,
                content=f"{parent.source_name}\n\n{part}",
                source_type=parent.source_type,
                source_name=parent.source_name,
                source_identifier=parent.source_identifier,
            )
            child_chunk_list.append(text_child)

    return child_chunk_list


