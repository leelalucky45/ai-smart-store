"""The chatbot's return workflow and support tools (spec tests 9-22, through the chat).

The LLM is replaced by a scripted fake, so tests cost no quota and are repeatable.
The workflow itself never calls the LLM: its steps are buttons checked by the backend.
"""

import json
import uuid

import httpx
import pytest

from app import assistant, groq
from app.config import settings
from app.routers import assistant as assistant_routes
from app.routers import chat
from tests.helpers import login
from tests.test_orders import order_body, shopper  # noqa: F401 (fixture)
from tests.test_return_eligibility import delivered  # noqa: F401 (fixture)
from tests.test_return_requests import PNG, fake_storage, upload  # noqa: F401 (fixture)


class ScriptedGroq:
    """Answers each LLM call with the next scripted message."""

    def __init__(self):
        self.script: list[dict] = []
        self.requests: list[dict] = []
        self.status = 200

    def replies(self, *messages):
        self.script.extend(messages)

    def post(self, url, *, json, **kwargs):
        self.requests.append(json)
        if self.status != 200:
            return httpx.Response(self.status, json={"error": "down"}, request=httpx.Request("POST", url))
        message = self.script.pop(0) if self.script else {"content": "Hello!"}
        return httpx.Response(
            200, json={"choices": [{"message": message}]}, request=httpx.Request("POST", url)
        )


def calls(name, **arguments):
    return {"content": None, "tool_calls": [{
        "id": f"call-{name}", "type": "function",
        "function": {"name": name, "arguments": json.dumps(arguments)},
    }]}


@pytest.fixture
def llm(monkeypatch):
    fake = ScriptedGroq()
    monkeypatch.setattr(settings, "groq_api_key", "test-key")
    monkeypatch.setattr("app.groq.httpx.post", fake.post)
    for limiter in chat.CHAT_LIMITERS:
        limiter.reset()
    groq.llm_calls.clear()
    assistant_routes.actions.reset()
    return fake


@pytest.fixture
def item(delivered, fake_storage, llm):  # noqa: F811
    return delivered["items"][0]


def step(client, action, value=""):
    response = client.post("/api/assistant/return", json={"action": action, "value": str(value)})
    assert response.status_code == 200, response.text
    return response.json()


def say(client, text):
    response = client.post("/api/chat", json={"messages": [{"role": "user", "content": text}]})
    return response


def labels(view):
    return [o["label"] for o in view["options"]]


def to_reason_step(client, delivered):  # noqa: F811
    view = step(client, "start")
    assert view["state"] == "SELECT_ORDER" and view["orders"][0]["order_ref"] == delivered["order_ref"]
    view = step(client, "select_order", delivered["id"])
    # The order has one item, so it goes straight to the check; 2 kettles can go back.
    assert view["state"] == "CHECK_ELIGIBILITY" and labels(view)[:2] == ["1", "2"]
    assert "You can return this item until" in view["message"]
    return step(client, "quantity", 1)


def test_damaged_return_through_the_chat_workflow(client, connection, delivered, item, llm):  # noqa: F811
    view = to_reason_step(client, delivered)
    assert view["state"] == "SELECT_REASON" and "Damaged product" in labels(view)

    view = step(client, "reason", "damaged")
    assert view["question"]["id"] == "damaged_on_delivery" and labels(view)[:2] == ["Yes", "No"]
    view = step(client, "answer", "yes")
    assert view["question"]["kind"] == "text" and view["expects_text"]

    # Typed text answers a text question directly, without the LLM.
    response = say(client, "The lid is cracked")
    assert response.status_code == 200 and llm.requests == []
    view = response.json()["workflow"]
    assert view["question"]["id"] == "still_usable"
    assert say(client, "no").json()["workflow"]["question"]["id"] == "original_packaging"
    step(client, "answer", "yes")
    view = step(client, "answer", "yes")
    assert view["question"] is None and labels(view)[0] == "Skip"

    view = step(client, "skip_comments")
    assert view["state"] == "UPLOAD_EVIDENCE" and view["upload"]["required"] == 1
    refused = step(client, "evidence_done")
    assert refused["state"] == "UPLOAD_EVIDENCE"
    assert refused["notice"] == "Please upload at least one photo that shows the problem."

    assert upload(client, item).status_code == 201
    view = step(client, "evidence_done")
    assert view["state"] == "SELECT_RESOLUTION" and labels(view)[:2] == ["Refund of ₹19.99", "Replacement"]
    view = step(client, "resolution", "refund")
    assert view["state"] == "CONFIRM_REQUEST"
    summary = view["summary"]
    assert (summary["quantity"], summary["reason"], summary["refund_amount"]) == (1, "Damaged product", 19.99)
    assert len(summary["photos"]) == 1 and summary["answers"][1]["answer"] == "The lid is cracked"

    # Nothing is saved until the customer confirms.
    assert client.get("/api/returns").json() == []
    view = step(client, "confirm")
    assert view["state"] == "SUBMITTED" and view["submitted"]["status"] == "pending_review"
    ret = client.get(f"/api/returns/{view['submitted']['id']}").json()
    assert ret["return_ref"] == view["submitted"]["return_ref"] and len(ret["evidence"]) == 1
    channel = connection.execute(
        "select channel from return_requests where id = %s", [ret["id"]]
    ).fetchone()["channel"]
    assert channel == "chat"

    # Confirming again does nothing: there is no request in progress.
    assert step(client, "confirm")["notice"] == "There is no return in progress. Start a new one."
    assert len(client.get("/api/returns").json()) == 1


