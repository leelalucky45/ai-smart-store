"""Order history, tracking and admin status updates (spec test 8)."""

import uuid

import pytest

from app.config import settings
from tests.helpers import login
from tests.test_orders import order_body, shopper, stock_of  # noqa: F401 (shopper is a fixture)

DELIVERY_STEPS = ["confirmed", "shipped", "out_for_delivery", "delivered"]


@pytest.fixture
def order(client, shopper, product):  # noqa: F811
    response = client.post("/api/orders", json=order_body(product, quantity=2))
    assert response.status_code == 201, response.text
    return response.json()


def move(client, headers, order, status, note=""):
    return client.post(
        f"/api/admin/orders/{order['id']}/status", json={"status": status, "note": note}, headers=headers
    )


def test_my_orders_lists_only_my_orders_newest_first(client, connection, supabase, shopper, product):  # noqa: F811
    first = client.post("/api/orders", json=order_body(product)).json()
    # A test runs in one transaction, where now() never moves on, so age it by hand.
    connection.execute(
        "update orders set created_at = created_at - interval '1 day' where id = %s", [first["id"]]
    )
    second = client.post("/api/orders", json=order_body(product, quantity=2)).json()
    listed = client.get("/api/orders").json()
    assert [o["id"] for o in listed] == [second["id"], first["id"]]
    assert listed[0]["items"] == [
        {"product_name": "Zyxtest Kettle", "product_image_url": product["image_url"], "quantity": 2}
    ]
    assert (listed[0]["status"], listed[0]["payment_status"], listed[0]["total"]) == (
        "placed", "pending", second["total"]
    )

    supabase.add("zyx-other@test.invalid")
    login(client, "zyx-other@test.invalid")
    assert client.get("/api/orders").json() == []


def test_my_orders_needs_sign_in(client, supabase):
    assert client.get("/api/orders").status_code == 401


def test_new_order_starts_its_tracking_history(client, order):
    [event] = order["history"]
    assert (event["from_status"], event["to_status"]) == (None, "placed")


def test_admin_delivers_an_order_step_by_step(client, admin, order):
    for step in DELIVERY_STEPS:
        response = move(client, admin, order, step, note=f"Now {step}")
        assert response.status_code == 200, response.text
    delivered = response.json()
    assert delivered["status"] == "delivered" and delivered["next_statuses"] == []
    assert delivered["delivered_at"] is not None
    assert delivered["payment_status"] == "succeeded"  # Cash collected at the door.

    # The customer sees the same timeline, admin notes included.
    mine = client.get(f"/api/orders/{order['id']}").json()
    assert [e["to_status"] for e in mine["history"]] == ["placed", *DELIVERY_STEPS]
    assert mine["history"][-1] == mine["history"][-1] | {"from_status": "out_for_delivery", "note": "Now delivered"}
    assert mine["delivered_at"] == delivered["delivered_at"]


@pytest.mark.parametrize("path, status", [
    ([], "shipped"),  # Skipping a step.
    ([], "delivered"),
    ([], "placed"),  # Staying put.
    (["confirmed", "shipped"], "cancelled"),  # Too late to cancel.
    (DELIVERY_STEPS, "cancelled"),  # Delivered is final.
])
def test_invalid_status_changes_are_refused(client, admin, order, path, status):
    for step in path:
        assert move(client, admin, order, step).status_code == 200
    response = move(client, admin, order, status)
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "invalid_transition"
    assert len(client.get(f"/api/orders/{order['id']}").json()["history"]) == 1 + len(path)


def test_cancelling_puts_stock_back_and_refunds_online_payment(client, admin, shopper, product):  # noqa: F811
    paid = client.post("/api/orders", json=order_body(product, quantity=3, method="card")).json()
    cod = client.post("/api/orders", json=order_body(product, quantity=1)).json()
    assert stock_of(client, product) == 3

    cancelled = move(client, admin, paid, "cancelled", note="Out of delivery area").json()
    assert (cancelled["status"], cancelled["payment_status"]) == ("cancelled", "refunded")
    assert cancelled["cancelled_at"] is not None and cancelled["delivered_at"] is None
    assert stock_of(client, product) == 6

    assert move(client, admin, cod, "confirmed").status_code == 200
    cancelled = move(client, admin, cod, "cancelled").json()
    assert cancelled["payment_status"] == "failed"  # Nothing to collect.
    assert stock_of(client, product) == 7


