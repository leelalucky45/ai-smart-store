from uuid import uuid4

import pytest

from app.config import settings

EDITABLE = [
    "name", "description", "price", "category_id", "image_url", "stock",
    "return_eligibility", "return_window_days", "return_policy", "allowed_resolutions",
]


def body_of(product, **changes):
    return {field: product[field] for field in EDITABLE} | changes


def ids(response):
    assert response.status_code == 200, response.text
    return [item["id"] for item in response.json()]


def test_create_then_read(client, product, category):
    fetched = client.get(f"/api/products/{product['id']}").json()
    assert fetched == product
    assert fetched["price"] == 19.99
    assert fetched["category_name"] == category["name"]
    assert "embedding" not in fetched


def test_search_matches_name_and_description_in_any_case(client, product):
    for text in ("zyxtest", "  ZYXTEST kettle ", "boils 100%"):
        assert product["id"] in ids(client.get("/api/products", params={"search": text}))


def test_search_treats_wildcards_and_sql_as_plain_text(client, product):
    for text in ("zyx%kettle", "zyxtest_kettle", "' or 1=1 --"):
        assert ids(client.get("/api/products", params={"search": text})) == []


def test_filter_by_category(client, product, category):
    items = client.get("/api/products", params={"category_id": category["id"]}).json()
    assert product["id"] in [item["id"] for item in items]
    assert {item["category_id"] for item in items} == {category["id"]}
    assert ids(client.get("/api/products", params={"category_id": str(uuid4())})) == []


def test_update(client, admin, product):
    body = body_of(product, name="Zyxtest Teapot", price=5.5, stock=0, image_url=None)
    response = client.put(f"/api/products/{product['id']}", json=body, headers=admin)
    assert response.status_code == 200
    assert response.json() == product | body


def test_delete(client, admin, product):
    url = f"/api/products/{product['id']}"
    assert client.delete(url, headers=admin).status_code == 204
    assert client.get(url).status_code == 404
    assert client.delete(url, headers=admin).status_code == 404


def test_recommendations(client, admin, product):
    def add(**changes):
        body = body_of(product, **changes)
        return client.post("/api/products", json=body, headers=admin).json()["id"]

    similar = add(name="Zyxtest Teapot")
    sold_out = add(name="Zyxtest Tea Set", stock=0)
    found = ids(client.get(f"/api/products/{product['id']}/recommendations"))
    assert found[0] == similar
    assert len(found) == 4
    assert product["id"] not in found and sold_out not in found


def test_no_recommendations_without_an_embedding(client, admin, product, fake_model):
    fake_model.fails = True
    body = body_of(product, name="Zyxtest Cup")
    new = client.post("/api/products", json=body, headers=admin).json()
    assert ids(client.get(f"/api/products/{new['id']}/recommendations")) == []


def test_unknown_or_malformed_id(client, admin, product):
    missing = f"/api/products/{uuid4()}"
    assert client.get(missing).status_code == 404
    assert client.get(f"{missing}/recommendations").status_code == 404
    assert client.put(missing, json=body_of(product), headers=admin).status_code == 404
    assert client.get("/api/products/not-a-uuid").status_code == 422


@pytest.mark.parametrize(
    "change",
    [
        {"name": "   "},
        {"price": -1},
        {"price": 1.999},
        {"stock": -1},
        {"stock": 1.5},
        {"image_url": "javascript:alert(1)"},
        {"category_id": "nope"},
    ],
)
def test_invalid_input_is_rejected(client, admin, product, change):
    response = client.post("/api/products", json=body_of(product, **change), headers=admin)
    assert response.status_code == 422


def test_unknown_category_is_rejected(client, admin, product):
    body = body_of(product, name="Zyxtest Mug", category_id=str(uuid4()))
    assert client.post("/api/products", json=body, headers=admin).status_code == 400
    response = client.put(f"/api/products/{product['id']}", json=body, headers=admin)
    assert response.status_code == 400


def test_null_character_is_rejected(client):
    assert client.get("/api/products", params={"search": "a\x00b"}).status_code == 400


@pytest.mark.parametrize("headers", [{}, {"X-Admin-Key": ""}, {"X-Admin-Key": "wrong"}])
def test_writes_need_the_admin_key(client, product, headers):
    url = f"/api/products/{product['id']}"
    body = body_of(product)
    assert client.post("/api/products", json=body, headers=headers).status_code == 401
    assert client.put(url, json=body, headers=headers).status_code == 401
    assert client.delete(url, headers=headers).status_code == 401
    assert client.get(url).status_code == 200


def test_writes_are_blocked_when_no_admin_key_is_configured(client, product, monkeypatch):
    # Admin accounts still work without a key, so a key-less request must sign in.
    monkeypatch.setattr(settings, "admin_api_key", "")
    url = f"/api/products/{product['id']}"
    assert client.delete(url, headers={"X-Admin-Key": ""}).status_code == 401
    assert client.delete(url, headers={"X-Admin-Key": "anything"}).status_code == 503


def test_new_products_get_a_default_return_policy(product):
    assert product["return_eligibility"] == "returnable"
    assert product["return_window_days"] == 7
    assert product["allowed_resolutions"] == ["refund", "replacement"]


def test_return_policy_can_be_changed(client, admin, product):
    policy = {
        "return_eligibility": "defects_only",
        "return_window_days": 15,
        "return_policy": "Only damaged items.",
        "allowed_resolutions": ["replacement"],
    }
    url = f"/api/products/{product['id']}"
    assert client.put(url, json=body_of(product, **policy), headers=admin).status_code == 200
    assert client.get(url).json() | policy == client.get(url).json()


@pytest.mark.parametrize(
    "policy",
    [
        {"return_eligibility": "sometimes"},
        {"return_window_days": 91},
        {"return_window_days": -1},
        {"allowed_resolutions": ["store_credit"]},
        {"allowed_resolutions": []},  # Returnable, but nothing to offer.
    ],
)
def test_invalid_return_policy_is_rejected(client, admin, product, policy):
    url = f"/api/products/{product['id']}"
    assert client.put(url, json=body_of(product, **policy), headers=admin).status_code == 422


def test_non_returnable_product_needs_no_resolution(client, admin, product):
    body = body_of(product, return_eligibility="non_returnable", allowed_resolutions=[])
    url = f"/api/products/{product['id']}"
    assert client.put(url, json=body, headers=admin).status_code == 200


def test_duplicate_names_are_rejected(client, admin, product):
    copy = body_of(product, name="ZYXTEST kettle")  # Same name, different case.
    response = client.post("/api/products", json=copy, headers=admin)
    assert response.status_code == 409
    other = client.post("/api/products", json=body_of(product, name="Zyxtest Mug"), headers=admin)
    url = f"/api/products/{other.json()['id']}"
    assert client.put(url, json=copy, headers=admin).status_code == 409
