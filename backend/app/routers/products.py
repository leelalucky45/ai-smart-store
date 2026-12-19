import logging
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from psycopg import errors

from app import embeddings, observability
from app.auth import require_admin
from app.database import Database
from app.schemas import Product, ProductInput

router = APIRouter(prefix="/api/products", tags=["products"])

logger = logging.getLogger("uvicorn.error")

# How close in meaning a product must be to appear in search (1 = identical).
# Chosen by testing: good matches score about 0.3 or more, unrelated ones mostly less.
MIN_SIMILARITY = 0.28

PRODUCT_FIELDS = """
           p.id, p.name, p.description, p.price, p.category_id,
           c.name as category_name, p.image_url, p.stock, p.return_eligibility,
           p.return_window_days, p.return_policy, p.allowed_resolutions, p.created_at"""
PRODUCT_TABLES = """
    from products p
    join categories c on c.id = p.category_id
"""
SELECT_PRODUCT = f"select {PRODUCT_FIELDS} {PRODUCT_TABLES}"


def find_product(db, product_id: UUID):
    product = db.execute(
        SELECT_PRODUCT + " where p.id = %s", [product_id]
    ).fetchone()
    if product is None:
        raise HTTPException(404, "Product not found")
    return product


def to_row(product: ProductInput) -> dict:
    row = product.model_dump()
    row["image_url"] = str(product.image_url) if product.image_url else None
    return row


@router.get("", response_model=list[Product])
def list_products(
    db: Database, search: str | None = None, category_id: UUID | None = None
):
    # Values are passed separately from the SQL (%s), which prevents SQL injection.
    conditions, values = [], []
    if category_id:
        conditions.append("p.category_id = %s")
        values.append(category_id)
    if search and search.strip():
        # strpos finds plain text, so "%" or "_" in a search has no special meaning.
        conditions.append("strpos(lower(p.name || ' ' || p.description), lower(%s)) > 0")
        values.append(search.strip())

    where = " where " + " and ".join(conditions) if conditions else ""
    return db.execute(SELECT_PRODUCT + where + " order by p.name, p.id", values).fetchall()


def find_similar_products(
    db,
    text: str,
    limit: int = 8,
    category_id: UUID | None = None,
    min_similarity: float = MIN_SIMILARITY,
) -> list[dict]:
    """Find the products closest in meaning to the text. Can raise EmbeddingError."""
    with observability.observe("embed-query", "embedding", model=embeddings.MODEL, input=text) as step:
        vector = embeddings.embed([text])[0]
        step.update(metadata={"runs": "locally (no API)"})
    with observability.observe(
        "vector-search", "retriever", input=text,
        metadata={"limit": limit, "min_similarity": min_similarity, "category_id": category_id},
    ) as step:
        products = db.execute(
            f"""
            select {PRODUCT_FIELDS}, m.similarity {PRODUCT_TABLES}
            join match_products(%(vector)s::extensions.vector, 1000, %(min)s) m on m.id = p.id
            where %(category)s::uuid is null or p.category_id = %(category)s
            order by m.similarity desc
            limit %(limit)s
            """,
            {"vector": vector, "min": min_similarity, "category": category_id, "limit": limit},
        ).fetchall()
        step.update(output=brief(products))
    return products


def brief(products: list[dict]) -> list[dict]:
    """What a trace shows of retrieved products."""
    return [
        {"id": str(p["id"]), "name": p["name"], "price": float(p["price"]), "stock": p["stock"]}
        | ({"similarity": round(p["similarity"], 3)} if "similarity" in p else {})
        for p in products
    ]


# This must stay above "/{product_id}", or "search" would be read as a product id.
@router.get("/search", response_model=list[Product])
def search_products(
    db: Database,
    search: Annotated[str, Query(min_length=1, max_length=200)],
    category_id: UUID | None = None,
):
    """Products containing the exact words first, then products similar in meaning."""
    with observability.trace("product-search", input=search) as trace:
        with observability.observe("keyword-search", "retriever", input=search) as step:
            results = list_products(db, search, category_id)
            step.update(output=brief(results))
        if not search.strip():
            return results
        try:
            similar = find_similar_products(db, search.strip(), category_id=category_id)
        except embeddings.EmbeddingError as error:
            logger.error("Semantic search is unavailable, using keywords only: %s", error)
            similar = []
        found = {product["id"] for product in results}
        results += [product for product in similar if product["id"] not in found]
        trace.update(output=[product["name"] for product in results])
        return results


