"""Add the sample catalogue in db/catalogue.json, then embed the new products.

Run from the backend folder: .venv/bin/python -m scripts.seed_catalogue

Safe to run any number of times:
- categories and products are matched by name, so nothing is ever duplicated;
- existing products keep their price, stock and description (admins may have
  changed them); only products still in their old category are moved;
- a category's return policy is only given to products that have none yet;
- only products without an embedding are embedded, so unchanged ones cost nothing.
"""

import json
import sys

import psycopg
from psycopg.rows import tuple_row
from pydantic import ValidationError

from app.config import BACKEND_DIR, settings
from app.embeddings import EmbeddingError
from app.schemas import ProductInput
from scripts.embed_products import embed_missing

CATALOGUE = BACKEND_DIR / "db" / "catalogue.json"
POLICY_FIELDS = (
    "return_eligibility", "return_window_days", "return_policy", "allowed_resolutions"
)
# Products are checked before their category exists, so a stand-in id is used.
CATEGORY_PLACEHOLDER = "00000000-0000-0000-0000-000000000000"


def load_catalogue() -> dict:
    """Read the catalogue and check every product with the admin API's rules."""
    catalogue = json.loads(CATALOGUE.read_text())
    categories = catalogue["categories"]
    names = [product["name"].lower() for product in catalogue["products"]]
    if len(names) != len(set(names)):
        sys.exit("catalogue.json lists the same product name twice")

    for product in catalogue["products"]:
        if product["category"] not in categories:
            sys.exit(f"{product['name']}: unknown category {product['category']}")
        # A product's own policy fields win over its category's.
        policy = {field: categories[product["category"]][field] for field in POLICY_FIELDS}
        fields = {key: value for key, value in product.items() if key != "category"}
        try:
            # The id is only a placeholder: the real category id is looked up later.
            checked = ProductInput(**policy | fields, category_id=CATEGORY_PLACEHOLDER)
        except ValidationError as error:
            sys.exit(f"{product['name']} is not valid:\n{error}")
        product["checked"] = checked
    return catalogue


def seed(conn: psycopg.Connection, catalogue: dict) -> dict:
    """Add categories and products, move products, fill in policies. Returns counts."""
    counts = {}
    for name in catalogue["categories"]:
        conn.execute("insert into categories (name) values (%s) on conflict do nothing", [name])
    category_ids = {
        name: category_id
        for name, category_id in conn.cursor(row_factory=tuple_row).execute(
            "select name, id from categories"
        )
    }

    counts["moved"] = 0
    for move in catalogue["moves"]:
        counts["moved"] += conn.execute(
            """
            update products set category_id = %(to)s
            where lower(name) = lower(%(product)s) and category_id = %(from)s
            """,
            {
                "product": move["product"],
                "from": category_ids[move["from"]],
                "to": category_ids[move["to"]],
            },
        ).rowcount

    counts["added"] = 0
    for product in catalogue["products"]:
        row = product["checked"].model_dump()
        row["category_id"] = category_ids[product["category"]]
        row["image_url"] = str(row["image_url"]) if row["image_url"] else None
        # The unique index on lower(name) turns a repeat into "do nothing".
        counts["added"] += conn.execute(
            """
            insert into products
                (name, description, price, category_id, image_url, stock,
                 return_eligibility, return_window_days, return_policy,
                 allowed_resolutions)
            values (%(name)s, %(description)s, %(price)s, %(category_id)s,
                    %(image_url)s, %(stock)s, %(return_eligibility)s,
                    %(return_window_days)s, %(return_policy)s, %(allowed_resolutions)s)
            on conflict ((lower(name))) do nothing
            """,
            row,
        ).rowcount

    # Products that predate return policies (or were added without one) get their
    # category's policy. A product with a policy text is never overwritten.
    counts["policies"] = 0
    for name, policy in catalogue["categories"].items():
        counts["policies"] += conn.execute(
            """
            update products
            set return_eligibility = %(return_eligibility)s,
                return_window_days = %(return_window_days)s,
                return_policy = %(return_policy)s,
                allowed_resolutions = %(allowed_resolutions)s
            where category_id = %(category_id)s and return_policy = ''
            """,
            {field: policy[field] for field in POLICY_FIELDS}
            | {"category_id": category_ids[name]},
        ).rowcount
    return counts


def main():
    if not settings.database_url:
        sys.exit("DATABASE_URL is not set. Add it to backend/.env first.")
    catalogue = load_catalogue()
    try:
        with psycopg.connect(settings.database_url, connect_timeout=10) as conn:
            with conn.transaction():  # All of the catalogue is saved, or none of it.
                counts = seed(conn, catalogue)
            print(
                f"Added {counts['added']} products, moved {counts['moved']}, "
                f"set the return policy of {counts['policies']}"
            )
            try:
                embed_missing(conn)
            except EmbeddingError as error:
                sys.exit(f"Products were saved, but embedding stopped: {error}\n"
                         "Run this script again to finish.")
            total = conn.execute("select count(*) from products").fetchone()[0]
    except psycopg.Error as error:
        sys.exit(f"Seeding failed: {error}")
    print(f"Done: {total} products in the catalogue")


if __name__ == "__main__":
    main()
