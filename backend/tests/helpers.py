"""Shared test helpers: a fake Supabase Auth and a sign-in shortcut."""

import itertools
import uuid

from app.supabase_auth import AuthError, AuthUser, Session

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


def login(client, email, password=PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": password})
