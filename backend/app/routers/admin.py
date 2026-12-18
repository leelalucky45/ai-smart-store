from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query

from app import admin_returns, orders
from app.auth import Admin, get_role, optional_user
from app.database import Database
from app.schemas import (
    AdminOrder,
    AdminOrderPage,
    AdminPaymentPage,
    AdminRefundPage,
    AdminReturnDetail,
    AdminReturnPage,
    CurrentUser,
    OrderStatus,
    OrderStatusUpdate,
    ReturnStatus,
    ReturnStatusUpdate,
)

router = APIRouter(prefix="/api/admin", tags=["admin"])

Role = Annotated[Literal["admin", "demo"], Depends(get_role)]


@router.get("/check", status_code=204, dependencies=[Depends(get_role)])
def check_admin_key():
    """Lets the admin page test a key (real or demo) at sign-in. The write routes check it again."""


@router.get("/orders", response_model=AdminOrderPage)
def list_orders(
    role: Role,
    db: Database,
    status: OrderStatus | None = None,
    search: Annotated[str, Query(max_length=100)] = "",
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """Every customer's orders, newest first. Search matches the order reference, name or email (the demo key: the reference only)."""
    page = orders.list_all_orders(db, status, search.strip(), limit, offset, personal_search=role == "admin")
    if role == "demo":
        page["orders"] = [orders.hide_personal_details(order) for order in page["orders"]]
    return page


@router.get("/orders/{order_id}", response_model=AdminOrder)
def get_order(order_id: UUID, role: Role, db: Database):
    order = orders.get_order(db, order_id)
    if order is None:
        raise HTTPException(404, "Order not found")
    if role == "demo":
        order = orders.hide_personal_details(order)
    return orders.with_next_statuses(order)


@router.post("/orders/{order_id}/status", response_model=AdminOrder, dependencies=[Admin])
def update_order_status(
    order_id: UUID,
    body: OrderStatusUpdate,
    db: Database,
    user: CurrentUser | None = Depends(optional_user),
):
    """Move an order to its next status. Only the next steps in the order's flow are allowed."""
    # Recorded as the admin who made the change; an admin key has no account.
    changed_by = user.id if user and user.role == "admin" else None
    order = orders.update_order_status(db, order_id, body.status, body.note, changed_by)
    return orders.with_next_statuses(order)


# Returns, payments and refunds (Phase 18) ----------------------------------------------

Search = Annotated[str, Query(max_length=100)]
Limit = Annotated[int, Query(ge=1, le=100)]
Offset = Annotated[int, Query(ge=0)]


def admin_id(user: CurrentUser | None) -> UUID | None:
    """The admin who made a change; an admin key has no account."""
    return user.id if user and user.role == "admin" else None


@router.get("/returns", response_model=AdminReturnPage)
def list_returns(
    role: Role, db: Database, status: ReturnStatus | None = None,
    search: Search = "", limit: Limit = 25, offset: Offset = 0,
):
    """Every return request, newest first. Search matches return or order reference, name or email (the demo key: references only)."""
    page = admin_returns.list_returns(
        db, status, search.strip(), limit, offset, personal_search=role == "admin"
    )
    if role == "demo":
        page["returns"] = [admin_returns.hide_personal_details(r) for r in page["returns"]]
    return page


@router.get("/returns/{return_id}", response_model=AdminReturnDetail)
def get_return(return_id: UUID, role: Role, db: Database):
    """A return request with the customer, order, eligibility check, answers and photos."""
    found = admin_returns.get_return(db, return_id)
    if found is None:
        raise HTTPException(404, "Return request not found")
    if role == "demo":
        # Customers' photos can show their homes or faces: not for the public demo key.
        found = admin_returns.hide_customer_text(admin_returns.hide_personal_details(found))
        found["evidence"] = [photo | {"url": None} for photo in found["evidence"]]
    return found


@router.post("/returns/{return_id}/status", response_model=AdminReturnDetail, dependencies=[Admin])
def update_return_status(
    return_id: UUID,
    body: ReturnStatusUpdate,
    db: Database,
    user: CurrentUser | None = Depends(optional_user),
):
    """Approve, reject, ask for more information, schedule pickup, confirm the item
    is back, and process the (simulated) refund or the replacement. Only the next
    steps of the return's flow are allowed."""
    admin_returns.update_status(
        db, return_id, body.status, body.note, admin_id(user), body.rejection_reason, body.pickup_date
    )
    return admin_returns.get_return(db, return_id)


@router.get("/payments", response_model=AdminPaymentPage)
def list_payments(role: Role, db: Database, status: str | None = Query(None, max_length=30),
                  limit: Limit = 25, offset: Offset = 0):
    """Every simulated payment, newest first, including failed ones."""
    page = admin_returns.list_payments(db, status, limit, offset)
    if role == "demo":
        page["payments"] = [admin_returns.hide_personal_details(p) for p in page["payments"]]
    return page


@router.get("/refunds", response_model=AdminRefundPage)
def list_refunds(role: Role, db: Database, status: str | None = Query(None, max_length=30),
                 limit: Limit = 25, offset: Offset = 0):
    """Every simulated refund, newest first."""
    page = admin_returns.list_refunds(db, status, limit, offset)
    if role == "demo":
        page["refunds"] = [admin_returns.hide_personal_details(r) for r in page["refunds"]]
    return page