def test_workflow_survives_a_refresh(client, delivered, item):  # noqa: F811
    to_reason_step(client, delivered)
    step(client, "reason", "size_fit")
    step(client, "answer", "UK 9")
    # A page refresh asks where we were.
    view = client.get("/api/assistant/return").json()
    assert view["state"] == "COLLECT_DETAILS" and view["question"]["id"] == "fit_issue"


def test_size_return_skips_photos_and_can_be_edited(client, delivered, item):  # noqa: F811
    to_reason_step(client, delivered)
    step(client, "reason", "size_fit")
    for answer in ("UK 9", "Too small", "no", "yes"):
        view = step(client, "answer", answer)
    view = step(client, "skip_comments")
    assert view["state"] == "SELECT_RESOLUTION"
    view = step(client, "resolution", "refund")
    assert "Change photos" not in labels(view)

    view = step(client, "edit", "resolution")
    assert view["state"] == "SELECT_RESOLUTION"
    view = step(client, "resolution", "replacement")
    assert view["state"] == "CONFIRM_REQUEST" and view["summary"]["refund_amount"] is None

    view = step(client, "edit", "quantity")
    view = step(client, "quantity", 2)
    assert view["state"] == "CONFIRM_REQUEST" and view["summary"]["quantity"] == 2
    assert step(client, "confirm")["state"] == "SUBMITTED"


def test_steps_that_dont_fit_are_refused(client, delivered, item):  # noqa: F811
    to_reason_step(client, delivered)
    for action, value in [("confirm", ""), ("reason", "approve_it"), ("resolution", "refund"),
                          ("select_order", "not-an-id")]:
        view = step(client, action, value)
        assert view["state"] == "SELECT_REASON" and view["notice"], action
    view = step(client, "cancel")
    assert view["state"] == "IDLE"


def test_undelivered_order_explains_why(client, admin, shopper, product, fake_storage, llm):  # noqa: F811
    order = client.post("/api/orders", json=order_body(product)).json()
    step(client, "start")
    view = step(client, "select_order", order["id"])
    assert view["state"] == "CHECK_ELIGIBILITY"
    assert "hasn't been delivered yet" in view["message"]
    assert labels(view) == ["Choose another item", "Choose another order", "Cancel return"]


def test_another_customers_order_cant_be_chosen(client, supabase, delivered, item):  # noqa: F811
    supabase.add("zyx-other@test.invalid")
    login(client, "zyx-other@test.invalid")
    view = step(client, "start")
    assert view["orders"] == []
    view = step(client, "select_order", delivered["id"])
    assert view["state"] == "SELECT_ORDER" and view["notice"] == "Please choose one of the orders shown."
    assert client.get("/api/returns").json() == []


def test_llm_starts_the_workflow_with_a_tool(client, delivered, item, llm):  # noqa: F811
    llm.replies(calls("start_return", order_ref=delivered["order_ref"]))
    body = say(client, "My kettle arrived broken").json()
    # One LLM call: the workflow writes its own message.
    assert len(llm.requests) == 1 and llm.requests[0]["tools"]
    assert body["workflow"]["state"] == "CHECK_ELIGIBILITY"
    assert body["reply"] == body["workflow"]["message"]


