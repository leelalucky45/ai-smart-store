"""Return policy rules and eligibility checks.

Plain, deterministic Python: no LLM ever decides whether a return is allowed. The
chatbot (Phase 17) and the return form (Phase 16) both ask these functions, and
submitting a return checks everything again here.

Each order item keeps a copy of its product's return policy from the moment the
order was placed, so a later policy change never affects an existing order.
Return windows are counted from orders.delivered_at, never from the order date.
"""

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

# Policy settings ----------------------------------------------------------------

REASONS = {
    "damaged": "Damaged product",
    "defective": "Defective product",
    "wrong_item": "Wrong product received",
    "missing_parts": "Missing parts or accessories",
    "size_fit": "Incorrect size or fit",
    "not_as_described": "Product not as described",
    "quality_issue": "Quality issue",
    "changed_mind": "Changed my mind",
    "other": "Other",
}

# Problems the seller is responsible for. A "defects only" product (such as opened
# personal care) can still be returned for these, but for nothing else.
DEFECT_REASONS = ("damaged", "defective", "wrong_item", "missing_parts")

# These claims need at least one photo, so an admin can review them.
EVIDENCE_REQUIRED = frozenset(DEFECT_REASONS)
# "Other" needs a few words, or nobody can tell what is wrong.
COMMENTS_REQUIRED = frozenset({"other"})
MIN_COMMENT_LENGTH = 10

MAX_EVIDENCE_IMAGES = 3
MAX_IMAGE_BYTES = 5 * 1024 * 1024
IMAGE_TYPES = ("image/jpeg", "image/png", "image/webp")

RESOLUTIONS = {"refund": "Refund", "replacement": "Replacement"}

# Return statuses, grouped by what they mean for the items in them.
ACTIVE_RETURN_STATUSES = (
    "pending_review", "additional_info_required", "approved", "pickup_scheduled",
    "item_received", "refund_processing", "replacement_processing",
)
# Done: these items have gone back and can't be returned again.
FINISHED_RETURN_STATUSES = ("refunded", "replacement_shipped", "completed")
# A rejected return gives the items back to the customer, who may ask again
# while the window is still open.

ELIGIBILITY_NAMES = {
    "returnable": "Returnable",
    "defects_only": "Returnable only if damaged, defective, wrong or incomplete",
    "non_returnable": "Not returnable",
}


# Follow-up questions ------------------------------------------------------------------

@dataclass(frozen=True)
class Question:
    id: str
    text: str
    kind: str  # "yes_no", "choice" or "text"
    options: tuple[str, ...] = ()


YES_NO = ("yes", "no")
MAX_ANSWER_LENGTH = 500

QUESTIONS = {q.id: q for q in (
    Question("damaged_on_delivery", "Was the product already damaged when it was delivered?", "yes_no"),
    Question("problem_details", "What damage or defect did you notice?", "text"),
    Question("still_usable", "Can the product still be used?", "yes_no"),
    Question("original_packaging", "Do you still have the original packaging?", "yes_no"),
    Question("accessories_complete", "Are all accessories still with it?", "yes_no"),
    Question("missing_items", "Which parts or accessories are missing?", "text"),
    Question("received_instead", "What product did you receive instead?", "text"),
    Question("size_ordered", "What size did you order?", "text"),
    Question("fit_issue", "What is the problem with the fit?", "choice",
             ("Too small", "Too large", "Too tight", "Too loose", "Other")),
    Question("used", "Has the product been used or worn?", "yes_no"),
    Question("tags_attached", "Are the original tags still attached?", "yes_no"),
    Question("quality_details", "What quality issue did you notice?", "text"),
    Question("differs_from_description", "Does the product differ from its description?", "yes_no"),
    Question("how_different", "How is it different from the description?", "text"),
    Question("unused", "Is the product unused?", "yes_no"),
    Question("accessories_and_tags", "Are all accessories and tags still with it?", "yes_no"),
)}

