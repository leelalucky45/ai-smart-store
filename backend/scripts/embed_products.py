"""Create embeddings for products that don't have one yet. Safe to run again.

Run from the backend folder: .venv/bin/python -m scripts.embed_products
"""

import sys

import psycopg

from app.config import settings
from app.embeddings import EmbeddingError, embed, product_text

BATCH_SIZE = 50


def embed_missing(conn: psycopg.Connection) -> int:
    """Embed every product without an embedding, in batches. Returns how many.

    Products that already have an embedding are skipped, so nothing is redone.
    Each batch is saved as it finishes. Raises EmbeddingError if the model fails.
    """
    rows = conn.execute(
        "select id, name, description from products where embedding is null"
    ).fetchall()
    print(f"{len(rows)} products need an embedding")

    for start in range(0, len(rows), BATCH_SIZE):
        batch = rows[start : start + BATCH_SIZE]
        vectors = embed([product_text(name, description) for _, name, description in batch])
        for (product_id, _, _), vector in zip(batch, vectors):
            conn.execute(
                "update products set embedding = %s::extensions.vector where id = %s",
                [vector, product_id],
            )
        conn.commit()
        print(f"Embedded {start + len(batch)} of {len(rows)}")
    return len(rows)


def main():
    with psycopg.connect(settings.database_url, connect_timeout=10) as conn:
        try:
            embed_missing(conn)
        except EmbeddingError as error:
            sys.exit(f"Stopped: {error}")


if __name__ == "__main__":
    main()