def test_admin_lists_filters_and_searches_orders(client, admin, order):
    found = client.get("/api/admin/orders", params={"search": order["order_ref"]}, headers=admin).json()
    assert found["total"] == 1
    assert (found["orders"][0]["id"], found["orders"][0]["email"]) == (order["id"], "zyx-customer@test.invalid")

    by_status = {"search": order["order_ref"], "status": "shipped"}
    assert client.get("/api/admin/orders", params=by_status, headers=admin).json()["total"] == 0

    # Wildcards in the search box are matched literally.
    assert client.get("/api/admin/orders", params={"search": "%"}, headers=admin).json()["total"] == 0

    detail = client.get(f"/api/admin/orders/{order['id']}", headers=admin).json()
    assert detail["next_statuses"] == ["confirmed", "cancelled"]
    assert detail["phone"] == "9876543210"


def test_customers_cannot_use_admin_order_routes(client, order):
    assert client.get("/api/admin/orders").status_code == 403
    assert client.get(f"/api/admin/orders/{order['id']}").status_code == 403
    assert move(client, {}, order, "confirmed").status_code == 403
    assert client.get(f"/api/orders/{order['id']}").json()["status"] == "placed"


def test_signed_out_visitors_cannot_use_admin_order_routes(client, supabase):
    assert client.get("/api/admin/orders").status_code == 401
    response = client.post(f"/api/admin/orders/{uuid.uuid4()}/status", json={"status": "confirmed"})
    assert response.status_code == 401


def test_admin_account_change_is_recorded_against_them(client, connection, supabase, admin_account, order):
    login(client, admin_account)
    assert move(client, {}, order, "confirmed").status_code == 200
    changed_by = connection.execute(
        "select changed_by from order_status_history where order_id = %s and to_status = 'confirmed'",
        [order["id"]],
    ).fetchone()["changed_by"]
    assert str(changed_by) == supabase.ids[admin_account]


def test_demo_key_reads_without_personal_details_and_changes_nothing(client, monkeypatch, order):
    monkeypatch.setattr(settings, "demo_admin_key", "demo")
    demo = {"X-Admin-Key": "demo"}
    listed = client.get("/api/admin/orders", params={"search": order["order_ref"]}, headers=demo).json()
    assert listed["total"] == 1
    assert (listed["orders"][0]["customer_name"], listed["orders"][0]["email"]) == ("Z***", "hidden in demo mode")

    detail = client.get(f"/api/admin/orders/{order['id']}", headers=demo).json()
    assert (detail["phone"], detail["address_line1"], detail["postal_code"]) == (
        "98******10", "Hidden in demo mode", "411***"
    )
    assert move(client, demo, order, "confirmed").status_code == 403
    assert client.get(f"/api/orders/{order['id']}").json()["status"] == "placed"


def test_demo_key_cant_search_by_email_or_name(client, admin, monkeypatch, order):
    # Searching by email would reveal hidden emails one letter at a time.
    monkeypatch.setattr(settings, "demo_admin_key", "demo")
    demo = {"X-Admin-Key": "demo"}
    for term in ("zyx-customer@test.invalid", "Zyx Tester"):
        assert client.get("/api/admin/orders", params={"search": term}, headers=demo).json()["total"] == 0
        assert client.get("/api/admin/orders", params={"search": term}, headers=admin).json()["total"] >= 1


def test_unknown_order_is_not_found(client, admin, supabase):
    missing = {"id": str(uuid.uuid4())}
    assert client.get(f"/api/admin/orders/{missing['id']}", headers=admin).status_code == 404
    assert move(client, admin, missing, "confirmed").status_code == 404


def test_note_length_is_limited(client, admin, order):
    assert move(client, admin, order, "confirmed", note="x" * 501).status_code == 422
