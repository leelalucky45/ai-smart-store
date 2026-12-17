from uuid import UUID

from fastapi import APIRouter, HTTPException, Response
from fastapi.responses import JSONResponse

from app import orders
from app.auth import User
from app.database import Database
from app.rate_limit import RateLimiter
from app.schemas import Order, OrderSummary, PaymentFailed, PlaceOrderRequest

router = APIRouter(prefix="/api/orders", tags=["orders"])

checkouts = RateLimiter(10, 60, "Too many checkout attempts. Please wait a minute.")


@router.post(
    "",
    response_model=Order,
    status_code=201,
    responses={
        200: {"model": Order, "description": "This request was already handled"},
        402: {"model": PaymentFailed, "description": "The simulated payment failed"},
        409: {"description": "Stock or prices changed; nothing was charged"},
    },
)
def place_order(body: PlaceOrderRequest, user: User, db: Database, response: Response):
    """Place an order. Prices, stock and the total are all checked here again."""
    checkouts.hit(str(user.id))
    result = orders.place_order(db, user, body)
    if result.failed_payment_ref:
        # Returned, not raised, so the failed payment is still recorded.
        return JSONResponse(
            {"detail": result.failure_reason, "payment_ref": result.failed_payment_ref}, 402
        )
    if not result.created:
        response.status_code = 200
    return orders.get_order(db, result.order_id, user.id)


@router.get("", response_model=list[OrderSummary])
def list_orders(user: User, db: Database):
    """The signed-in customer's own orders, newest first."""
    return orders.list_orders(db, user.id)


@router.get("/{order_id}", response_model=Order)
def get_order(order_id: UUID, user: User, db: Database):
    order = orders.get_order(db, order_id, user.id)
    if order is None:
        raise HTTPException(404, "Order not found")
    return order
