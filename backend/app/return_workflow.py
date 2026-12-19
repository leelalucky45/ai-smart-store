"""The chatbot's return conversation, as a state machine run by the backend.

The customer moves through it by pressing buttons (or typing an answer when a
question asks for text). No LLM is involved in any step: each action is checked
against the current state and the return rules in app/returns.py, and the state is
saved in return_workflow_sessions, so a page refresh continues where it left off.

    IDLE -> SELECT_ORDER -> SELECT_PRODUCT -> CHECK_ELIGIBILITY -> SELECT_REASON
         -> COLLECT_DETAILS -> UPLOAD_EVIDENCE -> SELECT_RESOLUTION
         -> CONFIRM_REQUEST -> SUBMITTED

A request is only created by the "confirm" action, which submits through the same
function as the return form, so every rule is checked again at that moment.
"""

import uuid
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException
from psycopg.types.json import Jsonb

from app import observability, return_requests, returns
from app.schemas import ReturnSubmitRequest

STATES = (
    "IDLE", "SELECT_ORDER", "SELECT_PRODUCT", "CHECK_ELIGIBILITY", "SELECT_REASON",
    "COLLECT_DETAILS", "UPLOAD_EVIDENCE", "SELECT_RESOLUTION", "CONFIRM_REQUEST", "SUBMITTED",
)
ACTIVE_STATES = STATES[1:-1]

# Photos are needed for defect claims and welcome for these; size and
# change-of-mind returns skip the photo step.
OPTIONAL_EVIDENCE = frozenset({"quality_issue", "not_as_described", "other"})
MAX_ORDERS_SHOWN = 8

ORDER_STATUS_NAMES = {
    "placed": "Placed", "confirmed": "Confirmed", "shipped": "Shipped",
    "out_for_delivery": "Out for delivery", "delivered": "Delivered", "cancelled": "Cancelled",
}


class Refused(Exception):
    """The action doesn't fit the current step. The message is shown to the customer."""


def rupees(amount) -> str:
    value = Decimal(amount)
    return f"₹{value:,.0f}" if value == value.to_integral() else f"₹{value:,.2f}"


def photo_step(reason: str | None) -> bool:
    return reason in returns.EVIDENCE_REQUIRED or reason in OPTIONAL_EVIDENCE


# Session storage -------------------------------------------------------------------

def load_session(db, user_id: UUID) -> dict:
    """The customer's workflow session, locked until the request ends, so two clicks
    at once can't both move it on."""
    return_requests.workflow_session_id(db, user_id)
    return db.execute(
        "select id, state, order_id, order_item_id, draft, return_request_id"
        " from return_workflow_sessions where user_id = %s for update",
        [user_id],
    ).fetchone()


def save(db, session: dict, state: str, **changes) -> dict:
    session = session | changes | {"state": state}
    db.execute(
        """
        update return_workflow_sessions
        set state = %s, order_id = %s, order_item_id = %s, draft = %s, return_request_id = %s
        where id = %s
        """,
        [state, session["order_id"], session["order_item_id"], Jsonb(session["draft"]),
         session["return_request_id"], session["id"]],
    )
    return session


def reset(db, session: dict, state: str = "IDLE") -> dict:
    return save(db, session, state, order_id=None, order_item_id=None, draft={}, return_request_id=None)


# What the customer sees ------------------------------------------------------------

def option(action: str, label: str, value: str = "") -> dict:
    return {"action": action, "value": value, "label": label}


CANCEL = option("cancel", "Cancel return")


def customer_orders(db, user_id: UUID) -> list[dict]:
    """The customer's recent orders as cards (cancelled ones have nothing to return)."""
    return db.execute(
        """
        select o.id, o.order_ref, o.status, o.created_at, o.delivered_at, o.total,
               json_agg(json_build_object(
                   'product_name', i.product_name, 'product_image_url', i.product_image_url,
                   'quantity', i.quantity, 'unit_price', i.unit_price
               ) order by i.created_at, i.product_name) as items
        from orders o join order_items i on i.order_id = o.id
        where o.user_id = %s and o.status <> 'cancelled'
        group by o.id
        order by o.created_at desc
        limit %s
        """,
        [user_id, MAX_ORDERS_SHOWN],
    ).fetchall()


