"""System prompts, versioned in Langfuse, with the copy in the code as the fallback.

Langfuse is never waited for. A request uses the version fetched last, or the local
text if there is none (Langfuse is off, unreachable, or the prompt isn't uploaded),
and a background thread looks for a newer version every few minutes.

LANGFUSE_PROMPT_LABEL chooses the version: "production" by default, or for example
"candidate" to try a new one. Each LLM call is linked to its version in Langfuse, which
compares their latency, tokens, cost and scores. Manage versions with
scripts/langfuse_admin.py or in the Langfuse dashboard.
"""

import hashlib
import logging
import threading
import time
from dataclasses import dataclass
from typing import Any

from app import observability
from app.config import settings

logger = logging.getLogger("uvicorn.error")

REFRESH_SECONDS = 300


@dataclass(frozen=True)
class Prompt:
    text: str
    version: str  # "v3" from Langfuse, or "local-1a2b3c4d" (changes with the text).
    remote: Any = None  # Links an LLM call to this version in Langfuse.


_fetched: dict[str, Prompt] = {}
_next_check: dict[str, float] = {}
_lock = threading.Lock()


def get_prompt(name: str, local_text: str) -> Prompt:
    """The version to use right now. Never waits and never fails."""
    if observability.client() is None:
        return local_prompt(local_text)
    with _lock:
        due = time.monotonic() >= _next_check.get(name, 0)
        if due:
            _next_check[name] = time.monotonic() + REFRESH_SECONDS
    if due:
        threading.Thread(target=refresh, args=[name], daemon=True).start()
    return _fetched.get(name) or local_prompt(local_text)


def local_prompt(text: str) -> Prompt:
    return Prompt(text, f"local-{hashlib.sha256(text.encode()).hexdigest()[:8]}")


def refresh(name: str) -> None:
    client = observability.client()
    if client is None:
        return
    from langfuse.api import NotFoundError

    try:
        remote = client.get_prompt(
            name, label=settings.langfuse_prompt_label, cache_ttl_seconds=0, max_retries=1
        )
    except NotFoundError:
        _fetched.pop(name, None)  # Not uploaded, or its label was removed.
        return
    except Exception as error:  # Keep using the version we have.
        logger.warning("Could not check Langfuse for a new '%s' prompt: %r", name, error)
        return
    text = remote.prompt
    if isinstance(text, str) and text.strip():
        _fetched[name] = Prompt(text, f"v{remote.version}", remote)
    else:
        logger.warning("The '%s' prompt in Langfuse is empty or not text: ignored", name)
