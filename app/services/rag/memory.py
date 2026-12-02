import asyncio

from openai import AsyncOpenAI
from app.storage.database import (
    get_window,
    get_chat_summaries,
    save_exchange,
    delete_chat_session,
    save_window_summary,
    save_combined_summary,
)

from app.config import settings

client = AsyncOpenAI(
    base_url="https://openrouter.ai/api/v1",
    api_key=settings.openrouter_api_key.get_secret_value(),
)

async def compress_window(notebook_id: str, session_id: str) -> str:
    window_pairs = await asyncio.to_thread(get_window, notebook_id, session_id)
    if not window_pairs:
        raise ValueError("There are no window pairs to summarize.")

    pair_string_parts = []

    for pair in window_pairs:
        pair_string_parts.append(pair["question"]+"\n"+pair["answer"])

    pair_string = "\n\n".join(pair_string_parts)

    completion = await client.chat.completions.create(
        model=settings.openrouter_summarizer_model,
        messages=[
            {
                "role": "system",
                "content": (
                    "Summarize this conversation for future context. Preserve important "
                    "facts, decisions, user preferences, and unresolved questions. "
                    "Do not invent details."
                ),
            },
            {"role": "user", "content": pair_string},
        ],
        extra_body={"reasoning": {"enabled": settings.openrouter_summarizer_thinking}},
    )

    summary = completion.choices[0].message.content
    if not summary:
        raise ValueError("The model returned an empty summary.")

    pair_ids = [pair["pair_id"] for pair in window_pairs]
    await asyncio.to_thread(save_window_summary, notebook_id, session_id, summary, pair_ids)
    return summary


async def compress_summaries(notebook_id: str, session_id: str) -> str:
    summaries = await asyncio.to_thread(get_chat_summaries, notebook_id, session_id)
    if not summaries:
        raise ValueError("There are no summary blocks to compress.")
    summary_text = "\n\n".join(item["summary"] for item in summaries)

    completion = await client.chat.completions.create(
        model=settings.openrouter_summarizer_model,
        messages=[
            {
                "role": "system",
                "content": (
                    "Combine these conversation summaries into one summary for future "
                    "context. Preserve important facts, decisions, user preferences, "
                    "and unresolved questions. Do not invent details."
                ),
            },
            {"role": "user", "content": summary_text},
        ],
        extra_body={"reasoning": {"enabled": settings.openrouter_summarizer_thinking}},
    )

    summary = completion.choices[0].message.content
    if not summary:
        raise ValueError("The model returned an empty summary.")

    summary_ids = [item["summary_id"] for item in summaries]
    await asyncio.to_thread(save_combined_summary, notebook_id, session_id, summary, summary_ids)
    return summary


async def check_window(notebook_id: str, session_id: str) -> str | None:
    window_pairs = await asyncio.to_thread(get_window, notebook_id, session_id)
    if len(window_pairs) >= 5:
        return await compress_window(notebook_id, session_id)
    return None


async def check_summaries(notebook_id: str, session_id: str) -> str | None:
    summaries = await asyncio.to_thread(get_chat_summaries, notebook_id, session_id)
    if len(summaries) >= 10:
        return await compress_summaries(notebook_id, session_id)
    return None
