"""Return requests: photo evidence, submitting a request and tracking it.

Whether a return is allowed is decided only by the rules in app/returns.py. This
module stores what the customer sent and runs those rules again, inside the same
transaction, just before saving. Every query is limited to the signed-in customer's
own rows, so someone else's order, photo or return looks exactly like a missing one.
"""

import io
import json
import logging
import uuid
from uuid import UUID

from fastapi import HTTPException
from PIL import Image, ImageOps, UnidentifiedImageError
from psycopg.types.json import Jsonb

from app import returns, storage
from app.orders import new_ref
from app.schemas import ReturnSubmitRequest

logger = logging.getLogger("uvicorn.error")

# A customer can't fill the bucket: at most 3 draft photos per item, and at most
# this many unsubmitted photos across all of their items.
MAX_DRAFT_PHOTOS_PER_CUSTOMER = 9

EXTENSIONS = {"image/jpeg": "jpg", "image/png": "png", "image/webp": "webp"}


def sniff_image(data: bytes) -> str | None:
    """The real type of an image, read from its first bytes. The file name and the
    browser's Content-Type header are ignored: either can claim anything."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


# Pillow refuses images bigger than this, so a small file that unpacks into a huge
# picture (a "decompression bomb") can't use up the server's memory.
Image.MAX_IMAGE_PIXELS = 40_000_000
PILLOW_FORMATS = {"image/jpeg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}


def clean_image(data: bytes, content_type: str) -> bytes:
    """Decode the photo and save a fresh copy. This drops hidden metadata (EXIF data
    such as the GPS location where the photo was taken) and anything appended to
    the file, so only real picture data is stored. Phone photos are turned the
    right way up first, because their rotation lives in that metadata."""
    unreadable = HTTPException(415, "This photo couldn't be read. Please try another JPEG, PNG or WebP image.")
    try:
        with Image.open(io.BytesIO(data)) as image:
            if image.format != PILLOW_FORMATS[content_type]:
                raise unreadable
            image.load()
            upright = ImageOps.exif_transpose(image)
            if content_type == "image/jpeg" and upright.mode not in ("RGB", "L"):
                upright = upright.convert("RGB")
            elif content_type == "image/webp" and upright.mode not in ("RGB", "RGBA"):
                upright = upright.convert("RGBA")
            out = io.BytesIO()
            # No exif= or pnginfo= is passed, so no metadata is written.
            upright.save(out, PILLOW_FORMATS[content_type], **({"quality": 90} if content_type != "image/png" else {}))
            return out.getvalue()
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, ValueError, SyntaxError):
        raise unreadable


def storage_error(error: storage.StorageError) -> HTTPException:
    return HTTPException(503, str(error))


def with_urls(rows: list[dict]) -> list[dict]:
    """Add a short-lived signed URL to each photo. A storage outage leaves url empty
    instead of failing the whole page."""
    try:
        urls = storage.signed_urls([row["storage_path"] for row in rows])
    except storage.StorageError:
        urls = {}
    return [
        {
            "id": row["id"],
            "content_type": row["content_type"],
            "size_bytes": row["size_bytes"],
            "created_at": row["created_at"],
            "url": urls.get(row["storage_path"]),
        }
        for row in rows
    ]


# Evidence --------------------------------------------------------------------------

def workflow_session_id(db, user_id: UUID) -> UUID:
    """The customer's return workflow session. Draft photos hang off it until the
    request is submitted. Made on first use; its state isn't changed here."""
    db.execute(
        "insert into return_workflow_sessions (user_id) values (%s) on conflict (user_id) do nothing",
        [user_id],
    )
    return db.execute(
        "select id from return_workflow_sessions where user_id = %s", [user_id]
    ).fetchone()["id"]


def save_evidence(db, user_id: UUID, order_item_id: UUID, data: bytes) -> dict:
    """Store one photo for a return the customer is preparing."""
    if not data:
        raise HTTPException(422, "The file is empty.")
    if len(data) > returns.MAX_IMAGE_BYTES:
        raise HTTPException(413, "Each photo can be at most 5 MB.")
    content_type = sniff_image(data)
    if content_type is None:
        raise HTTPException(415, "Only JPEG, PNG and WebP photos can be uploaded.")

    # The lock makes two uploads for the same item take turns, so both can't pass
    # the photo limit below at the same moment.
    facts = returns.load_item_facts(db, user_id, order_item_id, lock=True)
    if facts is None:
        raise HTTPException(404, "Order item not found")
    eligibility = returns.check_item(facts, returns.now_utc())
    if not eligibility.eligible and not waiting_for_more_info(db, user_id, order_item_id):
        raise HTTPException(409, {"code": "not_eligible", "message": eligibility.summary})

    counts = db.execute(
        """
        select count(*) filter (where order_item_id = %s) as for_item, count(*) as total
        from return_evidence where user_id = %s and return_request_id is null
        """,
        [order_item_id, user_id],
    ).fetchone()
    if counts["for_item"] >= returns.MAX_EVIDENCE_IMAGES:
        raise HTTPException(409, {
            "code": "too_many_images",
            "message": f"You can upload at most {returns.MAX_EVIDENCE_IMAGES} photos. "
                       "Remove one to add another.",
        })
    if counts["total"] >= MAX_DRAFT_PHOTOS_PER_CUSTOMER:
        raise HTTPException(409, {
            "code": "too_many_drafts",
            "message": "You have too many photos waiting in unfinished returns. "
                       "Remove some before uploading more.",
        })

    # A random name: nothing about the customer's file name is kept.
    data = clean_image(data, content_type)
    path = f"{user_id}/{uuid.uuid4()}.{EXTENSIONS[content_type]}"
    try:
        storage.upload(path, data, content_type)
    except storage.StorageError as error:
        raise storage_error(error)
    try:
        row = db.execute(
            """
            insert into return_evidence
                (user_id, session_id, order_item_id, storage_path, content_type, size_bytes)
            values (%s, %s, %s, %s, %s, %s)
            returning id, storage_path, content_type, size_bytes, created_at
            """,
            [user_id, workflow_session_id(db, user_id), order_item_id, path, content_type, len(data)],
        ).fetchone()
    except Exception:
        remove_files([path])  # Don't leave a file that nothing points to.
        raise
    return with_urls([row])[0]


