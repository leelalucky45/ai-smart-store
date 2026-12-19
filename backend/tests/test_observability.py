"""Langfuse tracing, checked on the exact data that would be sent.

Uses the real SDK with an exporter that keeps the spans in memory: nothing is sent.
"""

import json
import logging
import threading
import time
import uuid

import httpx
import pytest
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from app import assistant, groq, observability, prompts
from app.config import Settings, settings
from tests.helpers import login
from tests.test_orders import order_body, shopper  # noqa: F401 (fixture)
from tests.test_return_assistant import calls, item, llm, say, step  # noqa: F401 (fixtures)
from tests.test_return_eligibility import delivered  # noqa: F401 (fixture)
from tests.test_return_requests import fake_storage  # noqa: F401 (fixture)

USAGE = {"prompt_tokens": 1000, "completion_tokens": 100, "total_tokens": 1100,
         "prompt_tokens_details": {"cached_tokens": 400}}


class Traces:
    def __init__(self, client, exporter):
        self.client = client
        self.exporter = exporter

    def spans(self) -> dict:
        """The finished steps by name (the last one, if a name repeats)."""
        self.client.flush()
        return {span.name: span for span in self.exporter.get_finished_spans()}

    def everything(self) -> str:
        self.client.flush()
        return "\n".join(span.to_json() for span in self.exporter.get_finished_spans())


def field(span, name):
    value = span.attributes.get(f"langfuse.observation.{name}")
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return value


def parent_names(spans: dict) -> dict:
    ids = {span.context.span_id: name for name, span in spans.items()}
    return {name: span.parent and ids.get(span.parent.span_id) for name, span in spans.items()}


@pytest.fixture
def traces(monkeypatch):
    # The SDK keeps one client per public key, so each test uses its own.
    monkeypatch.setattr(settings, "langfuse_public_key", f"pk-lf-{uuid.uuid4()}")
    monkeypatch.setattr(settings, "langfuse_secret_key", "sk-lf-test")
    monkeypatch.setattr(settings, "langfuse_host", "http://127.0.0.1:9")  # Nothing listens here.
    monkeypatch.setattr(prompts, "refresh", lambda name: None)
    for limiter in observability.DAILY_TRACES.values():
        limiter.reset()
    exporter = InMemorySpanExporter()
    yield Traces(observability.connect(span_exporter=exporter), exporter)
    observability.stop()


def chat_body(text, **extra):
    return {"messages": [{"role": "user", "content": text}], **extra}


def test_one_chat_is_one_tree(client, product, llm, traces, monkeypatch):  # noqa: F811
    def post(url, *, json, **kwargs):
        message = {"content": "Try the Zyxtest Kettle."}
        return httpx.Response(200, json={"choices": [{"message": message}], "usage": USAGE},
                              request=httpx.Request("POST", url))

    monkeypatch.setattr("app.groq.httpx.post", post)
    session = str(uuid.uuid4())
    response = client.post("/api/chat", json=chat_body("A kettle for tea?", session_id=session))
    assert response.status_code == 200

    spans = traces.spans()
    assert parent_names(spans) == {
        "chat": None,
        "retrieve-products": "chat",
        "embed-query": "retrieve-products",
        "vector-search": "retrieve-products",
        "keyword-search": "retrieve-products",
        "prepare-prompt": "chat",
        "support-agent": "chat",
        "llm-call": "support-agent",
        "recommend-products": "chat",
    }
    assert len({span.context.trace_id for span in spans.values()}) == 1
    assert all(span.attributes["session.id"] == session for span in spans.values())
    assert field(spans["chat"], "input") == "A kettle for tea?"
    assert field(spans["chat"], "output") == "Try the Zyxtest Kettle."
    found = {p["name"]: p for p in field(spans["vector-search"], "output")}
    assert found["Zyxtest Kettle"]["similarity"] > 0.9

    llm_call = spans["llm-call"]
    assert field(llm_call, "type") == "generation"
    assert field(llm_call, "model.name") == groq.GROQ_MODEL
    assert field(llm_call, "usage_details") == {
        "input": 600, "input_cached_tokens": 400, "output": 100, "total": 1100}
    expected = (600 * 0.33 + 400 * 0.17 + 100 * 0.71) / 1_000_000
    assert field(llm_call, "cost_details")["total"] == pytest.approx(expected)


