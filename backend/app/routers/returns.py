from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool

from app import admin_returns, return_requests, returns
from app.auth import User
from app.database import Database
from app.rate_limit import RateLimiter
from app.schemas import (
    Evidence,
    ItemEligibility,
    OrderEligibility,
    ReturnCheckRequest,
    ReturnDetail,
    ReturnInfoResponse,
    ReturnPolicyOverview,
    ReturnSubmitRequest,
    ReturnSummary,
)

router = APIRouter(tags=["returns"])

uploads = RateLimiter(20, 600, "Too many uploads. Please wait a few minutes.")
submissions = RateLimiter(10, 60, "Too many return requests. Please wait a minute.")


@router.get("/api/returns/policy", response_model=ReturnPolicyOverview)
def return_policy(db: Database):
    """The store's return rules: reasons, follow-up questions, photo rules and windows."""
    return returns.policy_overview(db)


@router.get("/api/orders/{order_id}/return-eligibility", response_model=OrderEligibility)
def order_return_eligibility(order_id: UUID, user: User, db: Database):
    """Whether each item of one of your orders can be returned, and until when."""
    items = returns.order_eligibility(db, user.id, order_id)
    if items is None:
        raise HTTPException(404, "Order not found")
    return {"order_id": order_id, "items": items}


@router.post("/api/returns/check", response_model=ItemEligibility)
def check_return(body: ReturnCheckRequest, user: User, db: Database):
    """Check a return before it is submitted: quantity, reason, answers, photos and
    resolution. Nothing is saved. Submitting runs the same check again."""
    choice = returns.ReturnChoice(**body.model_dump(exclude={"order_item_id"}))
    result = returns.check_return_eligibility(db, user.id, body.order_item_id, choice)
    if result is None:
        raise HTTPException(404, "Order item not found")
    return result


# Photo evidence ---------------------------------------------------------------------

@router.post(
    "/api/returns/evidence",
    response_model=Evidence,
    status_code=201,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {t: {"schema": {"type": "string", "format": "binary"}}
                        for t in returns.IMAGE_TYPES},
        }
    },
)
async def upload_evidence(order_item_id: UUID, request: Request, user: User, db: Database):
    """Upload one photo (the raw file as the request body) for a return you are
    preparing. The type is read from the file itself; at most 5 MB."""
    uploads.hit(str(user.id))
    too_big = HTTPException(413, "Each photo can be at most 5 MB.")
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > returns.MAX_IMAGE_BYTES:
        raise too_big
    data = bytearray()
    async for chunk in request.stream():  # Stop reading as soon as it's too big.
        data += chunk
        if len(data) > returns.MAX_IMAGE_BYTES:
            raise too_big
    # The database and storage calls block, so they run off the event loop.
    return await run_in_threadpool(
        return_requests.save_evidence, db, user.id, order_item_id, bytes(data)
    )


@router.get("/api/returns/evidence", response_model=list[Evidence])
def draft_evidence(order_item_id: UUID, user: User, db: Database):
    """Photos you uploaded for this item that haven't been submitted yet."""
    return return_requests.list_draft_evidence(db, user.id, order_item_id)


@router.delete("/api/returns/evidence/{evidence_id}", status_code=204)
def delete_evidence(evidence_id: UUID, user: User, db: Database, background: BackgroundTasks):
    """Remove a photo before submitting. Submitted photos can't be removed."""
    path = return_requests.delete_draft_evidence(db, user.id, evidence_id)
    if path is None:
        raise HTTPException(404, "Photo not found")
    # Background tasks run after the response, so after the database change is saved.
    background.add_task(return_requests.remove_files, [path])


# Return requests --------------------------------------------------------------------

@router.post(
    "/api/returns",
    response_model=ReturnDetail,
    status_code=201,
    responses={
        200: {"model": ReturnDetail, "description": "This request was already submitted"},
        409: {"description": "The return isn't allowed; detail.problems says why"},
    },
)
def submit_return(body: ReturnSubmitRequest, user: User, db: Database, response: Response):
    """Submit a return request. Every rule is checked again here before it is saved."""
    submissions.hit(str(user.id))
    return_id, created = return_requests.submit_return(db, user.id, body)
    if not created:
        response.status_code = 200
    return return_requests.get_return(db, return_id, user.id)


@router.get("/api/returns", response_model=list[ReturnSummary])
def list_returns(user: User, db: Database):
    """Your return requests, newest first."""
    return return_requests.list_returns(db, user.id)


@router.get("/api/returns/{return_id}", response_model=ReturnDetail)
def get_return(return_id: UUID, user: User, db: Database):
    found = return_requests.get_return(db, return_id, user.id)
    if found is None:
        raise HTTPException(404, "Return request not found")
    return found


@router.post("/api/returns/{return_id}/respond", response_model=ReturnDetail)
def respond_to_return(return_id: UUID, body: ReturnInfoResponse, user: User, db: Database):
    """Answer the store's request for more information: a message, new photos, or both.
    The return then goes back to review."""
    submissions.hit(str(user.id))
    admin_returns.customer_respond(db, user.id, return_id, body.comments, body.evidence_ids)
    return return_requests.get_return(db, return_id, user.id)