def waiting_for_more_info(db, user_id: UUID, order_item_id: UUID) -> bool:
    """Whether an admin asked for more information about a return of this item.
    The customer may then upload more photos, though the item is already in a return."""
    return db.execute(
        """
        select 1 from return_requests r join return_items ri on ri.return_request_id = r.id
        where ri.order_item_id = %s and r.user_id = %s and r.status = 'additional_info_required'
        """,
        [order_item_id, user_id],
    ).fetchone() is not None


def list_draft_evidence(db, user_id: UUID, order_item_id: UUID) -> list[dict]:
    """Photos uploaded for this item that aren't part of a submitted request yet."""
    rows = db.execute(
        """
        select id, storage_path, content_type, size_bytes, created_at from return_evidence
        where user_id = %s and order_item_id = %s and return_request_id is null
        order by created_at
        """,
        [user_id, order_item_id],
    ).fetchall()
    return with_urls(rows)


def delete_draft_evidence(db, user_id: UUID, evidence_id: UUID) -> str | None:
    """Remove a photo's record before it is submitted, and return its file path.
    Submitted photos stay for the admin. The caller deletes the file once the
    change is saved, so a failed save never leaves a record without its file."""
    row = db.execute(
        """
        delete from return_evidence
        where id = %s and user_id = %s and return_request_id is null
        returning storage_path
        """,
        [evidence_id, user_id],
    ).fetchone()
    return row["storage_path"] if row else None


def remove_files(paths: list[str]) -> None:
    try:
        storage.remove(paths)
    except storage.StorageError:
        logger.warning("Could not delete %s from storage", paths)


# Submitting ------------------------------------------------------------------------

def eligibility_snapshot(result: returns.Eligibility) -> dict:
    """What the rules said at submission time, kept with the request for the admin."""
    return json.loads(json.dumps({
        "eligible": result.eligible,
        "summary": result.summary,
        "return_eligibility": result.return_eligibility,
        "return_window_days": result.return_window_days,
        "return_policy": result.return_policy,
        "delivered_at": result.delivered_at,
        "return_deadline": result.return_deadline,
        "days_left": result.days_left,
        "returnable_quantity": result.returnable_quantity,
        "evidence_required": result.evidence_required,
        "allowed_resolutions": result.allowed_resolutions,
        "checked_at": returns.now_utc(),
    }, default=str))


def refused(result: returns.Eligibility) -> HTTPException:
    return HTTPException(409, {
        "code": "not_eligible",
        "message": result.problems[0].message,
        "problems": [{"code": p.code, "message": p.message} for p in result.problems],
    })


