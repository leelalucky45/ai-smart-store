import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.rows import dict_row

from app import embeddings, supabase_auth
from app.config import settings
from app.database import get_db
from app.main import app
from app.routers import auth as auth_routes
from tests.helpers import FakeSupabase

ADMIN_KEY = "test-admin-key"


@pytest.fixture(scope="session")
def connection():
    if not settings.database_url:
        pytest.skip("DATABASE_URL is not set")
    with psycopg.connect(settings.database_url, row_factory=dict_row) as conn:
        yield conn


class FakeModel:
    """Stands in for the embedding model: texts about tea point one way, all others another way."""

    def __init__(self):
        self.calls = []
        self.fails = False

    def embed(self, texts):
        if self.fails:
            raise embeddings.EmbeddingError("no model")
        self.calls.append(texts)
        return [self.vector("kettle" in t.lower() or "tea" in t.lower()) for t in texts]

    def vector(self, about_tea):
        # Two opposite-looking sign patterns: exactly unrelated to each other, and
        # spread over every dimension so they stay far from the real products'
        # embeddings (a single dimension can line up with a real product).
        size = 384
        scale = size**-0.5
        if about_tea:
            values = [scale if i % 2 == 0 else -scale for i in range(size)]
        else:
            values = [scale if i // 2 % 2 == 0 else -scale for i in range(size)]
        return str(values)


@pytest.fixture
def fake_model(monkeypatch):
    fake = FakeModel()
    monkeypatch.setattr(embeddings, "embed", fake.embed)
    return fake


@pytest.fixture
def client(connection, monkeypatch, fake_model):
    """API client whose database changes are all undone when the test ends."""
    monkeypatch.setattr(settings, "admin_api_key", ADMIN_KEY)

    def get_test_db():
        with connection.transaction():
            yield connection

    with connection.transaction(force_rollback=True):
        app.dependency_overrides[get_db] = get_test_db
        # https: the session cookies are Secure, so they are never sent over http.
        yield TestClient(app, base_url="https://testserver")
        app.dependency_overrides.clear()


@pytest.fixture
def admin():
    return {"X-Admin-Key": ADMIN_KEY}


@pytest.fixture
def category(client):
    return client.get("/api/categories").json()[0]


@pytest.fixture
def product(client, admin, category):
    """A temporary product for tests to read, change or delete."""
    body = {
        "name": "Zyxtest Kettle",
        "description": "Boils 100% of the water",
        "price": 19.99,
        "category_id": category["id"],
        "image_url": "https://example.com/kettle.jpg",
        "stock": 7,
    }
    response = client.post("/api/products", json=body, headers=admin)
    assert response.status_code == 201, response.text
    return response.json()


@pytest.fixture
def supabase(client, connection, monkeypatch):
    fake = FakeSupabase(connection)
    for name in ("sign_in", "get_user", "refresh", "sign_out", "create_user"):
        monkeypatch.setattr(supabase_auth, name, getattr(fake, name))
    for limiter in (auth_routes.login_attempts, auth_routes.login_attempts_by_address,
                    auth_routes.registrations, auth_routes.registrations_by_address):
        limiter.reset()
    return fake


@pytest.fixture
def customer(supabase):
    supabase.add("zyx-customer@test.invalid")
    return "zyx-customer@test.invalid"


@pytest.fixture
def admin_account(supabase):
    supabase.add("zyx-admin@test.invalid", role="admin")
    return "zyx-admin@test.invalid"