def test_tools_intent_and_private_data(client, connection, delivered, item, llm, traces):  # noqa: F811
    ref = delivered["order_ref"]
    llm.replies(calls("get_order_details", order_ref=ref), {"content": f"Zyx, {ref} was delivered."})
    assert say(client, f"Where is {ref}? I'm at zyx@mail.com, 9876543210").status_code == 200

    spans = traces.spans()
    assert parent_names(spans)["get_order_details"] == "support-agent"
    assert field(spans["get_order_details"], "input") == {"order_ref": ref}
    output = field(spans["get_order_details"], "output")
    assert output["status"] == "Delivered" and output["payment_method"] == "[HIDDEN]"
    assert field(spans["chat"], "metadata.intent") == "order_status"
    assert field(spans["chat"], "metadata.tools_used") == ["get_order_details"]

    user = connection.execute("select user_id from orders where id = %s", [delivered["id"]]).fetchone()
    address = connection.execute("select * from orders where id = %s", [delivered["id"]]).fetchone()
    sent = traces.everything()
    assert spans["chat"].attributes["user.id"].startswith("user-")
    private = [str(user["user_id"]), "Zyx Tester", "zyx@mail.com", "9876543210", "Cash on Delivery",
               "test-key", "sk-lf-test"]
    private += [str(v) for k, v in address.items() if k.startswith("shipping") and v and len(str(v)) > 4]
    assert [p for p in private if p in sent] == []
    # The LLM itself still gets the full data: only the trace is sanitized.
    assert "Zyx Tester" in json.dumps(llm.requests[0])


def test_return_steps_are_traced(client, delivered, item, llm, traces):  # noqa: F811
    session = str(uuid.uuid4())
    body = {"action": "start", "session_id": session}
    assert client.post("/api/assistant/return", json=body).status_code == 200
    spans = traces.spans()
    assert parent_names(spans) == {"return-step": None, "return-workflow": "return-step"}
    assert field(spans["return-workflow"], "output") == {"from": "IDLE", "to": "SELECT_ORDER"}
    assert spans["return-step"].attributes["session.id"] == session

    step(client, "confirm")  # Not possible yet: refused, and nothing moves.
    refused = traces.spans()["return-workflow"]
    assert field(refused, "output") == {"from": "SELECT_ORDER", "to": "SELECT_ORDER"}
    assert field(refused, "level") == "WARNING"


def test_llm_errors_are_recorded_without_details(client, llm, traces):  # noqa: F811
    llm.status = 500
    assert say(client, "hello").status_code == 502
    spans = traces.spans()
    assert field(spans["llm-call"], "level") == "ERROR"
    assert field(spans["llm-call"], "status_message") == "Groq returned HTTP 500"
    assert field(spans["chat"], "level") == "ERROR"
    assert all(not span.events for span in spans.values())  # No stack traces.


def test_unexpected_errors_name_only_the_type(traces):
    with pytest.raises(ValueError), observability.trace("chat"):
        with observability.observe("vector-search", "retriever"):
            raise ValueError("secret value 12345")
    assert field(traces.spans()["vector-search"], "status_message") == "ValueError"
    assert "secret value" not in traces.everything()


def test_search_bar_is_traced(client, product, traces):
    assert client.get("/api/products/search", params={"search": "zyxtest"}).status_code == 200
    spans = traces.spans()
    assert parent_names(spans)["vector-search"] == "product-search"
    assert field(spans["product-search"], "output")[0] == "Zyxtest Kettle"


def test_steps_outside_a_trace_and_past_the_daily_cap_are_not_recorded(traces, monkeypatch):
    with observability.observe("vector-search", "retriever") as alone:
        alone.update(output="x")
    monkeypatch.setattr(observability.DAILY_TRACES["chat"], "limit", 1)
    for _ in range(3):
        with observability.trace("chat"), observability.observe("child"):
            pass
    traces.client.flush()
    assert len(traces.exporter.get_finished_spans()) == 2