def test_status_questions_use_the_customers_own_records(client, delivered, item, llm):  # noqa: F811
    ret = client.post("/api/returns", json={
        "idempotency_key": str(uuid.uuid4()), "order_item_id": item["id"], "quantity": 1,
        "reason": "size_fit", "resolution": "refund",
        "answers": {"size_ordered": "UK 9", "fit_issue": "Too small", "used": "no", "tags_attached": "yes"},
    }).json()
    llm.replies(calls("get_return_status"), {"content": f"Your return {ret['return_ref']} is pending review."})
    body = say(client, "Has my return been approved?").json()

    tool_message = llm.requests[1]["messages"][-1]
    assert tool_message["role"] == "tool"
    data = json.loads(tool_message["content"])
    assert data["returns"][0] | {"status": "Pending review", "refund_amount": "₹19.99"} == data["returns"][0]
    assert data["returns"][0]["return_ref"] == ret["return_ref"]
    # The card comes from the database, not from the LLM's text.
    assert body["returns"] == [{
        "id": ret["id"], "return_ref": ret["return_ref"], "status": "pending_review",
        "product_name": "Zyxtest Kettle",
    }]


def test_tool_arguments_are_checked(client, supabase, delivered, item, llm):  # noqa: F811
    llm.replies(calls("get_order_details", order_ref="1 OR 1=1"), {"content": "Sorry."})
    say(client, "Where is my order?")
    assert "Invalid arguments" in llm.requests[1]["messages"][-1]["content"]

    # Another customer asks about this customer's order by its reference.
    supabase.add("zyx-other@test.invalid")
    login(client, "zyx-other@test.invalid")
    llm.replies(calls("get_order_details", order_ref=delivered["order_ref"]), {"content": "Not found."})
    body = say(client, f"Where is {delivered['order_ref']}?").json()
    assert "No order" in llm.requests[-1]["messages"][-1]["content"]
    assert body["orders"] == []


def test_signed_out_visitors_are_asked_to_sign_in(client, supabase, llm):
    llm.replies(calls("start_return"))
    body = say(client, "I want to return my shoes").json()
    assert body["login_required"] and body["workflow"] is None
    assert "sign in" in body["reply"]

    llm.replies(calls("get_customer_orders"), {"content": "Please sign in first."})
    body = say(client, "Where is my order?").json()
    assert body["login_required"]
    assert "not_signed_in" in llm.requests[-1]["messages"][-1]["content"]


def test_returns_still_start_when_the_llm_is_down(client, delivered, item, llm):  # noqa: F811
    llm.status = 500
    body = say(client, "I received a damaged product").json()
    assert body["workflow"]["state"] == "SELECT_ORDER" and body["workflow"]["orders"]
    # Other questions can't be answered without the LLM.
    assert say(client, "What's the status of my return?").status_code == 502


def test_daily_llm_limit(client, llm, customer, monkeypatch):
    # Signed in: the whole daily allowance is available (visitors who aren't signed
    # in may use only part of it; see test_chat.py).
    login(client, customer)
    monkeypatch.setattr(settings, "llm_daily_limit", 2)
    assert [say(client, "hi").status_code for _ in range(3)] == [200, 200, 429]
    assert "daily limit" in say(client, "hi").json()["detail"]


def test_long_questions_are_refused(client, llm):
    assert say(client, "x" * 1001).status_code == 422
    assert llm.requests == []


def test_the_llm_has_no_tool_that_changes_anything():
    names = {t["function"]["name"] for t in assistant.TOOLS}
    assert names == {
        "get_customer_orders", "get_order_details", "get_return_policy", "check_return_eligibility",
        "get_return_status", "get_refund_status", "start_return",
    }


@pytest.mark.parametrize("text, expected", [
    ("I want to return my product", True),
    ("The shoes do not fit me", True),
    ("I want my money back", True),
    ("What is the status of my return?", False),
    ("Has my replacement been shipped?", False),
    ("Do you sell kettles?", False),
])
def test_return_intent_without_the_llm(text, expected):
    assert assistant.looks_like_new_return(text) is expected


def test_asking_again_keeps_the_return_in_progress(client, delivered, item, llm):  # noqa: F811
    to_reason_step(client, delivered)
    llm.replies(calls("start_return"))
    body = say(client, "Yes please, start the return").json()
    assert body["workflow"]["state"] == "SELECT_REASON"
