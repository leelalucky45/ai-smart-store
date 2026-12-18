"""Admin review of return requests, and simulated refunds and replacements.

Every decision here is made by a person: an admin approves, rejects or asks for
more information. Nothing is approved automatically, by the rules or by the LLM.
Status changes follow NEXT_STATUSES, run with the return request locked, and are
recorded in return_status_history with who made them and when.

Refunds are simulated: no money moves. A refund record is created when processing
starts and completed later, and the order's payment is then marked refunded.
"""

from datetime import date
from uuid import UUID

from fastapi import HTTPException

from app import return_requests, returns
from app.orders import new_ref

STATUS_NAMES = {
    "pending_review": "Pending review",
    "additional_info_required": "Additional information required",
    "approved": "Approved",
    "rejected": "Rejected",
    "pickup_scheduled": "Pickup scheduled",
    "item_received": "Item received",
    "refund_processing": "Refund processing",
    "refunded": "Refunded",
    "replacement_processing": "Replacement processing",
    "replacement_shipped": "Replacement shipped",
    "completed": "Completed",
}

# Where a return can go next. "additional_info_required" goes back to
# "pending_review" only when the customer answers (see customer_respond).
NEXT_STATUSES = {
    "pending_review": ["approved", "additional_info_required", "rejected"],
    "additional_info_required": ["approved", "rejected"],
    "approved": ["pickup_scheduled"],
    # Scheduling again changes the pickup date.
    "pickup_scheduled": ["pickup_scheduled", "item_received"],
    "item_received": ["refund_processing", "replacement_processing"],
    "refund_processing": ["refunded"],
    "replacement_processing": ["replacement_shipped"],
    "refunded": ["completed"],
    "replacement_shipped": ["completed"],
    "rejected": [],
    "completed": [],
}


def next_statuses(status: str, resolution: str) -> list[str]:
    """The allowed next steps. After the item is back, only the requested
    resolution can be carried out."""
    wrong_path = "replacement_processing" if resolution == "refund" else "refund_processing"
    return [s for s in NEXT_STATUSES[status] if s != wrong_path]


def refused(message: str) -> HTTPException:
    return HTTPException(409, {"code": "invalid_transition", "message": message})


def record(db, return_id: UUID, old: str | None, new: str, changed_by: UUID | None, note: str) -> None:
    db.execute(
        """
        insert into return_status_history
            (return_request_id, from_status, to_status, changed_by, note, created_at)
        values (%s, %s, %s, %s, %s, clock_timestamp())
        """,
        # clock_timestamp, not now(): steps taken in one transaction keep their order.
        [return_id, old, new, changed_by, note],
    )


def update_status(
    db,
    return_id: UUID,
    new_status: str,
    note: str,
    changed_by: UUID | None,
    rejection_reason: str | None = None,
    pickup_date: date | None = None,
) -> None:
    """Move a return to its next status, with the side effects that step needs."""
    ret = db.execute(
        "select id, status, resolution, refund_amount, order_id from return_requests"
        " where id = %s for update",
        [return_id],
    ).fetchone()
    if ret is None:
        raise HTTPException(404, "Return request not found")
    current, note = ret["status"], note.strip()

    allowed = next_statuses(current, ret["resolution"])
    if new_status not in allowed:
        options = ", ".join(STATUS_NAMES[s].lower() for s in allowed) or "nothing (it is final)"
        raise refused(
            f"A return that is {STATUS_NAMES[current].lower()} can't become "
            f"{STATUS_NAMES[new_status].lower()}. It can move to: {options}."
        )

    changes: dict = {}
    if new_status == "rejected":
        reason = (rejection_reason or "").strip()
        if not reason:
            raise HTTPException(422, "Please give the customer a reason for the rejection.")
        changes["rejection_reason"] = reason
        note = note or reason
    elif new_status == "additional_info_required" and not note:
        raise HTTPException(422, "Please tell the customer what information you need.")
    elif new_status == "pickup_scheduled":
        if pickup_date is None or pickup_date < returns.now_utc().astimezone(returns.IST).date():
            raise HTTPException(422, "Please choose a pickup date from today onwards.")
        changes["pickup_date"] = pickup_date
        note = note or f"Pickup scheduled for {pickup_date:%d %b %Y}."
    elif new_status == "refund_processing":
        start_refund(db, ret, changed_by)
    elif new_status == "refunded":
        complete_refund(db, ret)
    elif new_status == "replacement_processing":
        reserve_replacement(db, return_id)

    assignments = ", ".join(f"{column} = %({column})s" for column in changes)
    db.execute(
        "update return_requests set status = %(status)s"
        + (", " + assignments if assignments else "")
        + " where id = %(id)s",
        changes | {"status": new_status, "id": return_id},
    )
    record(db, return_id, current, new_status, changed_by, note)


