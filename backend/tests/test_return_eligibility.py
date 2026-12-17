"""Return eligibility through the API, against real orders (spec tests 9-12, 17, 18).

The rules themselves are covered quickly in test_return_rules.py; these tests check
the database side: ownership, delivery dates, policy snapshots and open requests.
"""

import uuid

import pytest

from tests.helpers import login
from tests.test_order_tracking import DELIVERY_STEPS, move
from tests.test_orders import order_body, shopper  # noqa: F401 (shopper is a fixture)


@pytest.fixture
def delivered(client, admin, shopper, product):  # noqa: F811
    order = client.post("/api/orders", json=order_body(product, quantity=2)).json()
    for step in DELIVERY_STEPS:
        assert move(client, admin, order, step).status_code == 200
    return client.get(f"/api/orders/{order['id']}").json()


def eligibility(client, order):
    response = client.get(f"/api/orders/{order['id']}/return-eligibility")
    assert response.status_code == 200, response.text
    [item] = response.json()["items"]
    return item


def check(client, order, **choice):
    body = {"order_item_id": order["items"][0]["id"]} | choice
    return client.post("/api/returns/check", json=body)


def test_delivered_order_can_be_returned_within_its_window(client, delivered):
    item = eligibility(client, delivered)
    assert item["eligible"] and item["problems"] == []
    assert (item["returnable_quantity"], item["days_left"], item["return_window_days"]) == (2, 7, 7)
    assert item["delivered_at"] == delivered["delivered_at"]
    assert item["allowed_resolutions"] == ["refund", "replacement"]

    result = check(client, delivered, quantity=2, reason="size_fit", resolution="refund").json()
    assert result["eligible"] and result["refund_amount"] == 39.98


def test_window_closes_counted_from_delivery(client, connection, delivered):
    connection.execute(
        "update orders set delivered_at = now() - interval '8 days' where id = %s", [delivered["id"]]
    )
    item = eligibility(client, delivered)
    assert not item["eligible"] and item["problems"][0]["code"] == "window_closed"
    assert item["summary"].startswith("The 7-day return window for this item closed on")


def test_undelivered_order_is_not_returnable_yet(client, shopper, product):  # noqa: F811
    order = client.post("/api/orders", json=order_body(product)).json()
    item = eligibility(client, order)
    assert item["problems"] == [{
        "code": "not_delivered",
        "message": "This order hasn't been delivered yet. Returns open once it is delivered.",
    }]


def test_policy_is_the_one_from_when_the_order_was_placed(client, connection, admin, shopper, product):  # noqa: F811
    order = client.post("/api/orders", json=order_body(product)).json()
    # The admin makes the product non-returnable after the order was placed.
    connection.execute(
        "update products set return_eligibility = 'non_returnable', allowed_resolutions = '{}'"
        " where id = %s",
        [product["id"]],
    )
    for step in DELIVERY_STEPS:
        move(client, admin, order, step)
    item = eligibility(client, order)
    assert item["eligible"] and item["return_eligibility"] == "returnable"


def test_non_returnable_product(client, connection, admin, shopper, product):  # noqa: F811
    connection.execute(
        "update products set return_eligibility = 'non_returnable', allowed_resolutions = '{}'"
        " where id = %s",
        [product["id"]],
    )
    order = client.post("/api/orders", json=order_body(product)).json()
    for step in DELIVERY_STEPS:
        move(client, admin, order, step)
    assert eligibility(client, order)["problems"][0]["code"] == "non_returnable"


def test_open_return_request_blocks_a_second_one(client, connection, delivered):
    item = delivered["items"][0]
    request_id = connection.execute(
        """
        insert into return_requests (return_ref, order_id, user_id, reason, resolution)
        select 'RET-ZYXTEST', id, user_id, 'size_fit', 'refund' from orders where id = %s
        returning id
        """,
        [delivered["id"]],
    ).fetchone()["id"]
    connection.execute(
        "insert into return_items (return_request_id, order_item_id, quantity, unit_price)"
        " values (%s, %s, 2, %s)",
        [request_id, item["id"], item["unit_price"]],
    )
    result = eligibility(client, delivered)
    assert result["problems"][0]["code"] == "return_in_progress" and "RET-ZYXTEST" in result["summary"]

    # Once it is rejected, the items can be asked about again.
    connection.execute(
        "update return_requests set status = 'rejected', rejection_reason = 'Used' where id = %s",
        [request_id],
    )
    assert eligibility(client, delivered)["eligible"]

    # Once refunded, they are gone for good.
    connection.execute("update return_requests set status = 'refunded' where id = %s", [request_id])
    assert eligibility(client, delivered)["problems"][0]["code"] == "already_returned"


def test_check_explains_what_is_wrong_with_a_request(client, delivered):
    damaged = check(client, delivered, quantity=1, reason="damaged", evidence_count=0).json()
    assert not damaged["eligible"] and damaged["problems"][0]["code"] == "evidence_required"

    too_many = check(client, delivered, quantity=3).json()
    assert too_many["problems"][0]["message"] == "You can return between 1 and 2 of this item."


def test_other_customers_orders_look_missing(client, supabase, delivered):
    supabase.add("zyx-other@test.invalid")
    login(client, "zyx-other@test.invalid")
    assert client.get(f"/api/orders/{delivered['id']}/return-eligibility").status_code == 404
    assert check(client, delivered).status_code == 404


def test_signed_out_visitors_cannot_check(client, supabase):
    assert client.get(f"/api/orders/{uuid.uuid4()}/return-eligibility").status_code == 401
    assert client.post("/api/returns/check", json={"order_item_id": str(uuid.uuid4())}).status_code == 401


def test_policy_overview_lists_reasons_and_categories(client):
    policy = client.get("/api/returns/policy").json()
    damaged = next(r for r in policy["reasons"] if r["code"] == "damaged")
    assert damaged == damaged | {"evidence_required": True, "defects_only_allowed": True}
    assert (policy["max_images"], policy["max_image_mb"]) == (3, 5)
    assert any(rule["return_window_days"] == 15 for rule in policy["categories"])
