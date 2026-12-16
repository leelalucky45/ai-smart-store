from app.config import settings


def test_check_admin_key(client, admin, monkeypatch):
    assert client.get("/api/admin/check", headers=admin).status_code == 204
    assert client.get("/api/admin/check").status_code == 401
    wrong = {"X-Admin-Key": "wrong"}
    assert client.get("/api/admin/check", headers=wrong).status_code == 401
    monkeypatch.setattr(settings, "admin_api_key", "")
    assert client.get("/api/admin/check", headers=admin).status_code == 503