# The questions for each reason, in the order they are asked. "Other" relies on
# the customer's own comments instead.
REASON_QUESTIONS = {
    "damaged": ("damaged_on_delivery", "problem_details", "still_usable",
                "original_packaging", "accessories_complete"),
    "defective": ("problem_details", "still_usable", "original_packaging", "accessories_complete"),
    "wrong_item": ("received_instead", "original_packaging"),
    "missing_parts": ("missing_items", "original_packaging"),
    "size_fit": ("size_ordered", "fit_issue", "used", "tags_attached"),
    "not_as_described": ("how_different", "original_packaging"),
    "quality_issue": ("quality_details", "differs_from_description"),
    "changed_mind": ("unused", "original_packaging", "accessories_and_tags"),
    "other": (),
}


def get_return_questions(reason: str) -> list[Question]:
    return [QUESTIONS[q] for q in REASON_QUESTIONS.get(reason, ())]


def clean_answers(reason: str, answers: dict[str, str]) -> tuple[dict[str, str], list[Problem]]:
    """Keep only this reason's questions, tidy the answers and report what's wrong.

    Every question for the reason must be answered. Answers to other questions
    (from a reason the customer chose earlier) are dropped, not refused.
    """
    cleaned, problems = {}, []
    for question in get_return_questions(reason):
        value = " ".join(str(answers.get(question.id) or "").split())
        if question.kind == "yes_no":
            value = value.lower()
        if not value:
            problems.append(Problem("answer_required", f"Please answer: {question.text}"))
        elif question.kind == "yes_no" and value not in YES_NO:
            problems.append(Problem("invalid_answer", f"Please answer yes or no: {question.text}"))
        elif question.kind == "choice" and value not in question.options:
            problems.append(Problem("invalid_answer", f"Please choose an option: {question.text}"))
        elif len(value) > MAX_ANSWER_LENGTH:
            problems.append(Problem(
                "invalid_answer", f"Please keep each answer under {MAX_ANSWER_LENGTH} characters.",
            ))
        else:
            cleaned[question.id] = value
    return cleaned, problems


def next_question(reason: str, answers: dict[str, str]) -> Question | None:
    """The first question still unanswered, so nothing is asked twice."""
    for question in get_return_questions(reason):
        if not str(answers.get(question.id) or "").strip():
            return question
    return None


def allowed_reasons(return_eligibility: str) -> list[str]:
    if return_eligibility == "returnable":
        return list(REASONS)
    if return_eligibility == "defects_only":
        return list(DEFECT_REASONS)
    return []


def evidence_needed(reason: str) -> int:
    """How many photos a reason needs at minimum."""
    return 1 if reason in EVIDENCE_REQUIRED else 0


def day_word(n: int) -> str:
    return f"{n} day" if n == 1 else f"{n} days"


# Indian Standard Time, for the dates customers read. Deadlines themselves are exact.
IST = timezone(timedelta(hours=5, minutes=30))


def ist_date(moment: datetime) -> str:
    """"24 Dec 2026", as the customer's calendar shows it."""
    local = moment.astimezone(IST)
    return f"{local.day} {local:%b %Y}"


# The facts an eligibility check needs ---------------------------------------------

@dataclass
class ItemFacts:
    """Everything about one order item that its return rules depend on."""

    order_id: UUID
    order_ref: str
    order_status: str
    delivered_at: datetime | None
    order_item_id: UUID
    product_id: UUID | None
    product_name: str
    unit_price: Decimal
    quantity: int
    # The policy copied into the order when it was placed.
    return_eligibility: str
    return_window_days: int
    return_policy: str
    allowed_resolutions: list[str]
    # Items already sent back (finished returns) or in an open return request.
    returned_quantity: int = 0
    active_quantity: int = 0
    active_return_ref: str | None = None
    # Current stock of the product, for replacements. None if it was deleted.
    stock: int | None = None


@dataclass
class Problem:
    code: str
    message: str


