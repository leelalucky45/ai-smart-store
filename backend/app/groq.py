import logging

import httpx
from fastapi import HTTPException

from app.config import settings

logger = logging.getLogger("uvicorn.error")

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = "openai/gpt-oss-120b"

# The model sometimes writes special hyphens and spaces. Plain ones let us find
# product names in its reply.
PLAIN_CHARACTERS = str.maketrans({"\u2010": "-", "\u2011": "-", "\u00a0": " ", "\u202f": " "})


def ask_groq(messages: list[dict]) -> str:
    """Send a conversation to the LLM and return its reply."""
    if not settings.groq_api_key:
        raise HTTPException(503, "The assistant is not configured")

    try:
        response = httpx.post(
            GROQ_URL,
            headers={"Authorization": f"Bearer {settings.groq_api_key}"},
            json={
                "model": GROQ_MODEL,
                "messages": messages,
                # Low temperature = less random, so the model sticks to the facts given.
                "temperature": 0.2,
                # This model "thinks" before answering. Keep that short and hidden.
                "reasoning_effort": "low",
                "include_reasoning": False,
                "max_completion_tokens": 1000,
            },
            timeout=20,
        )
        response.raise_for_status()
        reply = response.json()["choices"][0]["message"]["content"]
    except httpx.HTTPStatusError as error:
        status = error.response.status_code
        logger.error("Groq returned %s: %s", status, error.response.text[:300])
        if status == 429:
            raise HTTPException(429, "The assistant is busy. Try again in a minute.")
        raise HTTPException(502, "The assistant is unavailable")
    except (httpx.HTTPError, ValueError, KeyError, IndexError) as error:
        logger.error("Groq request failed: %r", error)
        raise HTTPException(502, "The assistant is unavailable")

    if not reply or not reply.strip():
        logger.error("Groq returned an empty reply")
        raise HTTPException(502, "The assistant is unavailable")
    # The chat shows plain text, so remove any **bold** markers.
    return reply.translate(PLAIN_CHARACTERS).replace("**", "").strip()
