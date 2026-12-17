"""Apply the SQL files in db/migrations that haven't been applied yet, in name order.

Run from the backend folder:
    .venv/bin/python -m scripts.migrate            # apply
    .venv/bin/python -m scripts.migrate --dry-run  # try them, then undo everything

Each file runs in its own transaction and is recorded in schema_migrations, so a
failed file changes nothing and a finished one never runs twice.
"""

import argparse
import sys

import psycopg

from app.config import BACKEND_DIR, settings

MIGRATIONS_DIR = BACKEND_DIR / "db" / "migrations"


def apply_migrations(conn: psycopg.Connection, dry_run: bool = False) -> list[str]:
    """Apply pending migrations on an open connection. Returns the files applied."""
    conn.execute(
        """
        create table if not exists schema_migrations (
            version text primary key,
            applied_at timestamptz not null default now()
        )
        """
    )
    conn.execute("alter table schema_migrations enable row level security")
    if not dry_run:
        conn.commit()
    done = {row[0] for row in conn.execute("select version from schema_migrations")}

    applied = []
    for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
        if path.name in done:
            continue
        with conn.transaction():
            conn.execute(path.read_text())
            conn.execute("insert into schema_migrations (version) values (%s)", [path.name])
        if not dry_run:
            conn.commit()
        applied.append(path.name)
        print(f"Applied {path.name}")
    if dry_run:
        conn.rollback()
        print("Dry run: everything was undone")
    return applied


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true", help="undo the changes at the end")
    args = parser.parse_args()
    if not settings.database_url:
        sys.exit("DATABASE_URL is not set. Add it to backend/.env first.")

    try:
        with psycopg.connect(settings.database_url, connect_timeout=10) as conn:
            applied = apply_migrations(conn, dry_run=args.dry_run)
    except UnicodeDecodeError:
        sys.exit("DATABASE_URL is not valid. Write any % in the password as %25.")
    except psycopg.Error as error:
        sys.exit(f"Migration failed, nothing from the failing file was saved: {error}")
    if not applied:
        print("Database is up to date")


if __name__ == "__main__":
    main()