def item_cards(db, user_id: UUID, order_id: UUID) -> list[dict]:
    """Each item of an order with whether it can be returned, from the rules."""
    checks = returns.order_eligibility(db, user_id, order_id) or []
    images = {
        row["id"]: row["product_image_url"]
        for row in db.execute(
            "select id, product_image_url from order_items where order_id = %s", [order_id]
        ).fetchall()
    }
    return [
        {
            "order_item_id": c.order_item_id,
            "product_name": c.product_name,
            "product_image_url": images.get(c.order_item_id),
            "quantity": c.ordered_quantity,
            "unit_price": c.unit_price,
            "eligible": c.eligible,
            "summary": c.summary,
        }
        for c in checks
    ]


def current_check(db, user_id: UUID, session: dict, **choice) -> returns.Eligibility | None:
    facts = returns.load_item_facts(db, user_id, session["order_item_id"]) if session["order_item_id"] else None
    if facts is None:
        return None
    return returns.check_item(facts, returns.now_utc(), returns.ReturnChoice(**choice) if choice else None)


def build_view(db, user_id: UUID, session: dict, notice: str | None = None) -> dict:
    """Everything the chat shows for the current step, worked out from saved state."""
    state, draft = session["state"], session["draft"]
    view = {
        "state": state, "message": "", "notice": notice, "options": [], "orders": [],
        "items": [], "question": None, "expects_text": False, "upload": None,
        "summary": None, "submitted": None,
    }

    if state == "IDLE":
        view["message"] = "No return is in progress."
        return view

    if state == "SUBMITTED":
        found = return_requests.get_return(db, session["return_request_id"], user_id) if session["return_request_id"] else None
        if found:
            view["submitted"] = {"id": found["id"], "return_ref": found["return_ref"], "status": found["status"]}
            view["message"] = (
                f"Your return request {found['return_ref']} has been submitted and is pending review. "
                "Our team checks every request; nothing is approved automatically. "
                "You can follow it under Your returns."
            )
        else:
            view["message"] = "Your return request has been submitted."
        view["options"] = [option("restart", "Return something else")]
        return view

    if state == "SELECT_ORDER":
        view["orders"] = customer_orders(db, user_id)
        view["message"] = (
            "Which order is the item from?" if view["orders"]
            else "You don't have any orders to return yet."
        )
        view["options"] = [CANCEL]
        return view

    if state == "SELECT_PRODUCT":
        view["items"] = item_cards(db, user_id, session["order_id"])
        ref = db.execute("select order_ref from orders where id = %s", [session["order_id"]]).fetchone()
        view["message"] = f"Which item from {ref['order_ref'] if ref else 'this order'} would you like to return?"
        view["options"] = [option("back_to_orders", "Choose another order"), CANCEL]
        return view

    check = current_check(db, user_id, session)
    if check is None:  # The item disappeared (e.g. the order was deleted).
        view["state"] = "IDLE"
        view["message"] = "That item is no longer available. Please start again."
        view["options"] = [option("restart", "Start again")]
        return view
    name = check.product_name

    if state == "CHECK_ELIGIBILITY":
        if not check.eligible:
            codes = {p.code for p in check.problems}
            if codes & {"return_in_progress", "already_returned"}:
                follow_up = "You can follow your returns under Your returns."
            else:
                follow_up = (
                    "If you think this is wrong, please contact our support team with your order "
                    f"reference {check.order_ref} and they can review it manually."
                )
            view["message"] = f"Sorry, {name} can't be returned: {check.summary} {follow_up}"
            view["options"] = [
                option("back_to_items", "Choose another item"),
                option("back_to_orders", "Choose another order"),
                CANCEL,
            ]
        else:
            view["message"] = f"{check.summary} How many would you like to return?"
            view["options"] = [
                option("quantity", str(n), str(n)) for n in range(1, check.returnable_quantity + 1)
            ] + [CANCEL]
        return view

    if state == "SELECT_REASON":
        quantity = draft.get("quantity", 1)
        view["message"] = f"{check.summary} Why are you returning {name}" + (
            f" (× {quantity})?" if quantity > 1 else "?"
        )
        view["options"] = [option("reason", returns.REASONS[r], r) for r in check.allowed_reasons] + [CANCEL]
        return view

    reason = draft.get("reason")
    if state == "COLLECT_DETAILS":
        question = returns.next_question(reason, draft.get("answers", {}))
        if question:
            view["question"] = {"id": question.id, "text": question.text, "kind": question.kind}
            view["message"] = question.text
            if question.kind == "yes_no":
                view["options"] = [option("answer", "Yes", "yes"), option("answer", "No", "no")]
            elif question.kind == "choice":
                view["options"] = [option("answer", o, o) for o in question.options]
            else:
                view["expects_text"] = True
        else:
            required = reason in returns.COMMENTS_REQUIRED
            view["message"] = (
                "Please describe the problem in a few words." if required
                else "Anything else we should know? Type it below, or skip."
            )
            view["expects_text"] = True
            if not required:
                view["options"] = [option("skip_comments", "Skip")]
        view["options"].append(CANCEL)
        return view

    if state == "UPLOAD_EVIDENCE":
        needed = returns.evidence_needed(reason)
        photos = return_requests.list_draft_evidence(db, user_id, session["order_item_id"])
        view["upload"] = {
            "order_item_id": session["order_item_id"],
            "photos": photos,
            "required": needed,
            "max_images": returns.MAX_EVIDENCE_IMAGES,
            "max_image_mb": returns.MAX_IMAGE_BYTES // (1024 * 1024),
            "image_types": list(returns.IMAGE_TYPES),
        }
        view["message"] = (
            "Please upload at least one photo that shows the problem (up to 3 JPEG, PNG or WebP "
            "images, 5 MB each). Photos are stored privately for our team to review."
            if needed else
            "You can add up to 3 photos that show the problem, or continue without them."
        )
        view["options"] = [option("evidence_done", "Continue" if photos or needed else "Skip photos"), CANCEL]
        return view

    if state == "SELECT_RESOLUTION":
        quantity = draft.get("quantity", 1)
        view["message"] = "How would you like this resolved?"
        labels = {
            "refund": f"Refund of {rupees(returns.calculate_refund_amount(check.unit_price, quantity))}",
            "replacement": "Replacement",
        }
        view["options"] = [option("resolution", labels[r], r) for r in check.allowed_resolutions]
        if not check.allowed_resolutions:
            view["message"] = "No refund or replacement is available for this item right now."
        view["options"].append(CANCEL)
        return view

    if state == "CONFIRM_REQUEST":
        photos = return_requests.list_draft_evidence(db, user_id, session["order_item_id"])
        quantity = draft.get("quantity", 1)
        answers, _ = returns.clean_answers(reason, draft.get("answers", {}))
        view["summary"] = {
            "order_ref": check.order_ref,
            "product_name": name,
            "quantity": quantity,
            "reason": returns.REASONS.get(reason, reason),
            "answers": [
                {"id": q.id, "question": q.text, "answer": answers[q.id]}
                for q in returns.get_return_questions(reason) if q.id in answers
            ],
            "comments": draft.get("comments", ""),
            "photos": photos,
            "resolution": returns.RESOLUTIONS.get(draft.get("resolution"), ""),
            "refund_amount": (
                returns.calculate_refund_amount(check.unit_price, quantity)
                if draft.get("resolution") == "refund" else None
            ),
        }
        view["message"] = "Please check your return request. Nothing is sent until you confirm."
        view["options"] = [option("confirm", "Confirm and submit"), option("edit", "Change reason", "reason")]
        if photo_step(reason):
            view["options"].append(option("edit", "Change photos", "photos"))
        view["options"].append(option("edit", "Change resolution", "resolution"))
        if check.returnable_quantity > 1:
            view["options"].append(option("edit", "Change quantity", "quantity"))
        view["options"].append(CANCEL)
        return view

    raise ValueError(f"Unknown workflow state {state}")


