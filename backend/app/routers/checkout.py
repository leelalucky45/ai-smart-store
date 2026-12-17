from fastapi import APIRouter

from app import orders
from app.auth import User
from app.database import Database
from app.schemas import (
    INDIAN_STATES, MAX_QUANTITY, CheckoutConfig, Quote, QuoteRequest, SavedAddress,
)

router = APIRouter(prefix="/api/checkout", tags=["checkout"])


@router.get("/config", response_model=CheckoutConfig)
def config():
    """Delivery rules and the list of states, so the page and the backend agree."""
    return {
        "states": INDIAN_STATES,
        "delivery_charge": orders.DELIVERY_CHARGE,
        "free_delivery_from": orders.FREE_DELIVERY_FROM,
        "max_quantity": MAX_QUANTITY,
    }


@router.post("/quote", response_model=Quote)
def quote(body: QuoteRequest, db: Database):
    """Prices, delivery charge and total for a cart, from current database prices.

    Changes nothing, so it needs no sign-in. Placing the order calculates it all again.
    """
    return orders.build_quote(db, body.items)


@router.get("/address", response_model=SavedAddress | None)
def saved_address(user: User, db: Database):
    """The address saved at the customer's last checkout, to fill in the form."""
    return db.execute(
        "select full_name, phone, line1, line2, city, state, postal_code"
        " from addresses where user_id = %s and is_default",
        [user.id],
    ).fetchone()