@dataclass
class Eligibility:
    """The answer to "can this item be returned?", with the reasons why."""

    eligible: bool
    order_id: UUID
    order_ref: str
    order_item_id: UUID
    product_id: UUID | None
    product_name: str
    unit_price: Decimal
    ordered_quantity: int
    returnable_quantity: int
    return_eligibility: str
    return_window_days: int
    return_policy: str
    delivered_at: datetime | None
    return_deadline: datetime | None
    days_left: int | None
    allowed_reasons: list[str]
    allowed_resolutions: list[str]
    summary: str
    problems: list[Problem] = field(default_factory=list)
    # Filled in only when a specific request (quantity, reason...) was checked.
    quantity: int | None = None
    reason: str | None = None
    evidence_required: int | None = None
    resolution: str | None = None
    refund_amount: Decimal | None = None


@dataclass
class ReturnChoice:
    """What the customer wants. Any part can be left out while they are still choosing."""

    quantity: int | None = None
    reason: str | None = None
    comments: str = ""
    evidence_count: int | None = None
    resolution: str | None = None
    # Answers to the reason's follow-up questions. None = not checked yet.
    answers: dict[str, str] | None = None


def calculate_refund_amount(unit_price: Decimal, quantity: int) -> Decimal:
    """The price paid for the items being returned. Delivery charges aren't refunded."""
    return (Decimal(unit_price) * quantity).quantize(Decimal("0.01"))


def check_item(facts: ItemFacts, now: datetime, choice: ReturnChoice | None = None) -> Eligibility:
    """Decide whether an item can be returned, and if a choice is given, whether
    that exact request is allowed. Pure: same facts and time, same answer."""
    problems: list[Problem] = []
    deadline = days_left = None
    open_quantity = max(facts.quantity - facts.returned_quantity - facts.active_quantity, 0)
    reasons = allowed_reasons(facts.return_eligibility)

    # 1. The order must have arrived. The window starts on delivery.
    if facts.order_status == "cancelled":
        problems.append(Problem("order_cancelled", "This order was cancelled, so there is nothing to return."))
    elif facts.order_status != "delivered" or facts.delivered_at is None:
        problems.append(Problem(
            "not_delivered",
            "This order hasn't been delivered yet. Returns open once it is delivered.",
        ))

    # 2. The product's policy (as it was when the order was placed).
    if facts.return_eligibility == "non_returnable" or facts.return_window_days == 0:
        problems.append(Problem("non_returnable", f"{facts.product_name} is not returnable under its policy."))
    elif facts.delivered_at is not None and facts.order_status == "delivered":
        # 3. The window, counted from the delivery time.
        deadline = facts.delivered_at + timedelta(days=facts.return_window_days)
        remaining = deadline - now
        if remaining <= timedelta(0):
            problems.append(Problem(
                "window_closed",
                f"The {facts.return_window_days}-day return window for this item closed on "
                f"{ist_date(deadline)} (it was delivered on {ist_date(facts.delivered_at)}).",
            ))
        else:
            days_left = math.ceil(remaining / timedelta(days=1))

    # 4. Items already returned, or already in an open return request.
    if open_quantity == 0 and not any(p.code in {"order_cancelled", "not_delivered"} for p in problems):
        if facts.active_quantity:
            problems.append(Problem(
                "return_in_progress",
                f"There is already an open return request ({facts.active_return_ref}) for this item.",
            ))
        elif facts.returned_quantity:
            problems.append(Problem("already_returned", "This item has already been returned."))

    # Replacements need the product to still exist and have stock.
    resolutions = list(facts.allowed_resolutions)
    if "replacement" in resolutions:
        needed = choice.quantity if choice and choice.quantity else 1
        if facts.product_id is None or facts.stock is None or facts.stock < needed:
            resolutions.remove("replacement")

    result = Eligibility(
        eligible=False,
        order_id=facts.order_id,
        order_ref=facts.order_ref,
        order_item_id=facts.order_item_id,
        product_id=facts.product_id,
        product_name=facts.product_name,
        unit_price=facts.unit_price,
        ordered_quantity=facts.quantity,
        returnable_quantity=open_quantity if not problems else 0,
        return_eligibility=facts.return_eligibility,
        return_window_days=facts.return_window_days,
        return_policy=facts.return_policy,
        delivered_at=facts.delivered_at,
        return_deadline=deadline,
        days_left=days_left,
        allowed_reasons=reasons,
        allowed_resolutions=resolutions,
        summary="",
        problems=problems,
    )

    if choice is not None and not problems:
        check_choice(result, facts, choice)

    result.eligible = not result.problems
    result.summary = summarise(result)
    return result


