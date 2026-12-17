"""Checkout, simulated payments and placing orders (spec tests 4-7)."""

import uuid
from decimal import Decimal

import pytest

from app.routers import orders as order_routes
from tests.helpers import login
from tests.test_products import body_of

DELIVERY = {
    "customer_name": "Zyx Tester",
    "email": "zyx-customer@test.invalid",
    "phone": "98765 43210",
    "address_line1": "12 MG Road",
    "address_line2": "Flat 4B",
    "city": "Pune",
    "state": "Maharashtra",
    "postal_code": "411001",
}


@pytest.fixture
def shopper(client, customer):
    """A signed-in customer with fresh checkout limits."""
    order_routes.checkouts.reset()
    login(client, customer)
    return customer


def order_body(product, quantity=1, method="cod", simulate="success", total=None, **changes):
    if total is None:
        subtotal = Decimal(str(product["price"])) * quantity
        total = subtotal + (0 if subtotal >= 499 else 49)
    return {
        "idempotency_key": str(uuid.uuid4()),
        "items": [{"product_id": product["id"], "quantity": quantity}],
        "delivery": DELIVERY,
        "payment": {"method": method, "simulate": simulate},
        "expected_total": str(total),
    } | changes


def stock_of(client, product):
    return client.get(f"/api/products/{product['id']}").json()["stock"]


def test_config_lists_states_and_delivery_rules(client):
    config = client.get("/api/checkout/config").json()
    assert "Maharashtra" in config["states"] and len(config["states"]) == 36
    assert (config["delivery_charge"], config["free_delivery_from"]) == (49, 499)


def test_quote_uses_database_prices_and_adds_delivery(client, product):
    items = [{"product_id": product["id"], "quantity": 2}, {"product_id": product["id"], "quantity": 1}]
    quote = client.post("/api/checkout/quote", json={"items": items}).json()
    assert [(line["quantity"], line["unit_price"]) for line in quote["lines"]] == [(3, 19.99)]
    assert (quote["subtotal"], quote["delivery_charge"], quote["total"]) == (59.97, 49, 108.97)
    assert quote["lines"][0]["return_window_days"] == 7


def test_delivery_is_free_from_499(client, admin, product):
    client.put(f"/api/products/{product['id']}", json=body_of(product, price=499), headers=admin)
    quote = client.post("/api/checkout/quote", json={"items": [{"product_id": product["id"], "quantity": 1}]}).json()
    assert (quote["delivery_charge"], quote["total"]) == (0, 499)


def test_quote_reports_stock_problems(client, admin, product):
    missing = str(uuid.uuid4())
    items = [{"product_id": product["id"], "quantity": 8}, {"product_id": missing, "quantity": 1}]
    quote = client.post("/api/checkout/quote", json={"items": items}).json()
    assert quote["lines"] == []
    assert {(p["reason"], p["available"]) for p in quote["problems"]} == {
        ("not_enough_stock", 7), ("unavailable", 0)
    }


def test_quantity_limits(client, product):
    too_many = [{"product_id": product["id"], "quantity": 6}] * 2  # 12 in total.
    assert client.post("/api/checkout/quote", json={"items": too_many}).status_code == 422
    zero = [{"product_id": product["id"], "quantity": 0}]
    assert client.post("/api/checkout/quote", json={"items": zero}).status_code == 422
    assert client.post("/api/checkout/quote", json={"items": []}).status_code == 422


def test_placing_an_order_needs_sign_in(client, supabase, product):
    assert client.post("/api/orders", json=order_body(product)).status_code == 401


def test_cash_on_delivery_order(client, shopper, product):
    response = client.post("/api/orders", json=order_body(product, quantity=2))
    assert response.status_code == 201, response.text
    order = response.json()
    assert order["order_ref"].startswith("ORD-")
    assert (order["status"], order["payment_method"], order["payment_status"]) == ("placed", "cod", "pending")
    assert (order["subtotal"], order["delivery_charge"], order["total"]) == (39.98, 49, 88.98)
    assert order["phone"] == "9876543210"
    assert order["expected_delivery_date"] is not None and order["delivered_at"] is None
    [item] = order["items"]
    assert (item["product_name"], item["unit_price"], item["quantity"], item["line_total"]) == (
        "Zyxtest Kettle", 19.99, 2, 39.98
    )
    assert stock_of(client, product) == 5
    assert client.get(f"/api/orders/{order['id']}").json() == order


def test_successful_upi_payment(client, shopper, product):
    order = client.post("/api/orders", json=order_body(product, method="upi")).json()
    assert (order["payment_method"], order["payment_status"]) == ("upi", "succeeded")
    assert order["payment_ref"].startswith("PAY-")


def test_failed_card_payment_creates_no_order(client, connection, shopper, supabase, product):
    response = client.post("/api/orders", json=order_body(product, method="card", simulate="failure"))
    assert response.status_code == 402
    assert "simulated" in response.json()["detail"]
    assert stock_of(client, product) == 7
    user_id = supabase.ids[shopper]
    assert connection.execute("select count(*) as n from orders where user_id = %s", [user_id]).fetchone()["n"] == 0
    payment = connection.execute("select status, order_id from payments where user_id = %s", [user_id]).fetchone()
    assert payment == {"status": "failed", "order_id": None}


