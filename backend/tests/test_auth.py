"""Sign-in, registration, sessions and roles. Supabase Auth is replaced by a fake."""

import itertools
import uuid

import pytest

from app import supabase_auth
from app.config import settings
from app.routers import auth as auth_routes
from app.supabase_auth import AuthError, AuthUser, Session
from tests.test_products import body_of

PASSWORD = "Secret123"


class FakeSupabase:
    """Stands in for Supabase Auth. Accounts are real rows in auth.users, so the
    profile trigger runs, but everything is undone when the test ends."""

    def __init__(self, connection):
        self.connection = connection
        self.passwords = {}  # email -> password
        self.ids = {}  # email -> user id
        self.access = {}  # access token -> AuthUser
        self.refresh_tokens = {}  # refresh token -> AuthUser
        self.signed_out = []
        self.counter = itertools.count()
        self.down = False

    def add(self, email, password=PASSWORD, role="customer", name="Zyx Tester"):
        user_id = str(uuid.uuid4())
        self.connection.execute(
            "insert into auth.users (id, email, raw_user_meta_data)"
            " values (%s, %s, jsonb_build_object('full_name', %s::text))",
            [user_id, email, name],
        )
        self.connection.execute("update profiles set role = %s where id = %s", [role, user_id])
        self.passwords[email] = password
        self.ids[email] = user_id
        return user_id

    def session_for(self, email):
        user = AuthUser(id=self.ids[email], email=email)
        n = next(self.counter)
        session = Session(f"access-{n}", f"refresh-{n}", 3600, user.id, email)
        self.access[session.access_token] = user
        self.refresh_tokens[session.refresh_token] = user
        return session

    def check_up(self):
        if self.down:
            raise AuthError(503, "Sign-in is unavailable. Please try again shortly.")

    def sign_in(self, email, password):
        self.check_up()
        if self.passwords.get(email) != password:
            raise AuthError(401, "Incorrect email or password")
        return self.session_for(email)

    def get_user(self, token):
        self.check_up()
        if token not in self.access:
            raise AuthError(401, "Your session has expired. Please sign in again.")
        return self.access[token]

    def refresh(self, token):
        self.check_up()
        user = self.refresh_tokens.pop(token, None)  # Each refresh token works once.
        if user is None:
            raise AuthError(401, "Your session has expired. Please sign in again.")
        return self.session_for(user.email)

    def sign_out(self, token):
        self.signed_out.append(token)
        self.access.pop(token, None)

    def create_user(self, email, password, full_name):
        self.check_up()
        if email in self.passwords:
            raise AuthError(409, "An account with this email already exists")
        return self.add(email, password, name=full_name)


@pytest.fixture
def supabase(client, connection, monkeypatch):
    fake = FakeSupabase(connection)
    for name in ("sign_in", "get_user", "refresh", "sign_out", "create_user"):
        monkeypatch.setattr(supabase_auth, name, getattr(fake, name))
    auth_routes.login_attempts.reset()
    auth_routes.registrations.reset()
    return fake


@pytest.fixture
def customer(supabase):
    supabase.add("zyx-customer@test.invalid")
    return "zyx-customer@test.invalid"


@pytest.fixture
def admin_account(supabase):
    supabase.add("zyx-admin@test.invalid", role="admin")
    return "zyx-admin@test.invalid"