def check_choice(result: Eligibility, facts: ItemFacts, choice: ReturnChoice) -> None:
    """Check a specific request against an item that can be returned."""
    problems = result.problems

    if choice.quantity is not None:
        result.quantity = choice.quantity
        if choice.quantity < 1 or choice.quantity > result.returnable_quantity:
            problems.append(Problem(
                "invalid_quantity",
                f"You can return between 1 and {result.returnable_quantity} of this item.",
            ))
        else:
            result.refund_amount = calculate_refund_amount(facts.unit_price, choice.quantity)

    if choice.reason is not None:
        result.reason = choice.reason
        if choice.reason not in REASONS:
            problems.append(Problem("invalid_reason", "Please choose one of the listed reasons."))
        elif choice.reason not in result.allowed_reasons:
            problems.append(Problem(
                "reason_not_allowed",
                f"{facts.product_name} can only be returned if it is damaged, defective, the wrong "
                f"item or missing parts. \"{REASONS[choice.reason]}\" isn't covered by its policy.",
            ))
        else:
            result.evidence_required = evidence_needed(choice.reason)
            if choice.reason in COMMENTS_REQUIRED and len(choice.comments.strip()) < MIN_COMMENT_LENGTH:
                problems.append(Problem(
                    "comments_required", "Please describe the problem in a few words.",
                ))
            if choice.evidence_count is not None:
                if choice.evidence_count < result.evidence_required:
                    problems.append(Problem(
                        "evidence_required",
                        f"Please upload at least one photo showing the problem "
                        f"({REASONS[choice.reason].lower()} claims need one).",
                    ))
                elif choice.evidence_count > MAX_EVIDENCE_IMAGES:
                    problems.append(Problem(
                        "too_many_images", f"You can upload at most {MAX_EVIDENCE_IMAGES} photos.",
                    ))
            if choice.answers is not None:
                problems.extend(clean_answers(choice.reason, choice.answers)[1])

    if choice.resolution is not None:
        result.resolution = choice.resolution
        if choice.resolution not in result.allowed_resolutions:
            offered = " or ".join(RESOLUTIONS[r].lower() for r in result.allowed_resolutions)
            if choice.resolution == "replacement" and "replacement" in facts.allowed_resolutions:
                message = "A replacement isn't possible because the product is out of stock."
            else:
                message = f"{RESOLUTIONS.get(choice.resolution, 'That option')} isn't offered for this item."
            problems.append(Problem(
                "resolution_not_allowed", message + (f" You can choose a {offered}." if offered else ""),
            ))
        elif choice.resolution == "replacement":
            result.refund_amount = Decimal("0.00")


def summarise(result: Eligibility) -> str:
    """One sentence for the customer, built from the data, never by an LLM."""
    if result.problems:
        return result.problems[0].message
    deadline = ist_date(result.return_deadline)
    return (
        f"You can return this item until {deadline} "
        f"({day_word(result.days_left)} left of its {result.return_window_days}-day window)."
    )


# Loading facts from the database ---------------------------------------------------