def start_refund(db, ret: dict, changed_by: UUID | None) -> None:
    """Create the (simulated) refund for the amount worked out at submission."""
    if ret["refund_amount"] <= 0:
        raise refused("There is nothing to refund for this return.")
    payment = db.execute(
        "select id from payments where order_id = %s and status in ('succeeded', 'partially_refunded')"
        " order by created_at desc limit 1",
        [ret["order_id"]],
    ).fetchone()
    db.execute(
        """
        insert into refunds (refund_ref, return_request_id, payment_id, amount, status, processed_by)
        values (%s, %s, %s, %s, 'processing', %s)
        """,
        [new_ref("RFD"), ret["id"], payment["id"] if payment else None, ret["refund_amount"], changed_by],
    )


def complete_refund(db, ret: dict) -> None:
    refund = db.execute(
        "update refunds set status = 'completed', completed_at = now()"
        " where return_request_id = %s and status = 'processing' returning payment_id",
        [ret["id"]],
    ).fetchone()
    if refund is None:
        raise refused("This return has no refund in progress.")
    if refund["payment_id"]:
        # The whole payment refunded, or only part of it (some items kept).
        db.execute(
            """
            update payments p set status = case
                when (select coalesce(sum(amount), 0) from refunds
                      where payment_id = p.id and status = 'completed') >= p.amount
                then 'refunded' else 'partially_refunded' end
            where p.id = %s
            """,
            [refund["payment_id"]],
        )


def reserve_replacement(db, return_id: UUID) -> None:
    """Take the replacement out of stock, in one statement so stock can't go below zero."""
    items = db.execute(
        "select i.product_id, i.product_name, ri.quantity from return_items ri"
        " join order_items i on i.id = ri.order_item_id where ri.return_request_id = %s",
        [return_id],
    ).fetchall()
    for item in items:
        taken = db.execute(
            "update products set stock = stock - %s where id = %s and stock >= %s returning id",
            [item["quantity"], item["product_id"], item["quantity"]],
        ).fetchone() if item["product_id"] else None
        if taken is None:
            raise refused(
                f"There isn't enough stock of {item['product_name']} for a replacement. "
                "Restock it first, or contact the customer about a refund."
            )


# The customer's answer to "additional information required" ---------------------------

def customer_respond(db, user_id: UUID, return_id: UUID, comments: str, evidence_ids: list[UUID]) -> None:
    ret = db.execute(
        "select id, status from return_requests where id = %s and user_id = %s for update",
        [return_id, user_id],
    ).fetchone()
    if ret is None:
        raise HTTPException(404, "Return request not found")
    if ret["status"] != "additional_info_required":
        raise refused("This return isn't waiting for more information.")
    comments = comments.strip()
    evidence_ids = list(dict.fromkeys(evidence_ids))
    if not comments and not evidence_ids:
        raise HTTPException(422, "Please add a message or a photo.")

    # New photos are drafts for an item of this same return.
    found = db.execute(
        """
        select e.id from return_evidence e
        join return_items ri on ri.order_item_id = e.order_item_id and ri.return_request_id = %s
        where e.id = any(%s) and e.user_id = %s and e.return_request_id is null
        for update of e
        """,
        [return_id, evidence_ids, user_id],
    ).fetchall()
    if len(found) != len(evidence_ids):
        raise refused("One of your photos is no longer available. Please upload it again.")
    if evidence_ids:
        db.execute(
            "update return_evidence set return_request_id = %s where id = any(%s)",
            [return_id, evidence_ids],
        )
    db.execute("update return_requests set status = 'pending_review' where id = %s", [return_id])
    photos = f" ({len(evidence_ids)} new photo{'s' if len(evidence_ids) != 1 else ''})" if evidence_ids else ""
    record(db, return_id, "additional_info_required", "pending_review", user_id,
           (comments or "The customer added photos.") + photos)


# Admin lists ----------------------------------------------------------------------------