def login(client, email, password=PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def test_login_sets_httponly_cookies_and_returns_the_profile(client, customer):
    response = login(client, customer)
    assert response.status_code == 200
    assert response.json()["email"] == customer
    assert response.json()["role"] == "customer"
    cookies = response.headers.get_list("set-cookie")
    assert len(cookies) == 2
    for cookie in cookies:
        assert all(flag in cookie for flag in ("HttpOnly", "Secure", "SameSite=lax", "Path=/api"))
    assert client.get("/api/auth/me").json()["email"] == customer


def test_email_is_matched_in_any_case(client, customer):
    assert login(client, "  ZYX-Customer@TEST.invalid ").status_code == 200


def test_wrong_password_and_unknown_email_get_the_same_answer(client, customer):
    wrong = login(client, customer, "Wrong123")
    unknown = login(client, "nobody@test.invalid")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {"detail": "Incorrect email or password"}
    assert "set-cookie" not in wrong.headers


def test_password_guessing_is_rate_limited(client, customer):
    for _ in range(10):
        assert login(client, customer, "Wrong123").status_code == 401
    assert login(client, customer).status_code == 429  # Even the right password.
    assert login(client, "other@test.invalid").status_code == 401  # Other accounts unaffected.


def test_session_is_null_when_signed_out(client, customer):
    assert client.get("/api/auth/session").json() is None
    login(client, customer)
    assert client.get("/api/auth/session").json()["email"] == customer


def test_signed_out_requests_are_refused(client, supabase):
    assert client.get("/api/auth/me").status_code == 401
    assert client.patch("/api/auth/me", json={"full_name": "X"}).status_code == 401


def test_register_creates_a_signed_in_customer(client, supabase):
    body = {
        "full_name": "Zyx New",
        "email": "Zyx-New@Test.invalid",
        "password": PASSWORD,
        "phone": "+91 98765-43210",
        "role": "admin",  # Ignored: nobody can choose their own role.
    }
    response = client.post("/api/auth/register", json=body)
    assert response.status_code == 201, response.text
    user = response.json()
    assert user | {"id": None} == {
        "id": None,
        "email": "zyx-new@test.invalid",
        "full_name": "Zyx New",
        "phone": "9876543210",
        "role": "customer",
    }
    assert client.get("/api/auth/me").json() == user


def test_register_rejects_taken_emails_and_bad_input(client, customer):
    ok = {"full_name": "Zyx", "email": "zyx2@test.invalid", "password": PASSWORD}
    taken = client.post("/api/auth/register", json=ok | {"email": customer})
    assert taken.status_code == 409
    for bad in (
        {"password": "short1"},
        {"password": "lettersonly"},
        {"password": "12345678"},
        {"email": "not-an-email"},
        {"full_name": "  "},
        {"phone": "12345"},
        {"phone": "5876543210"},  # Indian mobile numbers start with 6-9.
    ):
        assert client.post("/api/auth/register", json=ok | bad).status_code == 422, bad


def test_registration_is_capped(client, supabase):
    for n in range(30):
        body = {"full_name": "Zyx", "email": f"zyx{n}@test.invalid", "password": PASSWORD}
        assert client.post("/api/auth/register", json=body).status_code == 201
    body = {"full_name": "Zyx", "email": "zyx-late@test.invalid", "password": PASSWORD}
    assert client.post("/api/auth/register", json=body).status_code == 429


def test_update_profile(client, customer):
    login(client, customer)
    response = client.patch("/api/auth/me", json={"full_name": " Zyx Renamed ", "phone": None})
    assert response.status_code == 200
    assert response.json()["full_name"] == "Zyx Renamed"
    assert client.get("/api/auth/me").json()["full_name"] == "Zyx Renamed"
    bad = client.patch("/api/auth/me", json={"full_name": "Zyx", "phone": "123"})
    assert bad.status_code == 422


def test_logout_ends_the_session(client, supabase, customer):
    login(client, customer)
    token = client.cookies.get("sb_access")
    response = client.post("/api/auth/logout")
    assert response.status_code == 204
    assert supabase.signed_out == [token]
    assert all("Max-Age=0" in c for c in response.headers.get_list("set-cookie"))
    assert client.get("/api/auth/me").status_code == 401
    assert client.post("/api/auth/logout").status_code == 204  # Harmless when signed out.


def test_expired_access_token_is_renewed(client, supabase, customer):
    login(client, customer)
    supabase.access.clear()  # Every access token has expired.
    response = client.get("/api/auth/me")
    assert response.status_code == 200
    assert len(response.headers.get_list("set-cookie")) == 2  # New tokens.
    assert client.get("/api/auth/me").status_code == 200


def test_fully_expired_session_signs_out_quietly(client, supabase, customer):
    login(client, customer)
    supabase.access.clear()
    supabase.refresh_tokens.clear()
    response = client.get("/api/auth/me")
    assert response.status_code == 401
    assert all("Max-Age=0" in c for c in response.headers.get_list("set-cookie"))


def test_bearer_tokens_work_and_forged_ones_dont(client, supabase, customer):
    token = supabase.sign_in(customer, PASSWORD).access_token
    assert client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    forged = {"Authorization": "Bearer eyJhbGciOiJub25lIn0.eyJyb2xlIjoiYWRtaW4ifQ."}
    assert client.get("/api/auth/me", headers=forged).status_code == 401


def test_supabase_outage_gives_a_clear_error(client, supabase, customer):
    supabase.down = True
    response = login(client, customer)
    assert response.status_code == 503
    assert "unavailable" in response.json()["detail"]


def test_customers_cannot_use_admin_routes(client, customer, product):
    login(client, customer)
    assert client.get("/api/admin/check").status_code == 403
    body = body_of(product, name="Zyxtest Hacked")
    assert client.post("/api/products", json=body).status_code == 403
    assert client.put(f"/api/products/{product['id']}", json=body).status_code == 403
    assert client.delete(f"/api/products/{product['id']}").status_code == 403


def test_admin_accounts_can_manage_products(client, admin_account, product):
    login(client, admin_account)
    assert client.get("/api/admin/check").status_code == 204
    body = body_of(product, name="Zyxtest Admin Made")
    assert client.post("/api/products", json=body).status_code == 201
    assert client.delete(f"/api/products/{product['id']}").status_code == 204


def test_role_comes_from_the_database_not_the_session(client, connection, supabase, customer):
    login(client, customer)
    assert client.get("/api/admin/check").status_code == 403
    connection.execute("update profiles set role = 'admin' where id = %s", [supabase.ids[customer]])
    assert client.get("/api/admin/check").status_code == 204


def test_demo_admin_is_refused_unless_enabled(client, supabase, monkeypatch):
    # A stand-in address, because the real demo admin may already exist.
    monkeypatch.setattr(settings, "demo_admin_email", "Zyx-Demo-Admin@test.invalid")
    supabase.add("zyx-demo-admin@test.invalid", role="admin")
    monkeypatch.setattr(settings, "demo_admin_enabled", False)
    response = login(client, "zyx-demo-admin@test.invalid")
    assert response.status_code == 403
    assert "set-cookie" not in response.headers
    # A session made while it was allowed stops working too.
    monkeypatch.setattr(settings, "demo_admin_enabled", True)
    assert login(client, "zyx-demo-admin@test.invalid").status_code == 200
    monkeypatch.setattr(settings, "demo_admin_enabled", False)
    assert client.get("/api/auth/me").status_code == 403
