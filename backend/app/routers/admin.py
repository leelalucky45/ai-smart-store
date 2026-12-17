from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query

from app import orders
from app.auth import Admin, get_role, optional_user
from app.database import Database
from app.schemas import AdminOrder, AdminOrderPage, CurrentUser, OrderStatus, OrderStatusUpdate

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
    """Every customer's orders, newest first. Search matches the order reference, name or email."""
    page = orders.list_all_orders(db, status, search.strip(), limit, offset)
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
