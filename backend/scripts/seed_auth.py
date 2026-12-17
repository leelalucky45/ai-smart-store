"""Create the demo accounts, or change an account's role. Safe to run again.

Run from the backend folder:
    .venv/bin/python -m scripts.seed_auth                       # demo accounts
    .venv/bin/python -m scripts.seed_auth --promote you@mail.com  # make an admin
    .venv/bin/python -m scripts.seed_auth --demote you@mail.com   # back to customer

The demo passwords are public development credentials. The server refuses the demo
admin unless DEMO_ADMIN_ENABLED=true, so keep that unset on public deployments, or
promote a real account with a private password instead.
"""

import argparse
import os
import sys

import psycopg

from app import supabase_auth
from app.config import settings
from app.supabase_auth import AuthError

DEMO_ACCOUNTS = [
    {
        "email": "customer@example.com",
        "password": os.environ.get("DEMO_CUSTOMER_PASSWORD", "CustomerDemo@123"),
        "full_name": "Demo Customer",
        "role": "customer",
    },
    {
        "email": settings.demo_admin_email,
        "password": os.environ.get("DEMO_ADMIN_PASSWORD", "AdminDemo@123"),
        "full_name": "Demo Admin",
        "role": "admin",
    },
]


def find_user(conn, email: str):
    return conn.execute(
        "select id from auth.users where lower(email) = lower(%s)", [email]
    ).fetchone()


def ensure_account(conn, account: dict) -> str:
    """Create the account if needed, then make its password, name and role match."""
    found = find_user(conn, account["email"])
    if found:
        user_id = str(found[0])
        supabase_auth.set_password(user_id, account["password"])
        action = "updated"
    else:
        user_id = supabase_auth.create_user(
            account["email"], account["password"], account["full_name"]
        )
        action = "created"
    conn.execute(
        """
        insert into profiles (id, full_name, role) values (%(id)s, %(name)s, %(role)s)
        on conflict (id) do update set full_name = excluded.full_name, role = excluded.role
        """,
        {"id": user_id, "name": account["full_name"], "role": account["role"]},
    )
    conn.commit()
    return action


def set_role(conn, email: str, role: str) -> None:
    found = find_user(conn, email)
    if not found:
        sys.exit(f"No account uses {email}. Register it on the website first.")
    conn.execute(
        "insert into profiles (id, role) values (%s, %s)"
        " on conflict (id) do update set role = excluded.role",
        [found[0], role],
    )
    conn.commit()
    print(f"{email} is now a {role}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--promote", metavar="EMAIL", help="make this account an admin")
    group.add_argument("--demote", metavar="EMAIL", help="make this account a customer")
    args = parser.parse_args()
    if not settings.database_url:
        sys.exit("DATABASE_URL is not set. Add it to backend/.env first.")

    try:
        with psycopg.connect(settings.database_url, connect_timeout=10) as conn:
            if args.promote:
                return set_role(conn, args.promote, "admin")
            if args.demote:
                return set_role(conn, args.demote, "customer")
            for account in DEMO_ACCOUNTS:
                action = ensure_account(conn, account)
                print(f"{action.capitalize()} {account['email']} ({account['role']})")
    except AuthError as error:
        sys.exit(f"Supabase Auth refused: {error.message}")
    except psycopg.Error as error:
        sys.exit(f"Database error: {error}")

    if not settings.demo_admin_enabled:
        print("Note: DEMO_ADMIN_ENABLED is not true, so this server refuses the demo admin.")


if __name__ == "__main__":
    main()
