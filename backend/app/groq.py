import logging
import time
from collections import deque

import httpx
from fastapi import HTTPException

from app.config import settings

logger = logging.getLogger("uvicorn.error")

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = "openai/gpt-oss-120b"
MAX_COMPLETION_TOKENS = 1000

# The model sometimes writes special hyphens and spaces. Plain ones let us find
# product names in its reply.
PLAIN_CHARACTERS = str.maketrans({"\u2010": "-", "\u2011": "-", "\u00a0": " ", "\u202f": " "})

# Every call to the LLM, from any visitor, counts towards one daily limit
# (LLM_DAILY_LIMIT), so the free Groq quota can't be used up. Kept in memory, like
# the other limits: it restarts with the app and assumes one running backend.
llm_calls: deque[float] = deque()


def llm_calls_today() -> int:
    now = time.monotonic()
    while llm_calls and now - llm_calls[0] >= 86_400:
        llm_calls.popleft()
    return len(llm_calls)


def count_llm_call() -> None:
    now = time.monotonic()
    while llm_calls and now - llm_calls[0] >= 86_400:
        llm_calls.popleft()
    if len(llm_calls) >= settings.llm_daily_limit:
        logger.warning("The daily LLM limit of %s calls was reached", settings.llm_daily_limit)
        raise HTTPException(429, "The assistant has reached its daily limit. Please try again tomorrow.")
    llm_calls.append(now)


def complete(messages: list[dict], tools: list[dict] | None = None, tool_choice: str = "auto") -> dict:
    """Send a conversation to the LLM and return its message: {"content", "tool_calls"}.

    With tools, the model may ask for tools to be run instead of answering. The
    caller runs them (after checking the arguments) and calls this again.
    """
    if not settings.groq_api_key:
        raise HTTPException(503, "The assistant is not configured")
    count_llm_call()

    body = {
        "model": GROQ_MODEL,
        "messages": messages,
        # Low temperature = less random, so the model sticks to the facts given.
        "temperature": 0.2,
        # This model "thinks" before answering. Keep that short and hidden.
        "reasoning_effort": "low",
        "include_reasoning": False,
        "max_completion_tokens": MAX_COMPLETION_TOKENS,
    }
    if tools:
        body["tools"] = tools
        body["tool_choice"] = tool_choice
    try:
        response = httpx.post(
            GROQ_URL,
            headers={"Authorization": f"Bearer {settings.groq_api_key}"},
            json=body,
            timeout=20,
        )
        response.raise_for_status()
        message = response.json()["choices"][0]["message"]
    except httpx.HTTPStatusError as error:
        status = error.response.status_code
        logger.error("Groq returned %s: %s", status, error.response.text[:300])
        if status == 429:
            raise HTTPException(429, "The assistant is busy. Try again in a minute.")
        raise HTTPException(502, "The assistant is unavailable")
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as error:
        logger.error("Groq request failed: %r", error)
        raise HTTPException(502, "The assistant is unavailable")

    tool_calls = message.get("tool_calls") or []
    content = clean_reply(message.get("content") or "")
    if not content and not tool_calls:
        logger.error("Groq returned an empty reply")
        raise HTTPException(502, "The assistant is unavailable")
    return {"content": content, "tool_calls": tool_calls}


def clean_reply(text: str) -> str:
    # The chat shows plain text, so remove any **bold** markers.
    return text.translate(PLAIN_CHARACTERS).replace("**", "").strip()


def ask_groq(messages: list[dict]) -> str:
    """Send a conversation to the LLM and return its reply."""
    reply = complete(messages)["content"]
    if not reply:
        raise HTTPException(502, "The assistant is unavailable")
    return reply
