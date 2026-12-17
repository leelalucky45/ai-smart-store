"""Checkout rules: prices, delivery charges, stock, simulated payments and orders.

Plain, deterministic Python. The browser only sends product ids and quantities;
every price comes from the database. Nothing here calls an LLM.
"""

import secrets
from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException

from app.schemas import CartLine, CurrentUser, PlaceOrderRequest, MAX_QUANTITY

FREE_DELIVERY_FROM = Decimal("499.00")
DELIVERY_CHARGE = Decimal("49.00")
DELIVERY_DAYS = 5  # Expected delivery date = order date + this many days.

PAYMENT_FAILURES = {
    "upi": "The UPI payment was declined. This is a simulated failure: no money was taken.",
    "card": "The bank declined the card. This is a simulated failure: no money was taken.",
}


def delivery_charge(subtotal: Decimal) -> Decimal:
    return Decimal("0.00") if subtotal == 0 or subtotal >= FREE_DELIVERY_FROM else DELIVERY_CHARGE


def merge_lines(items: list[CartLine]) -> dict[UUID, int]:
    """Add up repeated products. Raises 422 if a product's total is too high."""
    merged: dict[UUID, int] = {}
    for item in items:
        merged[item.product_id] = merged.get(item.product_id, 0) + item.quantity
    for quantity in merged.values():
        if quantity > MAX_QUANTITY:
            raise HTTPException(422, f"You can order at most {MAX_QUANTITY} of each product")
    return merged


def build_quote(db, items: list[CartLine], lock: bool = False) -> dict:
    """Price the cart from current database prices and check stock.

    With lock=True the product rows stay locked until the transaction ends, so
    nobody else can buy the same stock in between (used when placing an order).
    """
    wanted = merge_lines(items)
    # Locking in id order means two checkouts can never wait on each other forever.
    products = db.execute(
        f"""
        select id, name, image_url, price, stock, return_eligibility,
               return_window_days, return_policy, allowed_resolutions
        from products where id = any(%s) order by id
        {"for update" if lock else ""}
        """,
        [list(wanted)],
    ).fetchall()
    found = {product["id"]: product for product in products}

    lines, problems = [], []
    for product_id, quantity in wanted.items():
        product = found.get(product_id)
        if product is None:
            problems.append(
                {"product_id": product_id, "name": None, "reason": "unavailable", "available": 0}
            )
            continue
        if product["stock"] < quantity:
            problems.append({
                "product_id": product_id,
                "name": product["name"],
                "reason": "out_of_stock" if product["stock"] == 0 else "not_enough_stock",
                "available": product["stock"],
            })
            continue
        lines.append({
            "product_id": product_id,
            "name": product["name"],
            "image_url": product["image_url"],
            "unit_price": product["price"],
            "quantity": quantity,
            "line_total": product["price"] * quantity,
            "stock": product["stock"],
            "return_eligibility": product["return_eligibility"],
            "return_window_days": product["return_window_days"],
            "return_policy": product["return_policy"],
            "allowed_resolutions": product["allowed_resolutions"],
        })

    subtotal = sum((line["line_total"] for line in lines), Decimal("0.00"))
    charge = delivery_charge(subtotal)
    return {
        "lines": lines,
        "problems": problems,
        "subtotal": subtotal,
        "delivery_charge": charge,
        "total": subtotal + charge,
        "free_delivery_from": FREE_DELIVERY_FROM,
    }


def new_ref(prefix: str) -> str:
    """A short reference customers can read out, e.g. ORD-7K2M9QXA4P."""
    alphabet = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # No 0/O or 1/I to mix up.
    return f"{prefix}-" + "".join(secrets.choice(alphabet) for _ in range(10))


@dataclass
class PaymentResult:
    status: str  # "pending" (cash on delivery), "succeeded" or "failed"
    failure_reason: str | None = None


def simulate_payment(method: str, outcome: str) -> PaymentResult:
    """A pretend payment gateway. No money moves and no card or UPI details exist."""
    if method == "cod":
        return PaymentResult("pending")  # Collected by the courier on delivery.
    if outcome == "failure":
        return PaymentResult("failed", PAYMENT_FAILURES[method])
    return PaymentResult("succeeded")


@dataclass
class PlaceOrderResult:
    order_id: UUID | None = None
    created: bool = False  # False when the same request was already handled.
    failed_payment_ref: str | None = None
    failure_reason: str | None = None