# Moving between steps --------------------------------------------------------------

def start(db, user_id: UUID, order_ref: str | None = None) -> dict:
    """Begin a new return. With an order reference, jump straight to its items."""
    session = reset(db, load_session(db, user_id), "SELECT_ORDER")
    if order_ref:
        order = db.execute(
            "select id from orders where order_ref = %s and user_id = %s and status <> 'cancelled'",
            [order_ref.strip().upper(), user_id],
        ).fetchone()
        if order:
            session = choose_order(db, user_id, session, order["id"])
    return session


def choose_order(db, user_id: UUID, session: dict, order_id: UUID) -> dict:
    owned = db.execute(
        "select 1 from orders where id = %s and user_id = %s and status <> 'cancelled'", [order_id, user_id]
    ).fetchone()
    if owned is None:
        raise Refused("Please choose one of the orders shown.")
    session = save(db, session, "SELECT_PRODUCT", order_id=order_id, order_item_id=None, draft={})
    items = db.execute("select id from order_items where order_id = %s", [order_id]).fetchall()
    if len(items) == 1:  # Nothing to choose: go straight to the eligibility check.
        session = choose_item(db, user_id, session, items[0]["id"])
    return session


def choose_item(db, user_id: UUID, session: dict, order_item_id: UUID) -> dict:
    belongs = db.execute(
        "select 1 from order_items where id = %s and order_id = %s", [order_item_id, session["order_id"]]
    ).fetchone()
    if belongs is None:
        raise Refused("Please choose one of the items shown.")
    session = save(db, session, "CHECK_ELIGIBILITY", order_item_id=order_item_id, draft={})
    check = current_check(db, user_id, session)
    if check and check.eligible and check.returnable_quantity == 1:
        session = save(db, session, "SELECT_REASON", draft={"quantity": 1})
    return session


