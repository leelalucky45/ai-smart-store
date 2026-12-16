from app.config import settings
from tests.test_products import body_of


def test_check_admin_key(client, admin, monkeypatch):
    assert client.get("/api/admin/check", headers=admin).status_code == 204
    assert client.get("/api/admin/check").status_code == 401
    wrong = {"X-Admin-Key": "wrong"}
    assert client.get("/api/admin/check", headers=wrong).status_code == 401
    monkeypatch.setattr(settings, "admin_api_key", "")
    assert client.get("/api/admin/check", headers=admin).status_code == 503


def test_demo_key_can_sign_in_but_not_change_anything(client, admin, product, monkeypatch):
    monkeypatch.setattr(settings, "demo_admin_key", "demo")
    demo = {"X-Admin-Key": "demo"}
    url = f"/api/products/{product['id']}"
    body = body_of(product, name="Changed")
    assert client.get("/api/admin/check", headers=demo).status_code == 204
    assert client.post("/api/products", json=body, headers=demo).status_code == 403
    assert client.put(url, json=body, headers=demo).status_code == 403
    assert client.delete(url, headers=demo).status_code == 403
    assert client.get(url).json() == product
    assert client.delete(url, headers=admin).status_code == 204


def test_demo_key_is_off_by_default(client, monkeypatch):
    monkeypatch.setattr(settings, "demo_admin_key", "")
    for key in ("", "demo"):
        headers = {"X-Admin-Key": key}
        assert client.get("/api/admin/check", headers=headers).status_code == 401
