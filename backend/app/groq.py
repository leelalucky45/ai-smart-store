import logging
import time
from collections import deque

import httpx
from fastapi import HTTPException

from app import observability
from app.config import settings
from app.prompts import Prompt

logger = logging.getLogger("uvicorn.error")

GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
GROQ_MODEL = "openai/gpt-oss-120b"
MAX_COMPLETION_TOKENS = 1000

# US dollars per million tokens, to estimate what calls would cost on a paid plan (the
# free plan costs nothing). From console.groq.com/docs/model/openai/gpt-oss-120b,
# checked 2026-12-19. Update these together with GROQ_MODEL.
PRICES = {"input": 0.33, "input_cached_tokens": 0.17, "output": 0.71}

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


def complete(
    messages: list[dict],
    tools: list[dict] | None = None,
    tool_choice: str = "auto",
    prompt: Prompt | None = None,
) -> dict:
    """Send a conversation to the LLM and return its message: {"content", "tool_calls"}.

    With tools, the model may ask for tools to be run instead of answering. The
    caller runs them (after checking the arguments) and calls this again. `prompt` is
    the system prompt's version, recorded with the call in Langfuse.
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
    with observability.observe(
        "llm-call", "generation",
        model=GROQ_MODEL,
        input=messages,
        model_parameters={k: body[k] for k in ("temperature", "reasoning_effort", "max_completion_tokens")},
        prompt=prompt.remote if prompt else None,
        metadata={
            "prompt_version": prompt.version if prompt else None,
            "tools_offered": len(tools or []),
            "tool_choice": tool_choice if tools else None,
        },
    ) as generation:
        message = send(body, generation)
        tool_calls = message.get("tool_calls") or []
        content = clean_reply(message.get("content") or "")
        generation.update(output={"role": "assistant", "content": content, "tool_calls": tool_calls})
        if not content and not tool_calls:
            logger.error("Groq returned an empty reply")
            generation.fail("Groq returned an empty reply")
            raise HTTPException(502, "The assistant is unavailable")
    return {"content": content, "tool_calls": tool_calls}


def send(body: dict, generation: observability.Observation) -> dict:
    """Make the request and return the model's message, with errors as HTTP errors."""
    try:
        response = httpx.post(
            GROQ_URL,
            headers={"Authorization": f"Bearer {settings.groq_api_key}"},
            json=body,
            timeout=20,
        )
        response.raise_for_status()
        data = response.json()
        message = data["choices"][0]["message"]
    except httpx.HTTPStatusError as error:
        status = error.response.status_code
        logger.error("Groq returned %s: %s", status, error.response.text[:300])
        generation.fail(f"Groq returned HTTP {status}")
        if status == 429:
            raise HTTPException(429, "The assistant is busy. Try again in a minute.")
        raise HTTPException(502, "The assistant is unavailable")
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError) as error:
        logger.error("Groq request failed: %r", error)
        generation.fail(f"Groq request failed: {type(error).__name__}")
        raise HTTPException(502, "The assistant is unavailable")
    generation.update(**usage_fields(data.get("usage")))
    return message


def usage_fields(usage: dict | None) -> dict:
    """Groq's token counts in Langfuse's format, with the estimated cost in dollars."""
    try:
        cached = (usage.get("prompt_tokens_details") or {}).get("cached_tokens") or 0
        # Each token is counted once, so cached ones are taken out of "input".
        tokens = {
            "input": usage["prompt_tokens"] - cached,
            "input_cached_tokens": cached,
            "output": usage["completion_tokens"],
        }
        cost = {kind: count * PRICES[kind] / 1_000_000 for kind, count in tokens.items()}
    except (AttributeError, KeyError, TypeError):  # No usage in the reply.
        return {}
    return {
        "usage_details": tokens | {"total": sum(tokens.values())},
        "cost_details": cost | {"total": sum(cost.values())},
    }


def clean_reply(text: str) -> str:
    # The chat shows plain text, so remove any **bold** markers.
    return text.translate(PLAIN_CHARACTERS).replace("**", "").strip()


def ask_groq(messages: list[dict]) -> str:
    """Send a conversation to the LLM and return its reply."""
    reply = complete(messages)["content"]
    if not reply:
        raise HTTPException(502, "The assistant is unavailable")
    return reply