def test_cash_on_delivery_ignores_the_failure_switch(client, shopper, product):
    response = client.post("/api/orders", json=order_body(product, method="cod", simulate="failure"))
    assert response.status_code == 201


def test_browser_cannot_set_prices(client, shopper, product):
    # A total lower than the real one is refused and nothing is charged.
    cheap = order_body(product, total="1.00")
    cheap["items"][0]["unit_price"] = 0.01  # Extra fields are ignored.
    response = client.post("/api/orders", json=cheap)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "price_changed"
    assert stock_of(client, product) == 7


def test_price_change_after_quote_is_caught(client, admin, shopper, product):
    body = order_body(product)  # Expects ₹19.99 + delivery.
    client.put(f"/api/products/{product['id']}", json=body_of(product, price=25), headers=admin)
    response = client.post("/api/orders", json=body)
    assert response.json()["detail"]["code"] == "price_changed"


def test_stock_is_checked_before_ordering(client, admin, shopper, product):
    response = client.post("/api/orders", json=order_body(product, quantity=8))
    assert response.status_code == 409
    detail = response.json()["detail"]
    assert detail["code"] == "stock_changed"
    assert detail["problems"][0]["available"] == 7
    client.put(f"/api/products/{product['id']}", json=body_of(product, stock=0), headers=admin)
    response = client.post("/api/orders", json=order_body(product))
    assert response.json()["detail"]["problems"][0]["reason"] == "out_of_stock"


def test_last_items_can_be_bought_exactly_once(client, shopper, product):
    assert client.post("/api/orders", json=order_body(product, quantity=7)).status_code == 201
    assert stock_of(client, product) == 0
    assert client.post("/api/orders", json=order_body(product, quantity=1)).status_code == 409


def test_repeated_request_returns_the_same_order(client, shopper, product):
    body = order_body(product, quantity=2)
    first = client.post("/api/orders", json=body)
    second = client.post("/api/orders", json=body)
    assert (first.status_code, second.status_code) == (201, 200)
    assert first.json() == second.json()
    assert stock_of(client, product) == 5  # Taken once.


def test_database_refuses_duplicate_keys(client, connection, shopper, supabase, product):
    body = order_body(product)
    client.post("/api/orders", json=body)
    with pytest.raises(Exception, match="unique"):
        with connection.transaction():
            connection.execute(
                "insert into orders (order_ref, user_id, idempotency_key, payment_method,"
                " customer_name, email, phone, address_line1, city, state, postal_code,"
                " subtotal, total) values ('ORD-DUP', %s, %s, 'cod', 'x', 'x@y.z',"
                " '9876543210', 'x', 'x', 'x', '411001', 0, 0)",
                [supabase.ids[shopper], body["idempotency_key"]],
            )


def test_order_keeps_purchase_price_and_policy(client, admin, shopper, product):
    order = client.post("/api/orders", json=order_body(product)).json()
    changed = body_of(product, price=99, return_window_days=30, return_policy="New policy")
    client.put(f"/api/products/{product['id']}", json=changed | {"stock": 7}, headers=admin)
    item = client.get(f"/api/orders/{order['id']}").json()["items"][0]
    assert (item["unit_price"], item["return_window_days"], item["return_policy"]) == (19.99, 7, "")


def test_customers_only_see_their_own_orders(client, supabase, shopper, product):
    order = client.post("/api/orders", json=order_body(product)).json()
    supabase.add("zyx-other@test.invalid")
    login(client, "zyx-other@test.invalid")
    assert client.get(f"/api/orders/{order['id']}").status_code == 404
    assert client.get(f"/api/orders/{uuid.uuid4()}").status_code == 404  # Same answer.


def test_delivery_details_are_validated(client, shopper, product):
    for bad in ({"state": "Atlantis"}, {"postal_code": "011001"}, {"phone": "12345"},
                {"customer_name": " "}, {"email": "nope"}):
        body = order_body(product, delivery=DELIVERY | bad)
        assert client.post("/api/orders", json=body).status_code == 422, bad
    body = order_body(product, payment={"method": "netbanking"})
    assert client.post("/api/orders", json=body).status_code == 422


def test_address_can_be_saved_for_next_time(client, shopper, product):
    assert client.get("/api/checkout/address").json() is None
    client.post("/api/orders", json=order_body(product, save_address=True))
    saved = client.get("/api/checkout/address").json()
    assert (saved["line1"], saved["phone"], saved["state"]) == ("12 MG Road", "9876543210", "Maharashtra")
    client.post("/api/orders", json=order_body(product, save_address=True, delivery=DELIVERY | {"city": "Mumbai"}))
    assert client.get("/api/checkout/address").json()["city"] == "Mumbai"  # Updated, not duplicated.


def test_checkout_attempts_are_rate_limited(client, shopper, product):
    for _ in range(10):
        client.post("/api/orders", json=order_body(product, method="card", simulate="failure"))
    assert client.post("/api/orders", json=order_body(product)).status_code == 429
