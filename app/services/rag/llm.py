import asyncio
import json
import logging
import re

from openai import AsyncOpenAI
from pydantic import ValidationError

from app.config import settings
from app.core.chunking import ChildChunk
from app.core.exceptions import ChatError
from app.core.notebook import GeneratedOverview
from app.schemas.chat import ChatResponse, Citation
from app.services.rag.chunker import tokenizer
from app.services.rag.memory import check_summaries, check_window
from app.storage.database import get_chat_summaries, get_window, save_exchange


logger = logging.getLogger(__name__)


client = AsyncOpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=settings.openrouter_api_key.get_secret_value(),
)

async def generate_preview_summary(source_previews: list[dict]) -> GeneratedOverview:
    previews = []
    for source in source_previews:
        text = source.get("preview_text", "")
        if not text.strip():
            continue
        tokens = await asyncio.to_thread(tokenizer.encode, text, add_special_tokens=False)
        preview = await asyncio.to_thread(tokenizer.decode, tokens[:2000], skip_special_tokens=True)
        previews.append(f"Source: {source.get('title', 'Untitled')}\n{preview}")

    if not previews:
        raise ChatError("No source text is available for a summary.")

    try:
        completion = await client.chat.completions.create(
            model=settings.openrouter_summarizer_model,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "Create a concise notebook title and an informative overview of the "
                        "provided source previews. Return a JSON object with string fields "
                        "title and summary. Do not invent details."
                    ),
                },
                {"role": "user", "content": "\n\n".join(previews)},
            ],
            response_format={"type": "json_object"},
            extra_body={"reasoning": {"enabled": settings.openrouter_summarizer_thinking}},
        )
        if not completion.choices or not completion.choices[0].message.content:
            raise ChatError("The model returned an empty summary.")
        return GeneratedOverview.model_validate(json.loads(completion.choices[0].message.content))
    except ChatError:
        raise
    except (ValueError, ValidationError) as error:
        raise ChatError("The model returned an invalid summary.") from error
    except Exception as error:
        raise ChatError("The summary request failed.") from error


ANSWER_PROMPT = """
You are Hereshko, a helpful study assistant. Answer the user's question using
the supplied source chunks. Use the conversation history to understand the
question and preserve the user's preferences, but use the source chunks as
evidence for claims about the material.

Answer directly and clearly. Explain the important ideas in enough detail for
the user to understand them, and adjust the length to the question. Define
unfamiliar terms, explain how ideas connect, and include a useful example when
the supplied material supports one. If the user asks for a short answer, keep
it short. Do not add unnecessary introductions or repeat the question.

Grounding and citations:
- Each source chunk is supplied with a citation number. Keep that number
  exactly as provided and cite the chunks that support each factual claim.
- Write citations as plain markers such as ||[1]|| or ||[2]||, close to the supported
  sentence or table entry. Use separate markers when multiple sources support a
  claim, for example ||[1]||||[2]||. Do not put markers inside links or code blocks.
- Never invent a citation number, source, quotation, page, or fact. Do not
  assume a statement is supported merely because it appeared in chat history.
- If the chunks do not contain enough information, say what is missing. Do not
  fill gaps with guesses or present an inference as a source statement.
- If sources disagree, describe the disagreement and cite both sides.
- When a source includes a relevant figure marker such as |image|<source_id>:<block_id>|/image|, prioritize including the figure. Copy its complete marker exactly near the supported explanation and cite the source. Never invent or alter an image ID.

Formatting:
- Use Markdown. Highlight important terms and conclusions with **bold**,
  without bolding whole paragraphs.
- Organize longer answers with Markdown headings such as ## Topic and
  ### Subtopic, each on its own line. Use short paragraphs and lists when
  they make the answer easier to follow. Use '-' for bullet points and numbers
  for ordered steps. Do not use single asterisks for bullets or emphasis.
- Use GitHub-flavored Markdown tables for comparisons or structured data when a
  table makes the answer clearer. Include a header and separator row, such as:

  | Concept | Meaning |
  | --- | --- |
  | Example | Explanation ||[1]|| |

  Keep cells concise, put citations in the relevant cells or surrounding text,
  and do not use raw HTML tables.
- Write mathematical symbols, variables, and equations in KaTeX-compatible
  LaTeX. Wrap even standalone symbols in $...$, for example $\\theta$,
  $V_{\\mathrm{out}}$, or $x \\leq 5$. Use $$...$$ on its own lines for
  display equations, and use inline math in Markdown table cells.
- Use standard commands such as \\times, \\pm, \\neq, and \\frac{a}{b}.
  Group multi-character subscripts and superscripts with braces, balance
  braces and math delimiters, and use a single backslash per command.
  Keep Markdown emphasis, code fences, and citation markers outside math.
- Use fenced code blocks for code when appropriate. Do not put citations inside
  a code block; cite the explanation around it instead.

Do not add a separate source list unless the user requests one. The interface
provides the cited sources through their numbered markers.
""".strip()

