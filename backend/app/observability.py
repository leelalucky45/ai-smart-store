"""Tracing of the AI features with Langfuse (Phase 21).

The rest of the app uses two context managers and never touches the SDK:

    with observability.trace("chat", user=user, session_id=..., input=question) as trace:
        with observability.observe("vector-search", "retriever", input=text) as step:
            step.update(output=names)

`trace` opens the parent of one interaction. `observe` adds a step to the trace that
is running, and does nothing outside one (start-up, scripts, tests).

Langfuse is optional: without keys, or with LANGFUSE_ENABLED=false, everything here
is a no-op. When it fails, the problem is logged and the customer's request goes on.
Traces are sent by a background thread, so they don't slow requests down.

Everything is sanitized (app/sanitize.py) before it leaves the app.
"""

import hashlib
import hmac
import logging
import os
import threading
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any
from uuid import UUID

from fastapi import HTTPException

from app.config import settings
from app.rate_limit import RateLimiter
from app.sanitize import private_words, sanitize, words_of
from app.schemas import CurrentUser

logger = logging.getLogger("uvicorn.error")

# The free plan holds 50,000 units a month, and a chat uses about 10 (the trace and each
# of its steps count). These caps stop a flood of requests using it all up;
# past them the app works as usual, just untraced.
DAILY_TRACES = {
    "chat": RateLimiter(300, 86_400, ""),
    "return-step": RateLimiter(300, 86_400, ""),
    "product-search": RateLimiter(100, 86_400, ""),
}
SHUTDOWN_SECONDS = 5

_client: Any = None  # The Langfuse client while tracing is on.


class Observation:
    """One step of a trace. Its methods never raise, and do nothing when not tracing."""

    def __init__(self, span: Any = None):
        self._span = span
        self.failed = False

    def update(self, **fields) -> None:
        if self._span is None:
            return
        try:
            # The SDK's mask covers input, output and metadata, but not this field.
            if "status_message" in fields:
                fields["status_message"] = sanitize(fields["status_message"])
            self._span.update(**fields)
        except Exception as error:
            report(error)

    def fail(self, message: str, level: str = "ERROR") -> None:
        """Mark the step as failed. The first message wins: it is the most specific."""
        if not self.failed:
            self.failed = True
            self.update(level=level, status_message=message)


NOT_TRACED = Observation()
_trace: ContextVar[Observation | None] = ContextVar("trace", default=None)


def report(error: Exception) -> None:
    logger.warning("Langfuse tracing problem (the request is not affected): %r", error)


# Starting and stopping -------------------------------------------------------------

def start() -> None:
    """Turn tracing on if it is configured. Called once when the app starts."""
    if not settings.langfuse_enabled:
        logger.info("Langfuse tracing is off (LANGFUSE_ENABLED=false)")
        return
    if not (settings.langfuse_public_key and settings.langfuse_secret_key):
        logger.info("Langfuse tracing is off (no keys are set)")
        return
    try:
        connect()
        logger.info("Langfuse tracing is on: %s", settings.langfuse_host)
    except Exception as error:
        report(error)


def connect(**options) -> Any:
    """Create the client. Options are for tests (e.g. an in-memory exporter)."""
    global _client
    # Files in text (data: URLs) would be uploaded before the mask runs: never do that.
    os.environ["LANGFUSE_MEDIA_UPLOAD_ENABLED"] = "false"
    # Imported here because it is slow and large: skipped when tracing is off.
    from langfuse import Langfuse
    from opentelemetry.sdk.trace import TracerProvider

    _client = Langfuse(
        public_key=settings.langfuse_public_key,
        secret_key=settings.langfuse_secret_key,
        base_url=settings.langfuse_host,
        environment=settings.trace_environment,
        mask=mask,
        # A private provider. Otherwise the SDK registers one for the whole process,
        # and other libraries (FastAPI) would start recording requests into it.
        tracer_provider=TracerProvider(shutdown_on_exit=False),
        **options,
    )
    return _client


def stop() -> None:
    """Send what is left, but don't hold up the app's shutdown if Langfuse is down."""
    global _client
    client, _client = _client, None
    if client is None:
        return
    sender = threading.Thread(target=client.shutdown, daemon=True)
    sender.start()
    sender.join(SHUTDOWN_SECONDS)


def client() -> Any:
    return _client


def mask(*, data: Any, **_: Any) -> Any:
    return sanitize(data)


# Recording -------------------------------------------------------------------------

@contextmanager
def safely(open_manager: Callable[[], Any]) -> Iterator[Any]:
    """Use one of the SDK's context managers so that only our own errors get out.

    The SDK is never told about an exception: it would record the stack trace and full
    message, which can contain customer data.
    """
    manager = value = None
    try:
        manager = open_manager()
        value = manager.__enter__()
    except Exception as error:
        manager = None
        report(error)
    try:
        yield value
    finally:
        if manager is not None:
            try:
                manager.__exit__(None, None, None)
            except Exception as error:
                report(error)


@contextmanager
def step(name: str, kind: str, fields: dict) -> Iterator[Observation]:
    with safely(
        lambda: _client.start_as_current_observation(name=name, as_type=kind, **fields)
    ) as span:
        observation = Observation(span)
        try:
            yield observation
        except HTTPException as error:
            # Our own message, written for the customer. 4xx is an expected refusal.
            detail = f": {error.detail}" if isinstance(error.detail, str) else ""
            observation.fail(
                f"HTTP {error.status_code}{detail}", "ERROR" if error.status_code >= 500 else "WARNING"
            )
            raise
        except Exception as error:
            # Only the type: database errors, for example, quote the values involved.
            observation.fail(type(error).__name__)
            raise


@contextmanager
def trace(
    name: str, *, user: CurrentUser | None = None, session_id: UUID | None = None, **fields
) -> Iterator[Observation]:
    """The parent of everything one request does. Traces with the same session id are
    shown together as one conversation."""
    if _client is None or DAILY_TRACES[name].full():
        yield NOT_TRACED
        return
    DAILY_TRACES[name].hit()

    from langfuse import propagate_attributes

    words = private_words.set(words_of(user))
    try:
        with safely(
            lambda: propagate_attributes(
                trace_name=name,
                user_id=anonymous_id(user),
                session_id=str(session_id) if session_id else None,
                tags=["signed-in" if user else "visitor"],
            )
        ), step(name, "chain", fields) as root:
            running = _trace.set(root)
            try:
                yield root
            finally:
                _trace.reset(running)
    finally:
        private_words.reset(words)


@contextmanager
def observe(name: str, kind: str = "span", **fields) -> Iterator[Observation]:
    """One step of the running trace. `kind` is a Langfuse observation type: span,
    generation, embedding, retriever, tool or agent."""
    if _client is None or _trace.get() is None:
        yield NOT_TRACED
        return
    with step(name, kind, fields) as observation:
        yield observation


def annotate(**metadata) -> None:
    """Add facts to the running trace itself, to filter by in the dashboard."""
    (_trace.get() or NOT_TRACED).update(metadata=metadata)


def anonymous_id(user: CurrentUser | None) -> str | None:
    """The same customer always gets the same id, but it can't be turned back into an
    account without the secret key."""
    if user is None:
        return None
    digest = hmac.new(settings.langfuse_secret_key.encode(), user.id.bytes, hashlib.sha256)
    return f"user-{digest.hexdigest()[:16]}"
