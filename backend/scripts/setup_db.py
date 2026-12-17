"""Create the tables, load the original sample data and apply all migrations.

Run from the backend folder: .venv/bin/python -m scripts.setup_db
Then add the full catalogue: .venv/bin/python -m scripts.seed_catalogue
"""

import sys

import psycopg

from app.config import BACKEND_DIR, settings
from scripts.migrate import apply_migrations


def main():
    if not settings.database_url:
        sys.exit("DATABASE_URL is not set. Add it to backend/.env first.")

    try:
        # schema.sql and seed.sql run in one transaction: if either fails, nothing
        # is saved. Each migration then runs in a transaction of its own.
        with psycopg.connect(settings.database_url, connect_timeout=10) as conn:
            for filename in ("schema.sql", "seed.sql"):
                conn.execute((BACKEND_DIR / "db" / filename).read_text())
                print(f"Applied {filename}")
            conn.commit()
            apply_migrations(conn)

            categories = conn.execute("select count(*) from categories").fetchone()[0]
            products = conn.execute("select count(*) from products").fetchone()[0]
    except UnicodeDecodeError:
        # Don't show the original error: it can contain part of the password.
        sys.exit("DATABASE_URL is not valid. Write any % in the password as %25.")
    except psycopg.Error as error:
        sys.exit(f"Database setup failed: {error}")

    print(f"Done: {categories} categories, {products} products")


if __name__ == "__main__":
    main()