def test_chat_works_when_the_sdk_breaks(client, llm, traces, monkeypatch, caplog):  # noqa: F811
    def broken(*args, **kwargs):
        raise RuntimeError("Langfuse is broken")

    monkeypatch.setattr(type(traces.client), "start_as_current_observation", broken)
    with caplog.at_level(logging.WARNING, "uvicorn.error"):
        response = say(client, "hello")
    assert response.status_code == 200 and response.json()["reply"] == "Hello!"
    assert "the request is not affected" in caplog.text


def test_tracing_is_optional(monkeypatch):
    started = []
    monkeypatch.setattr(observability, "connect", lambda: started.append(1))
    monkeypatch.setattr(settings, "langfuse_public_key", "")
    monkeypatch.setattr(settings, "langfuse_secret_key", "")
    observability.start()
    monkeypatch.setattr(settings, "langfuse_public_key", "pk")
    monkeypatch.setattr(settings, "langfuse_secret_key", "sk")
    monkeypatch.setattr(settings, "langfuse_enabled", False)
    observability.start()
    assert started == []
    monkeypatch.setattr(settings, "langfuse_enabled", True)
    observability.start()
    assert started == [1]


def test_host_setting_accepts_both_names(monkeypatch):
    monkeypatch.delenv("LANGFUSE_HOST", raising=False)
    monkeypatch.setenv("LANGFUSE_BASE_URL", "https://us.cloud.langfuse.com")
    assert Settings(_env_file=None).langfuse_host == "https://us.cloud.langfuse.com"
    monkeypatch.setenv("LANGFUSE_HOST", "https://jp.cloud.langfuse.com")
    assert Settings(_env_file=None).langfuse_host == "https://jp.cloud.langfuse.com"


# Prompts --------------------------------------------------------------------------------

class FakeLangfuse:
    def __init__(self):
        self.text, self.version, self.error = "You are v7.", 7, None

    def get_prompt(self, name, **options):
        self.options = options
        if self.error:
            raise self.error
        return self


FakeLangfuse.prompt = property(lambda self: self.text)


@pytest.fixture
def remote(monkeypatch):
    fake = FakeLangfuse()
    monkeypatch.setattr(observability, "_client", fake)
    monkeypatch.setattr(prompts, "_fetched", {})
    monkeypatch.setattr(prompts, "_next_check", {})
    return fake


def wait_for(condition):
    for _ in range(100):
        if condition():
            return True
        time.sleep(0.05)
    return False


def test_prompt_comes_from_langfuse_with_a_local_fallback(remote, monkeypatch):
    slow = threading.Event()
    fetch = remote.get_prompt
    monkeypatch.setattr(remote, "get_prompt", lambda *a, **k: slow.wait(5) and fetch(*a, **k))
    first = prompts.get_prompt("p", "local text")
    assert first.text == "local text" and first.version.startswith("local-")  # Didn't wait.
    slow.set()
    assert wait_for(lambda: prompts.get_prompt("p", "local text").version == "v7")
    assert prompts.get_prompt("p", "local text").text == "You are v7."
    assert remote.options["label"] == settings.langfuse_prompt_label

    # Langfuse goes down: the last version stays. An empty prompt is never used.
    remote.error = RuntimeError("down")
    prompts.refresh("p")
    assert prompts.get_prompt("p", "local text").version == "v7"
    remote.error, remote.text = None, "  "
    prompts.refresh("p")
    assert prompts.get_prompt("p", "local text").text == "You are v7."


def test_prompt_is_local_when_missing_or_tracing_is_off(remote, monkeypatch):
    from langfuse.api import NotFoundError

    remote.error = NotFoundError(body={})
    prompts.refresh("p")
    assert prompts.get_prompt("p", "local text").text == "local text"
    monkeypatch.setattr(observability, "_client", None)
    assert prompts.get_prompt("p", assistant.SYSTEM_PROMPT).text == assistant.SYSTEM_PROMPT
