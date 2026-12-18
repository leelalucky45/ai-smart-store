"""Admin return management and simulated refunds (spec tests 19 and 20).

Each decision is an admin's: the tests walk returns through every path an admin can
take, and check the steps that must be refused. Photos use the fake storage.
"""

import uuid
from datetime import date, timedelta

import pytest

from app.config import settings
from tests.helpers import login
from tests.test_orders import shopper  # noqa: F401 (fixture)
from tests.test_return_eligibility import delivered  # noqa: F401 (fixture)
from tests.test_return_requests import DAMAGE_ANSWERS, PNG, SIZE_ANSWERS, fake_storage, upload  # noqa: F401

TODAY = date.today().isoformat()


@pytest.fixture
def item(delivered, fake_storage):  # noqa: F811
    return delivered["items"][0]


def submit(client, item, **changes):
    body = {
        "idempotency_key": str(uuid.uuid4()), "order_item_id": item["id"], "quantity": 2,
        "reason": "size_fit", "answers": SIZE_ANSWERS, "resolution": "refund",
    } | changes
    response = client.post("/api/returns", json=body)
    assert response.status_code == 201, response.text
    return response.json()


def move(client, admin, ret, status, **extra):
    return client.post(
        f"/api/admin/returns/{ret['id']}/status", json={"status": status} | extra, headers=admin
    )


def walk(client, admin, ret, *steps):
    for status in steps:
        extra = {"pickup_date": TODAY} if status == "pickup_scheduled" else {}
        response = move(client, admin, ret, status, **extra)
        assert response.status_code == 200, (status, response.text)
    return response.json()


def test_refund_from_approval_to_completion(client, connection, admin, delivered, item):  # noqa: F811
    ret = submit(client, item)
    detail = client.get(f"/api/admin/returns/{ret['id']}", headers=admin).json()
    assert detail["next_statuses"] == ["approved", "additional_info_required", "rejected"]
    assert detail["customer_name"] == "Zyx Tester" and detail["eligibility"]["eligible"] is True
    assert detail["answers"][0]["answer"] == "UK 9"

    detail = walk(client, admin, ret, "approved", "pickup_scheduled", "item_received")
    # A refund return can't take the replacement path.
    assert detail["next_statuses"] == ["refund_processing"]
    assert move(client, admin, ret, "replacement_processing").status_code == 409

    detail = walk(client, admin, ret, "refund_processing")
    [refund] = detail["refunds"]
    assert (refund["amount"], refund["status"]) == (39.98, "processing")
    detail = walk(client, admin, ret, "refunded")
    assert detail["refunds"][0]["status"] == "completed" and detail["refunds"][0]["completed_at"]
    # Delivery (₹49) isn't refunded, so the cash payment is only partly refunded.
    assert detail["payment_status"] == "partially_refunded"
    detail = walk(client, admin, ret, "completed")
    assert detail["next_statuses"] == []

    statuses = [h["to_status"] for h in detail["history"]]
    assert statuses == ["pending_review", "approved", "pickup_scheduled", "item_received",
                        "refund_processing", "refunded", "completed"]
    assert {h["actor"] for h in detail["history"][1:]} == {"store"}

    # The customer sees the same progress and the refund; the items count as returned.
    mine = client.get(f"/api/returns/{ret['id']}").json()
    assert mine["status"] == "completed" and mine["refunds"][0]["refund_ref"].startswith("RFD-")
    eligibility = client.get(f"/api/orders/{delivered['id']}/return-eligibility").json()
    assert eligibility["items"][0]["problems"][0]["code"] == "already_returned"

    refunds = client.get("/api/admin/refunds", headers=admin).json()["refunds"]
    assert refunds[0]["return_ref"] == ret["return_ref"]
    payments = client.get("/api/admin/payments?status=partially_refunded", headers=admin).json()
    assert payments["payments"][0]["order_ref"] == delivered["order_ref"]


def test_steps_out_of_order_are_refused(client, admin, item):
    ret = submit(client, item)
    for status in ("refunded", "item_received", "completed", "pending_review"):
        response = move(client, admin, ret, status)
        assert response.status_code == 409, status
        assert "can't become" in response.json()["detail"]["message"]
    assert move(client, admin, ret, "rejected").status_code == 422  # A reason is required.
    assert move(client, admin, ret, "approved").status_code == 200
    assert move(client, admin, ret, "approved").status_code == 409  # Twice: already done.