ITEM_FACTS_SELECT = f"""
    select o.id as order_id, o.order_ref, o.status as order_status, o.delivered_at,
           i.id as order_item_id, i.product_id, i.product_name, i.unit_price, i.quantity,
           i.return_eligibility, i.return_window_days, i.return_policy,
           i.allowed_resolutions, p.stock,
           coalesce(r.returned, 0) as returned_quantity,
           coalesce(r.active, 0) as active_quantity, r.active_ref as active_return_ref
    from order_items i
    join orders o on o.id = i.order_id
    left join products p on p.id = i.product_id
    left join lateral (
        select sum(ri.quantity) filter (where rr.status in {FINISHED_RETURN_STATUSES}) as returned,
               sum(ri.quantity) filter (where rr.status in {ACTIVE_RETURN_STATUSES}) as active,
               min(rr.return_ref) filter (where rr.status in {ACTIVE_RETURN_STATUSES}) as active_ref
        from return_items ri join return_requests rr on rr.id = ri.return_request_id
        where ri.order_item_id = i.id
    ) r on true
"""


def load_item_facts(db, user_id: UUID, order_item_id: UUID, lock: bool = False) -> ItemFacts | None:
    """One of this customer's order items. Someone else's item looks exactly like a
    missing one. lock=True holds the item until the transaction ends (for submitting)."""
    if lock:
        # Lock first, then read in a separate statement. A statement that waited for
        # the lock would still see return requests as they were before it waited,
        # so two submissions at once could both pass.
        locked = db.execute(
            "select 1 from order_items i join orders o on o.id = i.order_id"
            " where i.id = %s and o.user_id = %s for update of i",
            [order_item_id, user_id],
        ).fetchone()
        if locked is None:
            return None
    row = db.execute(
        ITEM_FACTS_SELECT + " where i.id = %s and o.user_id = %s", [order_item_id, user_id]
    ).fetchone()
    return ItemFacts(**row) if row else None


def load_order_facts(db, user_id: UUID, order_id: UUID) -> list[ItemFacts] | None:
    """Every item of one of this customer's orders, or None if it isn't theirs."""
    owned = db.execute(
        "select 1 from orders where id = %s and user_id = %s", [order_id, user_id]
    ).fetchone()
    if owned is None:
        return None
    rows = db.execute(
        ITEM_FACTS_SELECT + " where i.order_id = %s order by i.created_at, i.product_name", [order_id]
    ).fetchall()
    return [ItemFacts(**row) for row in rows]


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def check_return_eligibility(
    db, user_id: UUID, order_item_id: UUID, choice: ReturnChoice | None = None
) -> Eligibility | None:
    """The eligibility of one of this customer's order items, or None if not theirs."""
    facts = load_item_facts(db, user_id, order_item_id)
    return check_item(facts, now_utc(), choice) if facts else None


def order_eligibility(db, user_id: UUID, order_id: UUID) -> list[Eligibility] | None:
    facts = load_order_facts(db, user_id, order_id)
    if facts is None:
        return None
    now = now_utc()
    return [check_item(item, now) for item in facts]


def policy_overview(db) -> dict:
    """The return rules as the policy page shows them, from the live catalogue."""
    categories = db.execute(
        """
        select c.name as category, p.return_eligibility, p.return_window_days,
               count(*) as products
        from products p join categories c on c.id = p.category_id
        group by c.name, p.return_eligibility, p.return_window_days
        order by c.name, count(*) desc
        """
    ).fetchall()
    return {
        "reasons": [
            {
                "code": code,
                "label": label,
                "evidence_required": code in EVIDENCE_REQUIRED,
                "comments_required": code in COMMENTS_REQUIRED,
                "defects_only_allowed": code in DEFECT_REASONS,
            }
            for code, label in REASONS.items()
        ],
        "eligibility_types": [{"code": c, "label": n} for c, n in ELIGIBILITY_NAMES.items()],
        "categories": categories,
        "questions": {
            reason: [
                {"id": q.id, "text": q.text, "kind": q.kind, "options": list(q.options)}
                for q in get_return_questions(reason)
            ]
            for reason in REASONS
        },
        "max_images": MAX_EVIDENCE_IMAGES,
        "max_image_mb": MAX_IMAGE_BYTES // (1024 * 1024),
        "image_types": list(IMAGE_TYPES),
    }
