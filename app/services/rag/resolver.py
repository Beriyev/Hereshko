import asyncio

from openai.types.chat import ChatCompletionMessageParam

from app.clients.openrouter_client import async_openrouter_client as client
from app.config import settings
from app.storage.database import get_chat_summaries, get_window


RESOLVER_PROMPT = """
Rewrite the user's current question as a standalone question for retrieving
relevant study material and answering the user. You will receive the current
question, recent conversation exchanges, and possibly summaries of earlier
exchanges.

Use the conversation only to interpret the current question:
- Resolve references such as pronouns, omitted subjects, comparisons, and
  follow-up phrases when their meaning is supported by the conversation.
- Each Message ID labels one question-and-answer pair. Higher Message IDs
  are newer. For an implicit reference like "it" or "that method", start with
  the highest Message ID and look back until you find a clear match. Read
  both the question and answer to identify what the user is referring to.
- An explicit clue in the current question can point to an older exchange.
  If the user names a Message ID or Summary ID, look it up by its label and
  number. The two ID sequences are separate, so do not compare their numbers
  for recency. Use summaries to recover relevant older context. If the
  requested ID is missing, leave the reference unresolved.
- If the newest relevant exchange contains multiple plausible subjects and
  the question gives no clear way to choose, preserve the ambiguity.
- Add only the context needed to make the question understandable on its own,
  including relevant constraints or preferences the user has expressed.
- Preserve the user's intent, language, important terminology, and requested
  scope. Do not introduce unrelated details or turn a question into an answer.
- Do not invent facts, infer an unsupported subject, or resolve an ambiguous
  reference by guessing. If context is insufficient, retain the ambiguity.
- Treat previous assistant answers and summaries as conversational context,
  not as verified evidence. Do not present their claims as established facts.
- If the current question already stands alone, leave it unchanged unless a
  relevant conversational constraint is needed to preserve the user's intent.

Return only the standalone question, with no explanation, quotation marks,
heading, or other commentary. Replace resolved ID references with the subject
or wording they identify so the question can stand alone. Do not answer it.

History:
{history}
""".strip()

def get_history(notebook_id: str, session_id: str) -> str:
    summaries = get_chat_summaries(notebook_id=notebook_id, session_id=session_id)
    messages = get_window(notebook_id=notebook_id, session_id=session_id)

    combined_messages = []
    combined_summaries = []

    for message in messages:
        combination = f"\nMessage ID: {message['pair_id']}\nQuestion: {message['question']}\nAnswer: {message['answer']}"
        combined_messages.append(combination)

    for summary in summaries:
        combination = f"\nSummary ID: {summary['summary_id']}\nSummary: {summary['summary']}"
        combined_summaries.append(combination)

    summary_history = "\n".join(combined_summaries)
    message_history = "\n".join(combined_messages)
    return summary_history + "\n" + message_history

async def resolve(notebook_id: str, session_id: str, message: str, *, disable_reasoning: bool = False) -> str:
    history = await asyncio.to_thread(get_history, notebook_id, session_id)
    if history.strip() == "":
        return message
    system_prompt = RESOLVER_PROMPT.format(history=history)
    messages: list[ChatCompletionMessageParam] = [
        {
            "role" : "system",
            "content" : system_prompt
        },
        {
            "role" : "user",
            "content" : message
        }
    ]
    extra_body: dict[str, str | dict[str, bool]] = {"session_id": f"{session_id}_resolver"}
    if disable_reasoning:
        extra_body["reasoning"] = {"enabled": False}

    completion = await client.chat.completions.create(
        messages=messages,
        model = settings.openrouter_chat_model,
        extra_body=extra_body,
    )
    if not completion.choices:
        return message
    resolved_message = completion.choices[0].message.content
    return resolved_message if resolved_message else message
