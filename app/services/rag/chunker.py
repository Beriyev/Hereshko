from transformers import AutoTokenizer, PreTrainedTokenizerBase

from app.core.normalization import Block, Document, SourceLocation
from app.core.chunking import ParentChunk, ChildChunk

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

def build_children(parent: ParentChunk,max_tokens: int=256) -> list[ChildChunk]:
    child_chunk_list = []
    current_text = ""
    current_locations = []

    def append_child(content: str, locations: list[SourceLocation], child_id: str):
        child_chunk_list.append(
            ChildChunk(
                child_id=child_id,
                parent_id=parent.parent_id,
                document_id=parent.document_id,
                notebook_id=parent.notebook_id,
                content=content,
                source_type=parent.source_type,
                source_name=parent.source_name,
                source_identifier=parent.source_identifier,
                order=len(child_chunk_list) + 1,
                locations=locations,
            )
        )

    def append_image(block: Block):
        marker = block.text.partition("\n")[0]
        append_child(marker, block.locations, block.block_id)

    for block in parent.blocks:
        if current_text and (block.type == "image" or _get_token_count(current_text) >= max_tokens):
            append_child(f"{parent.source_name}\n\n{current_text}", current_locations, str(uuid4()))
            current_text = ""
            current_locations = []
        if block.type == "image":
            append_image(block)
            continue
        breadcrumb = "->".join(block.heading_path)
        block_text = f"{breadcrumb}\n\n{block.text}" if breadcrumb else block.text
        current_text += ("\n\n" if current_text else "") + block_text
        current_locations.extend(block.locations)

    if current_text:
        append_child(f"{parent.source_name}\n\n{current_text}", current_locations, str(uuid4()))

    return child_chunk_list