@router.get("/{product_id}", response_model=Product)
def get_product(product_id: UUID, db: Database):
    return find_product(db, product_id)


@router.get("/{product_id}/recommendations", response_model=list[Product])
def recommend_products(product_id: UUID, db: Database):
    """The four in-stock products most similar to this one.

    Compares saved embeddings, so nothing new has to be embedded. Products in the
    same category get a small bonus, because they are usually more relevant.
    """
    product = find_product(db, product_id)
    return db.execute(
        f"""
        {SELECT_PRODUCT}
        join match_products(
            (select embedding from products where id = %(id)s), 1000, -1
        ) m on m.id = p.id
        where p.id <> %(id)s and p.stock > 0
        order by m.similarity
                 + case when p.category_id = %(category)s then 0.1 else 0 end desc
        limit 4
        """,
        {"id": product_id, "category": product["category_id"]},
    ).fetchall()


@router.post(
    "", response_model=Product, status_code=201, dependencies=[Depends(require_admin)]
)
def create_product(product: ProductInput, db: Database):
    try:
        new = db.execute(
            """
            insert into products
                (name, description, price, category_id, image_url, stock,
                 return_eligibility, return_window_days, return_policy,
                 allowed_resolutions, embedding)
            values (%(name)s, %(description)s, %(price)s, %(category_id)s,
                    %(image_url)s, %(stock)s, %(return_eligibility)s,
                    %(return_window_days)s, %(return_policy)s,
                    %(allowed_resolutions)s, %(embedding)s::extensions.vector)
            returning id
            """,
            {
                **to_row(product),
                "embedding": embeddings.embed_product(product.name, product.description),
            },
        ).fetchone()
    except errors.ForeignKeyViolation:
        raise HTTPException(400, "Category does not exist")
    except errors.UniqueViolation:
        raise HTTPException(409, "A product with this name already exists")
    return find_product(db, new["id"])


@router.put(
    "/{product_id}", response_model=Product, dependencies=[Depends(require_admin)]
)
def update_product(product_id: UUID, product: ProductInput, db: Database):
    """Replace all editable fields of a product."""
    old = db.execute(
        "select name, description, embedding is null as needs_embedding"
        " from products where id = %s",
        [product_id],
    ).fetchone()
    if old is None:
        raise HTTPException(404, "Product not found")
    try:
        db.execute(
            """
            update products
            set name = %(name)s, description = %(description)s, price = %(price)s,
                category_id = %(category_id)s, image_url = %(image_url)s,
                stock = %(stock)s, return_eligibility = %(return_eligibility)s,
                return_window_days = %(return_window_days)s,
                return_policy = %(return_policy)s,
                allowed_resolutions = %(allowed_resolutions)s
            where id = %(id)s
            """,
            {**to_row(product), "id": product_id},
        )
    except errors.ForeignKeyViolation:
        raise HTTPException(400, "Category does not exist")
    except errors.UniqueViolation:
        raise HTTPException(409, "A product with this name already exists")

    # Price and stock aren't part of the embedding, so changing them costs nothing.
    text_changed = (old["name"], old["description"]) != (product.name, product.description)
    if text_changed or old["needs_embedding"]:
        db.execute(
            "update products set embedding = %s::extensions.vector where id = %s",
            [embeddings.embed_product(product.name, product.description), product_id],
        )
    return find_product(db, product_id)


@router.delete("/{product_id}", status_code=204, dependencies=[Depends(require_admin)])
def delete_product(product_id: UUID, db: Database):
    deleted = db.execute("delete from products where id = %s", [product_id]).rowcount
    if deleted == 0:
        raise HTTPException(404, "Product not found")
