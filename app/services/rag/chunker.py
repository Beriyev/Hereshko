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


def build_children(parent: ParentChunk,max_tokens: int=256) -> list[ChildChunk]:
    groups = []
    current = []
    current_path = []

    for block in parent.blocks:
        if block.type not in ["text","heading","list","code","table"]:
            continue

        if current and (block.type == "table" or block.heading_path != current_path):
            groups.append((current_path,current,False))
            current = []

        if block.type == "table":
            groups.append((block.heading_path,[block.text],True))
        else:
            current_path = block.heading_path
            current.append(block.text)

    if current:
        groups.append((current_path,current,False))

    child_chunk_list = []

    for heading_path, text_blocks, is_table in groups:
        breadcrumb = "->".join(heading_path)
        prefix = f"{parent.source_name}\n{breadcrumb}" if breadcrumb else parent.source_name
        parts = text_blocks if is_table else split_text_blocks(text_blocks,max_tokens=max_tokens)

        for part in parts:
            child_chunk_list.append(
                ChildChunk(
                    child_id=str(uuid4()),
                    parent_id=parent.parent_id,
                    document_id=parent.document_id,
                    notebook_id=parent.notebook_id,
                    content=f"{prefix}\n\n{part}",
                    source_type=parent.source_type,
                    source_name=parent.source_name,
                    source_identifier=parent.source_identifier,
                )
            )

    return child_chunk_list