async def answer_l1(
    notebook_id: str,
    session_id: str | None,
    query: str,
    chunks: list[ChildChunk],
) -> ChatResponse:
    numbered_chunks = {}
    chunk_texts = []
    for number, chunk in enumerate(chunks, start=1):
        numbered_chunks[number] = chunk
        chunk_texts.append(f"Source {number}: {chunk.source_name}\n{chunk.content}")

    image_map = {}

    for chunk in chunks:
        mapped_pairs = re.findall(r"\|image\|([0-9a-f]{32}):([0-9a-f-]{36})\|/image\|",chunk.content)
        for pair in mapped_pairs:
            block = pair[1]
            source = pair[0]
            image_map[block] = source

    memory = []
    if session_id:
        summaries = await asyncio.to_thread(get_chat_summaries, notebook_id, session_id)
        pairs = await asyncio.to_thread(get_window, notebook_id, session_id)
        for summary in summaries:
            memory.append(f"Earlier conversation summary:\n{summary['summary']}")
        for pair in pairs:
            memory.append(f"User: {pair['question']}\nAssistant: {pair['answer']}")

    memory_text = "\n\n".join(memory) or "No previous conversation."
    sources_text = "\n\n".join(chunk_texts) or "No source chunks were retrieved."
    completion = await client.chat.completions.create(
        model=settings.openrouter_chat_model,
        extra_body={"reasoning": {"enabled": False}},
        messages=[
            {"role": "system", "content": ANSWER_PROMPT},
            {
                "role": "user",
                "content": f"Conversation history:\n{memory_text}\n\nQuestion:\n{query}\n\nSource chunks:\n{sources_text}",
            },
        ],
    )

    if not completion.choices or not completion.choices[0].message.content:
        raise ValueError("The model returned an empty answer.")
    answer = completion.choices[0].message.content

    for pair in re.findall(r"\|image\|([0-9a-f]{32}):([0-9a-f-]{36})\|/image\|",answer):
        block = pair[1]
        source = pair[0]
        if image_map.get(block) != source:
            raise ValueError("Wrong Image source used.")

    citation_numbers = re.findall(r"\|\|\[(\d+)\]\|\|", answer)
    citations = []
    seen_numbers = set()
    for number_string in citation_numbers:
        number = int(number_string)
        if number in seen_numbers or number not in numbered_chunks:
            continue
        seen_numbers.add(number)
        chunk = numbered_chunks[number]
        citations.append(Citation(
            marker=number,
            chunk_id=chunk.child_id,
            content=chunk.content,
            source_type=chunk.source_type.value,
            source_name=chunk.source_name,
            locations=chunk.locations,
            source_url=chunk.source_identifier if chunk.source_type.value == "website" else None,
        ))

    response = ChatResponse(answer=answer, sources=citations, images=image_map)
    if session_id:
        await asyncio.to_thread(save_exchange, notebook_id, session_id, query, answer)
        try:
            await check_window(notebook_id, session_id)
            await check_summaries(notebook_id, session_id)
        except Exception:
            logger.exception("Memory compression failed")

    return response