def place_order(db, user: CurrentUser, request: PlaceOrderRequest) -> PlaceOrderResult:
    """Check everything again, take the (simulated) payment and create the order.

    Runs in the caller's transaction: either the order, its items, the stock
    change and the payment are all saved, or none of them are.
    """
    # Requests with the same key wait for each other here, so a double click
    # can't create two orders even if both arrive at the same moment.
    db.execute(
        "select pg_advisory_xact_lock(hashtextextended(%s, 0))",
        [f"order:{user.id}:{request.idempotency_key}"],
    )
    existing = db.execute(
        "select id from orders where user_id = %s and idempotency_key = %s",
        [user.id, request.idempotency_key],
    ).fetchone()
    if existing:
        return PlaceOrderResult(order_id=existing["id"])

    quote = build_quote(db, request.items, lock=True)
    if quote["problems"]:
        raise HTTPException(409, {
            "code": "stock_changed",
            "message": "Some items are no longer available in the quantity you chose.",
            "problems": [
                {**problem, "product_id": str(problem["product_id"])}
                for problem in quote["problems"]
            ],
        })
    if quote["total"] != request.expected_total:
        raise HTTPException(409, {
            "code": "price_changed",
            "message": "Prices have changed since you opened checkout. Please review the new total.",
        })

    payment = simulate_payment(request.payment.method, request.payment.simulate)
    if payment.status == "failed":
        ref = new_ref("PAY")
        db.execute(
            """
            insert into payments (user_id, method, status, amount, transaction_ref, failure_reason)
            values (%s, %s, 'failed', %s, %s, %s)
            """,
            [user.id, request.payment.method, quote["total"], ref, payment.failure_reason],
        )
        return PlaceOrderResult(failed_payment_ref=ref, failure_reason=payment.failure_reason)

    delivery = request.delivery
    order = db.execute(
        """
        insert into orders (
            order_ref, user_id, idempotency_key, payment_method, customer_name, email,
            phone, address_line1, address_line2, city, state, postal_code, subtotal,
            delivery_charge, total, expected_delivery_date
        ) values (
            %(ref)s, %(user_id)s, %(key)s, %(method)s, %(customer_name)s, %(email)s,
            %(phone)s, %(address_line1)s, %(address_line2)s, %(city)s, %(state)s,
            %(postal_code)s, %(subtotal)s, %(delivery_charge)s, %(total)s,
            current_date + %(days)s
        ) returning id
        """,
        delivery.model_dump() | {
            "ref": new_ref("ORD"),
            "user_id": user.id,
            "key": request.idempotency_key,
            "method": request.payment.method,
            "subtotal": quote["subtotal"],
            "delivery_charge": quote["delivery_charge"],
            "total": quote["total"],
            "days": DELIVERY_DAYS,
        },
    ).fetchone()

    for line in quote["lines"]:
        # Purchase-time price and return policy are copied into the order, so
        # later changes to the product never affect this order.
        db.execute(
            """
            insert into order_items (
                order_id, product_id, product_name, product_image_url, unit_price,
                quantity, return_eligibility, return_window_days, return_policy,
                allowed_resolutions
            ) values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            [
                order["id"], line["product_id"], line["name"], line["image_url"],
                line["unit_price"], line["quantity"], line["return_eligibility"],
                line["return_window_days"], line["return_policy"], line["allowed_resolutions"],
            ],
        )
        # The rows are locked, but the condition still guards against going below zero.
        updated = db.execute(
            "update products set stock = stock - %s where id = %s and stock >= %s",
            [line["quantity"], line["product_id"], line["quantity"]],
        ).rowcount
        if updated != 1:
            raise HTTPException(409, {"code": "stock_changed", "message": "Stock changed. Please try again."})

    db.execute(
        """
        insert into payments (user_id, order_id, method, status, amount, transaction_ref)
        values (%s, %s, %s, %s, %s, %s)
        """,
        [user.id, order["id"], request.payment.method, payment.status, quote["total"], new_ref("PAY")],
    )
    db.execute(
        """
        insert into order_status_history (order_id, from_status, to_status, changed_by, note)
        values (%s, null, 'placed', %s, 'Order placed by the customer')
        """,
        [order["id"], user.id],
    )
    if request.save_address:
        save_default_address(db, user.id, delivery)
    return PlaceOrderResult(order_id=order["id"], created=True)


def save_default_address(db, user_id, delivery) -> None:
    values = {
        "user_id": user_id,
        "full_name": delivery.customer_name,
        "phone": delivery.phone,
        "line1": delivery.address_line1,
        "line2": delivery.address_line2,
        "city": delivery.city,
        "state": delivery.state,
        "postal_code": delivery.postal_code,
    }
    updated = db.execute(
        """
        update addresses set full_name = %(full_name)s, phone = %(phone)s, line1 = %(line1)s,
            line2 = %(line2)s, city = %(city)s, state = %(state)s, postal_code = %(postal_code)s
        where user_id = %(user_id)s and is_default
        """,
        values,
    ).rowcount
    if not updated:
        db.execute(
            """
            insert into addresses (user_id, full_name, phone, line1, line2, city, state,
                                   postal_code, is_default)
            values (%(user_id)s, %(full_name)s, %(phone)s, %(line1)s, %(line2)s, %(city)s,
                    %(state)s, %(postal_code)s, true)
            """,
            values,
        )


def get_order(db, order_id: UUID, user_id: UUID | None = None) -> dict | None:
    """The order with its items and latest payment. With user_id, only that
    customer's order is found: someone else's looks exactly like a missing one."""
    order = db.execute(
        """
        select o.*, p.status as payment_status, p.transaction_ref as payment_ref
        from orders o
        left join lateral (
            select status, transaction_ref from payments
            where order_id = o.id order by created_at desc limit 1
        ) p on true
        where o.id = %s and (%s::uuid is null or o.user_id = %s)
        """,
        [order_id, user_id, user_id],
    ).fetchone()
    if order is None:
        return None
    order["items"] = db.execute(
        "select * from order_items where order_id = %s order by created_at, product_name",
        [order_id],
    ).fetchall()
    return order