def after_details(db, session: dict) -> dict:
    reason = session["draft"].get("reason")
    if photo_step(reason):
        return save(db, session, "UPLOAD_EVIDENCE")
    return save(db, session, "SELECT_RESOLUTION")


def next_after_change(db, session: dict, state: str) -> dict:
    """After editing from the summary, go back to the summary once that step is done."""
    if session["draft"].get("editing"):
        draft = {k: v for k, v in session["draft"].items() if k != "editing"}
        return save(db, session, "CONFIRM_REQUEST", draft=draft)
    return save(db, session, state)


def act(db, user_id: UUID, action: str, value: str = "") -> tuple[dict, str | None]:
    """Run one step. Returns the session and a notice when the action was refused."""
    with observability.observe("return-workflow", input={"action": action, "value": value}) as step:
        session = load_session(db, user_id)
        before, notice = session["state"], None
        try:
            session = run_action(db, user_id, session, action, value.strip())
        except Refused as refusal:
            session, notice = load_session(db, user_id), str(refusal)
            step.fail("Refused: " + notice, "WARNING")
        step.update(output={"from": before, "to": session["state"]})
        return session, notice


def run_action(db, user_id: UUID, session: dict, action: str, value: str) -> dict:
    state, draft = session["state"], dict(session["draft"])

    if action in ("start", "restart"):
        return start(db, user_id, value or None)
    if action == "cancel":
        return reset(db, session)
    if state not in ACTIVE_STATES:
        raise Refused("There is no return in progress. Start a new one.")

    if action == "back_to_orders":
        return save(db, session, "SELECT_ORDER", order_id=None, order_item_id=None, draft={})
    if action == "back_to_items" and session["order_id"]:
        return save(db, session, "SELECT_PRODUCT", order_item_id=None, draft={})
    if action == "select_order" and state == "SELECT_ORDER":
        return choose_order(db, user_id, session, parse_id(value))
    if action == "select_item" and state == "SELECT_PRODUCT":
        return choose_item(db, user_id, session, parse_id(value))

    check = current_check(db, user_id, session)
    if check is None:
        raise Refused("Please choose an item first.")
    if not check.eligible and state != "CHECK_ELIGIBILITY":
        # Something changed while chatting, e.g. the window closed. Show why.
        return save(db, session, "CHECK_ELIGIBILITY", draft={})

    if action == "quantity" and state == "CHECK_ELIGIBILITY" and check.eligible:
        quantity = parse_int(value)
        if not 1 <= quantity <= check.returnable_quantity:
            raise Refused(f"Please choose between 1 and {check.returnable_quantity}.")
        draft["quantity"] = quantity
        return next_after_change(db, session | {"draft": draft}, "SELECT_REASON")

    if action == "reason" and state == "SELECT_REASON":
        if value not in check.allowed_reasons:
            raise Refused("Please choose one of the reasons shown.")
        draft.update(reason=value, answers={}, comments="", comments_done=False)
        draft.pop("resolution", None)
        draft.pop("editing", None)  # A new reason means new questions and photos.
        return save(db, session, "COLLECT_DETAILS", draft=draft)

    if action in ("answer", "skip_comments") and state == "COLLECT_DETAILS":
        return answer(db, session, draft, action, value)

    if action == "evidence_done" and state == "UPLOAD_EVIDENCE":
        count = len(return_requests.list_draft_evidence(db, user_id, session["order_item_id"]))
        if count < returns.evidence_needed(draft.get("reason")):
            raise Refused("Please upload at least one photo that shows the problem.")
        return next_after_change(db, session, "SELECT_RESOLUTION")

    if action == "resolution" and state == "SELECT_RESOLUTION":
        result = current_check(db, user_id, session, quantity=draft.get("quantity", 1), resolution=value)
        if value not in returns.RESOLUTIONS or not result.eligible:
            raise Refused(result.problems[0].message if result.problems else "Please choose an option shown.")
        draft["resolution"] = value
        draft.pop("editing", None)
        draft.setdefault("key", str(uuid.uuid4()))
        return save(db, session, "CONFIRM_REQUEST", draft=draft)

    if action == "edit" and state == "CONFIRM_REQUEST":
        target = {
            "reason": "SELECT_REASON", "photos": "UPLOAD_EVIDENCE",
            "resolution": "SELECT_RESOLUTION", "quantity": "CHECK_ELIGIBILITY",
        }.get(value)
        if target is None or (value == "photos" and not photo_step(draft.get("reason"))):
            raise Refused("Please choose one of the options shown.")
        # Editing gives a fresh key: the request that is finally confirmed is a new one.
        draft.update(editing=value != "reason", key=str(uuid.uuid4()))
        return save(db, session, target, draft=draft)

    if action == "confirm" and state == "CONFIRM_REQUEST":
        return confirm(db, user_id, session, draft)

    raise Refused("That option isn't available at this step. Please use the buttons shown.")