def submit_return(
    db, user_id: UUID, request: ReturnSubmitRequest, channel: str = "form"
) -> tuple[UUID, bool]:
    """Check the request against the rules again and save it.

    Returns (return id, created). created is False when this idempotency key was
    already used, so a repeated click returns the first request.
    """
    # Holding the order item's lock means two submissions for it run one at a time.
    facts = returns.load_item_facts(db, user_id, request.order_item_id, lock=True)
    if facts is None:
        raise HTTPException(404, "Order item not found")

    existing = db.execute(
        "select id from return_requests where user_id = %s and idempotency_key = %s",
        [user_id, request.idempotency_key],
    ).fetchone()
    if existing:
        return existing["id"], False

    evidence_ids = list(dict.fromkeys(request.evidence_ids))  # Ignore repeats.
    evidence = db.execute(
        """
        select id from return_evidence
        where id = any(%s) and user_id = %s and order_item_id = %s and return_request_id is null
        for update
        """,
        [evidence_ids, user_id, request.order_item_id],
    ).fetchall()
    if len(evidence) != len(evidence_ids):
        raise HTTPException(409, {
            "code": "evidence_missing",
            "message": "One of your photos is no longer available. Please upload it again.",
        })

    choice = returns.ReturnChoice(
        quantity=request.quantity,
        reason=request.reason,
        comments=request.comments,
        evidence_count=len(evidence_ids),
        resolution=request.resolution,
        answers=request.answers,
    )
    result = returns.check_item(facts, returns.now_utc(), choice)
    if not result.eligible:
        raise refused(result)
    answers, _ = returns.clean_answers(request.reason, request.answers)

    created = db.execute(
        """
        insert into return_requests (
            return_ref, order_id, user_id, reason, comments, answers, resolution,
            refund_amount, eligibility, idempotency_key, channel
        )
        values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        returning id
        """,
        [
            new_ref("RET"), facts.order_id, user_id, request.reason, request.comments.strip(),
            Jsonb(answers), request.resolution, result.refund_amount or 0,
            Jsonb(eligibility_snapshot(result)), request.idempotency_key, channel,
        ],
    ).fetchone()
    return_id = created["id"]
    db.execute(
        "insert into return_items (return_request_id, order_item_id, quantity, unit_price)"
        " values (%s, %s, %s, %s)",
        [return_id, facts.order_item_id, request.quantity, facts.unit_price],
    )
    if evidence_ids:
        db.execute(
            "update return_evidence set return_request_id = %s where id = any(%s)",
            [return_id, evidence_ids],
        )
    db.execute(
        """
        insert into return_status_history (return_request_id, from_status, to_status, changed_by, note)
        values (%s, null, 'pending_review', %s, 'Submitted by the customer')
        """,
        [return_id, user_id],
    )
    return return_id, True


# Tracking --------------------------------------------------------------------------

SUMMARY_SELECT = """
    select r.id, r.return_ref, r.status, r.order_id, o.order_ref, r.reason, r.resolution,
           r.refund_amount, r.created_at, r.updated_at
    from return_requests r join orders o on o.id = r.order_id
"""


def items_for(db, return_ids: list[UUID]) -> dict[UUID, list[dict]]:
    rows = db.execute(
        """
        select ri.return_request_id, ri.order_item_id, i.product_id, i.product_name,
               i.product_image_url, ri.quantity, ri.unit_price
        from return_items ri join order_items i on i.id = ri.order_item_id
        where ri.return_request_id = any(%s)
        order by i.product_name
        """,
        [return_ids],
    ).fetchall()
    grouped: dict[UUID, list[dict]] = {rid: [] for rid in return_ids}
    for row in rows:
        grouped[row.pop("return_request_id")].append(row)
    return grouped


def list_returns(db, user_id: UUID) -> list[dict]:
    """The customer's return requests, newest first."""
    rows = db.execute(
        SUMMARY_SELECT + " where r.user_id = %s order by r.created_at desc limit 100", [user_id]
    ).fetchall()
    items = items_for(db, [row["id"] for row in rows])
    return [row | {"items": items[row["id"]]} for row in rows]


def get_return(db, return_id: UUID, user_id: UUID | None = None) -> dict | None:
    """One return request with its photos and history. With user_id, only if it's theirs."""
    owner = " and r.user_id = %s" if user_id else ""
    row = db.execute(
        """
        select r.id, r.return_ref, r.status, r.order_id, o.order_ref, r.reason, r.resolution,
               r.refund_amount, r.created_at, r.updated_at, r.comments, r.answers, r.channel,
               r.rejection_reason, r.pickup_date, r.eligibility, o.delivered_at
        from return_requests r join orders o on o.id = r.order_id
        where r.id = %s
        """ + owner,
        [return_id, user_id] if user_id else [return_id],
    ).fetchone()
    if row is None:
        return None

    evidence = db.execute(
        "select id, storage_path, content_type, size_bytes, created_at from return_evidence"
        " where return_request_id = %s order by created_at",
        [return_id],
    ).fetchall()
    # Who made each change: the customer, or the store (an admin account or key).
    history = db.execute(
        """
        select h.from_status, h.to_status, h.note, h.created_at,
               case when h.changed_by = r.user_id then 'customer' else 'store' end as actor
        from return_status_history h join return_requests r on r.id = h.return_request_id
        where h.return_request_id = %s order by h.created_at, h.id
        """,
        [return_id],
    ).fetchall()
    refunds = db.execute(
        "select refund_ref, amount, status, created_at, completed_at from refunds"
        " where return_request_id = %s order by created_at",
        [return_id],
    ).fetchall()
    snapshot = row.pop("eligibility") or {}
    stored = row.pop("answers") or {}
    answers = [
        {"id": q.id, "question": q.text, "answer": stored[q.id]}
        for q in returns.get_return_questions(row["reason"])
        if q.id in stored
    ]
    return row | {
        "items": items_for(db, [return_id])[return_id],
        "answers": answers,
        "eligibility_summary": snapshot.get("summary", ""),
        "return_deadline": snapshot.get("return_deadline"),
        "return_policy": snapshot.get("return_policy", ""),
        "evidence": with_urls(evidence),
        "history": history,
        "refunds": refunds,
    }