def like(search: str) -> str:
    """A pattern for ilike that takes % and _ literally."""
    return "%" + search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def list_returns(
    db, status: str | None, search: str, limit: int, offset: int, personal_search: bool = True
) -> dict:
    """Every return request for the admin page. Without personal_search (the demo
    key) only return and order references are searched, as for orders."""
    conditions, values = ["true"], []
    if status:
        conditions.append("r.status = %s")
        values.append(status)
    if search:
        pattern = like(search)
        if personal_search:
            conditions.append(
                "(r.return_ref ilike %s or o.order_ref ilike %s or o.email ilike %s or o.customer_name ilike %s)"
            )
            values += [pattern] * 4
        else:
            conditions.append("(r.return_ref ilike %s or o.order_ref ilike %s)")
            values += [pattern] * 2
    where = " where " + " and ".join(conditions)
    base = " from return_requests r join orders o on o.id = r.order_id" + where
    total = db.execute("select count(*) as n" + base, values).fetchone()["n"]
    rows = db.execute(
        """
        select r.id, r.return_ref, r.status, r.order_id, o.order_ref, r.reason, r.resolution,
               r.refund_amount, r.created_at, r.updated_at, r.channel,
               o.customer_name, o.email
        """ + base + " order by r.created_at desc, r.id limit %s offset %s",
        values + [limit, offset],
    ).fetchall()
    items = return_requests.items_for(db, [row["id"] for row in rows])
    counts = {
        row["status"]: row["n"]
        for row in db.execute("select status, count(*) as n from return_requests group by status").fetchall()
    }
    return {"returns": [row | {"items": items[row["id"]]} for row in rows], "total": total, "counts": counts}


def get_return(db, return_id: UUID) -> dict | None:
    """Everything an admin needs to decide: the request, customer, order, the
    eligibility check from submission, the customer's answers and photos."""
    found = return_requests.get_return(db, return_id)
    if found is None:
        return None
    extra = db.execute(
        """
        select r.eligibility, r.admin_note, o.customer_name, o.email, o.phone, o.status as order_status,
               o.payment_method, o.total as order_total, o.created_at as ordered_at,
               (select status from payments where order_id = o.id order by created_at desc limit 1)
                   as payment_status
        from return_requests r join orders o on o.id = r.order_id where r.id = %s
        """,
        [return_id],
    ).fetchone()
    return found | {
        "customer_name": extra["customer_name"],
        "email": extra["email"],
        "phone": extra["phone"],
        "order_status": extra["order_status"],
        "payment_method": extra["payment_method"],
        "payment_status": extra["payment_status"],
        "order_total": extra["order_total"],
        "ordered_at": extra["ordered_at"],
        "eligibility": extra["eligibility"] or {},
        "next_statuses": next_statuses(found["status"], found["resolution"]),
    }


def list_payments(db, status: str | None, limit: int, offset: int) -> dict:
    where, values = ("where p.status = %s", [status]) if status else ("", [])
    total = db.execute(f"select count(*) as n from payments p {where}", values).fetchone()["n"]
    rows = db.execute(
        f"""
        select p.id, p.transaction_ref, p.method, p.status, p.amount, p.failure_reason, p.created_at,
               o.id as order_id, o.order_ref,
               coalesce(o.customer_name, nullif(pr.full_name, ''), 'Customer') as customer_name
        from payments p
        left join orders o on o.id = p.order_id
        left join profiles pr on pr.id = p.user_id
        {where}
        order by p.created_at desc, p.id limit %s offset %s
        """,
        values + [limit, offset],
    ).fetchall()
    return {"payments": rows, "total": total}


def list_refunds(db, status: str | None, limit: int, offset: int) -> dict:
    where, values = ("where f.status = %s", [status]) if status else ("", [])
    total = db.execute(f"select count(*) as n from refunds f {where}", values).fetchone()["n"]
    rows = db.execute(
        f"""
        select f.id, f.refund_ref, f.amount, f.status, f.created_at, f.completed_at,
               r.id as return_id, r.return_ref, o.order_ref, o.customer_name, p.method as payment_method
        from refunds f
        join return_requests r on r.id = f.return_request_id
        join orders o on o.id = r.order_id
        left join payments p on p.id = f.payment_id
        {where}
        order by f.created_at desc, f.id limit %s offset %s
        """,
        values + [limit, offset],
    ).fetchall()
    return {"refunds": rows, "total": total}


HIDDEN = "Hidden in demo mode"


def hide_customer_text(ret: dict) -> dict:
    """For the demo key: customers' own words (typed answers, comments, replies)
    can contain phone numbers or addresses, so only fixed choices stay visible."""
    choices = {
        q.text: q for q in returns.QUESTIONS.values() if q.kind in ("yes_no", "choice")
    }
    return ret | {
        "comments": HIDDEN if ret["comments"] else "",
        "answers": [
            a if a["question"] in choices else a | {"answer": HIDDEN} for a in ret["answers"]
        ],
        "history": [
            h | {"note": HIDDEN} if h["actor"] == "customer" and h["from_status"] else h
            for h in ret["history"]
        ],
    }


def hide_personal_details(row: dict) -> dict:
    """For the read-only demo key: customers' contact details stay private."""
    hidden = {"customer_name": (row.get("customer_name") or "")[:1] + "***"}
    if "email" in row:
        hidden["email"] = "hidden in demo mode"
    if row.get("phone"):
        hidden["phone"] = row["phone"][:2] + "******" + row["phone"][-2:]
    return row | hidden