def answer(db, session: dict, draft: dict, action: str, value: str) -> dict:
    reason = draft["reason"]
    question = returns.next_question(reason, draft.get("answers", {}))
    if question:
        if action != "answer":
            raise Refused("Please answer the question first.")
        answers = dict(draft.get("answers", {}), **{question.id: value})
        cleaned, problems = returns.clean_answers(reason, answers)
        if question.id not in cleaned:
            problem = next((p.message for p in problems if question.text in p.message), problems[0].message)
            raise Refused(problem)
        draft["answers"] = answers
        return save(db, session, "COLLECT_DETAILS", draft=draft)

    # All questions answered: this is the comments step.
    comments = "" if action == "skip_comments" else value
    if reason in returns.COMMENTS_REQUIRED and len(comments) < returns.MIN_COMMENT_LENGTH:
        raise Refused("Please describe the problem in a few words.")
    if len(comments) > 2000:
        raise Refused("Please keep your comments under 2000 characters.")
    draft.update(comments=comments, comments_done=True)
    return after_details(db, session | {"draft": draft})


def handle_text(db, user_id: UUID, text: str) -> tuple[dict, str | None] | None:
    """Typed text while the workflow waits for typed text (a text question or
    comments). Returns None when the current step expects a button instead."""
    session = load_session(db, user_id)
    if session["state"] != "COLLECT_DETAILS":
        return None
    question = returns.next_question(session["draft"].get("reason"), session["draft"].get("answers", {}))
    if question and question.kind != "text":
        # Typing one of the button labels ("yes", "too small") works too.
        typed = text.strip().lower()
        choices = returns.YES_NO if question.kind == "yes_no" else question.options
        match = next((c for c in choices if c.lower() == typed), None)
        return act(db, user_id, "answer", match) if match else None
    return act(db, user_id, "answer", text)


def confirm(db, user_id: UUID, session: dict, draft: dict) -> dict:
    photos = return_requests.list_draft_evidence(db, user_id, session["order_item_id"])
    request = ReturnSubmitRequest(
        idempotency_key=draft.get("key") or str(uuid.uuid4()),
        order_item_id=session["order_item_id"],
        quantity=draft.get("quantity", 1),
        reason=draft["reason"],
        comments=draft.get("comments", ""),
        answers=draft.get("answers", {}),
        evidence_ids=[p["id"] for p in photos],
        resolution=draft["resolution"],
    )
    try:
        # A savepoint: if the rules refuse, the session update below still counts.
        with db.transaction():
            return_id, _ = return_requests.submit_return(db, user_id, request, channel="chat")
    except HTTPException as error:
        detail = error.detail
        raise Refused(detail.get("message") if isinstance(detail, dict) else str(detail))
    return save(db, session, "SUBMITTED", return_request_id=return_id, draft={})


def parse_id(value: str) -> UUID:
    try:
        return UUID(value)
    except ValueError:
        raise Refused("Please choose one of the options shown.")


def parse_int(value: str) -> int:
    try:
        return int(value)
    except ValueError:
        raise Refused("Please choose one of the numbers shown.")


def current_view(db, user_id: UUID, notice: str | None = None) -> dict:
    return build_view(db, user_id, load_session(db, user_id), notice)
