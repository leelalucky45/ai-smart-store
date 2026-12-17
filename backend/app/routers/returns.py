from uuid import UUID

from fastapi import APIRouter, HTTPException

from app import returns
from app.auth import User
from app.database import Database
from app.schemas import (
    ItemEligibility,
    OrderEligibility,
    ReturnCheckRequest,
    ReturnPolicyOverview,
)

router = APIRouter(tags=["returns"])


@router.get("/api/returns/policy", response_model=ReturnPolicyOverview)
def return_policy(db: Database):
    """The store's return rules: reasons, photo requirements and each category's window."""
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
    """Check a return before it is submitted: quantity, reason, photos and resolution.

    Nothing is saved. Submitting a return (Phase 16) runs the same check again.
    """
    choice = returns.ReturnChoice(**body.model_dump(exclude={"order_item_id"}))
    result = returns.check_return_eligibility(db, user.id, body.order_item_id, choice)
    if result is None:
        raise HTTPException(404, "Order item not found")
    return result