def test_rejection_reason_is_shown_and_frees_the_item(client, admin, delivered, item):  # noqa: F811
    ret = submit(client, item)
    response = move(client, admin, ret, "rejected", rejection_reason="The tags were removed.")
    assert response.status_code == 200
    mine = client.get(f"/api/returns/{ret['id']}").json()
    assert (mine["status"], mine["rejection_reason"]) == ("rejected", "The tags were removed.")
    assert mine["history"][-1]["note"] == "The tags were removed."
    # Rejected is final, and the customer may ask again while the window is open.
    assert move(client, admin, ret, "approved").status_code == 409
    assert client.get(f"/api/orders/{delivered['id']}/return-eligibility").json()["items"][0]["eligible"]


def test_pickup_needs_a_date_from_today(client, admin, item):
    ret = submit(client, item)
    walk(client, admin, ret, "approved")
    assert move(client, admin, ret, "pickup_scheduled").status_code == 422
    yesterday = (date.today() - timedelta(days=2)).isoformat()
    assert move(client, admin, ret, "pickup_scheduled", pickup_date=yesterday).status_code == 422
    later = (date.today() + timedelta(days=3)).isoformat()
    assert move(client, admin, ret, "pickup_scheduled", pickup_date=later).json()["pickup_date"] == later
    # It can be rescheduled.
    assert move(client, admin, ret, "pickup_scheduled", pickup_date=TODAY).json()["pickup_date"] == TODAY


def test_asking_for_more_information(client, admin, item, fake_storage):
    photo = upload(client, item).json()
    ret = submit(client, item, reason="damaged", answers=DAMAGE_ANSWERS, evidence_ids=[photo["id"]])
    # The admin must say what is needed.
    assert move(client, admin, ret, "additional_info_required").status_code == 422
    response = move(client, admin, ret, "additional_info_required", note="Please show the base too.")
    assert response.status_code == 200

    # The customer can upload more photos for the item now, and answer.
    extra = upload(client, item)
    assert extra.status_code == 201, extra.text
    answer = client.post(f"/api/returns/{ret['id']}/respond", json={
        "comments": "Here is the base.", "evidence_ids": [extra.json()["id"]],
    })
    assert answer.status_code == 200, answer.text
    mine = answer.json()
    assert mine["status"] == "pending_review" and len(mine["evidence"]) == 2
    assert (mine["history"][-1]["actor"], mine["history"][-1]["note"]) == (
        "customer", "Here is the base. (1 new photo)",
    )
    # Not waiting any more: no second answer, and no more uploads.
    assert client.post(f"/api/returns/{ret['id']}/respond", json={"comments": "Hi"}).status_code == 409
    assert upload(client, item).status_code == 409


def test_replacement_takes_stock(client, connection, admin, product, item):
    ret = submit(client, item, resolution="replacement")
    assert ret["refund_amount"] == 0
    detail = walk(client, admin, ret, "approved", "pickup_scheduled", "item_received")
    assert detail["next_statuses"] == ["replacement_processing"]
    stock = lambda: connection.execute("select stock from products where id = %s", [product["id"]]).fetchone()["stock"]  # noqa: E731
    before = stock()
    walk(client, admin, ret, "replacement_processing", "replacement_shipped", "completed")
    assert stock() == before - 2


def test_replacement_needs_stock(client, connection, admin, product, item):
    ret = submit(client, item, resolution="replacement")
    walk(client, admin, ret, "approved", "pickup_scheduled", "item_received")
    connection.execute("update products set stock = 1 where id = %s", [product["id"]])
    response = move(client, admin, ret, "replacement_processing")
    assert response.status_code == 409 and "isn't enough stock" in response.json()["detail"]["message"]
    assert client.get(f"/api/admin/returns/{ret['id']}", headers=admin).json()["status"] == "item_received"


def test_admin_account_changes_are_recorded(client, supabase, admin_account, item):
    ret = submit(client, item)
    login(client, admin_account)
    response = client.post(f"/api/admin/returns/{ret['id']}/status", json={"status": "approved", "note": "Looks fine"})
    assert response.status_code == 200
    assert response.json()["history"][-1] | {"actor": "store", "note": "Looks fine"} == response.json()["history"][-1]


def test_customers_cant_use_admin_routes(client, supabase, item):
    ret = submit(client, item)
    assert client.get("/api/admin/returns").status_code == 403
    assert client.post(f"/api/admin/returns/{ret['id']}/status", json={"status": "approved"}).status_code == 403
    assert client.get("/api/admin/refunds").status_code == 403

    supabase.add("zyx-other@test.invalid")
    login(client, "zyx-other@test.invalid")
    assert client.post(f"/api/returns/{ret['id']}/respond", json={"comments": "hi"}).status_code == 404


def test_demo_key_sees_no_personal_details_or_photos(client, admin, item, monkeypatch, fake_storage):
    monkeypatch.setattr(settings, "demo_admin_key", "demo")
    demo = {"X-Admin-Key": "demo"}
    photo = upload(client, item).json()
    ret = submit(client, item, reason="damaged", answers=DAMAGE_ANSWERS, evidence_ids=[photo["id"]])

    listed = client.get("/api/admin/returns", headers=demo).json()["returns"][0]
    assert (listed["customer_name"], listed["email"]) == ("Z***", "hidden in demo mode")
    detail = client.get(f"/api/admin/returns/{ret['id']}", headers=demo).json()
    assert detail["evidence"][0]["url"] is None and detail["phone"].startswith("98******")
    assert move(client, demo, ret, "approved").status_code == 403
    # The real key sees the photo.
    assert client.get(f"/api/admin/returns/{ret['id']}", headers=admin).json()["evidence"][0]["url"]


def test_list_filters_and_counts(client, admin, delivered, item):  # noqa: F811
    ret = submit(client, item, quantity=1)
    second = submit(client, item, quantity=1)
    move(client, admin, second, "approved")

    # The database may hold other returns (demo data), so look at this order only.
    page = client.get(
        f"/api/admin/returns?status=pending_review&search={delivered['order_ref']}", headers=admin
    ).json()
    assert [r["return_ref"] for r in page["returns"]] == [ret["return_ref"]]
    assert page["counts"]["approved"] >= 1 and page["counts"]["pending_review"] >= 1
    found = client.get(f"/api/admin/returns?search={delivered['order_ref']}", headers=admin).json()
    assert found["total"] == 2
    assert client.get("/api/admin/returns?search=%25", headers=admin).status_code == 200


def test_answering_with_a_message_only(client, admin, item):
    ret = submit(client, item)
    move(client, admin, ret, "additional_info_required", note="Which size do you need instead?")
    assert client.post(f"/api/returns/{ret['id']}/respond", json={}).status_code == 422
    response = client.post(f"/api/returns/{ret['id']}/respond", json={"comments": "UK 10 please."})
    assert response.status_code == 200, response.text
    assert response.json()["history"][-1]["note"] == "UK 10 please."
    # The admin can approve after the answer.
    assert move(client, admin, ret, "approved").status_code == 200


def test_demo_key_sees_no_customer_text_and_cant_search_by_email(client, admin, item, monkeypatch, fake_storage):
    monkeypatch.setattr(settings, "demo_admin_key", "demo")
    demo = {"X-Admin-Key": "demo"}
    ret = submit(client, item, comments="Call me on 9876543210, flat 4B")
    move(client, admin, ret, "additional_info_required", note="Which size do you need?")
    client.post(f"/api/returns/{ret['id']}/respond", json={"comments": "UK 10, my number is 9876543210"})

    detail = client.get(f"/api/admin/returns/{ret['id']}", headers=demo).json()
    text = str(detail)
    assert "9876543210" not in text and "flat 4B" not in text
    answers = {a["question"]: a["answer"] for a in detail["answers"]}
    assert "Hidden in demo mode" in answers.values()  # The typed size...
    assert "Too small" in answers.values()  # ...but fixed choices stay.
    # The store's own notes and the first "submitted" step stay readable.
    assert "Which size do you need?" in text and "Submitted by the customer" in text

    assert client.get("/api/admin/returns", params={"search": "zyx-customer@test.invalid"}, headers=demo).json()["total"] == 0
    assert client.get("/api/admin/returns", params={"search": ret["return_ref"]}, headers=demo).json()["total"] == 1
    # The real admin still sees and searches everything.
    assert "flat 4B" in str(client.get(f"/api/admin/returns/{ret['id']}", headers=admin).json())
