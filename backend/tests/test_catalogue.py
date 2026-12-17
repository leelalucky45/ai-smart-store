"""The Phase 11 catalogue: seeding is repeatable and search finds the new products."""

import pytest

from app import embeddings
from scripts.seed_catalogue import load_catalogue, seed

real_embed = embeddings.embed  # Saved before any test swaps in the fake model.


@pytest.fixture
def db(connection):
    """The real database; everything a test changes is undone afterwards."""
    with connection.transaction(force_rollback=True):
        yield connection


def test_seeding_again_changes_nothing(db):
    catalogue = load_catalogue()
    seed(db, catalogue)
    before = db.execute("select id, updated_at from products order by id").fetchall()

    assert seed(db, catalogue) == {"moved": 0, "added": 0, "policies": 0}
    assert db.execute("select id, updated_at from products order by id").fetchall() == before


def test_catalogue_is_complete(db):
    catalogue = load_catalogue()
    seed(db, catalogue)
    rows = db.execute(
        """
        select p.name, c.name as category, p.return_policy, p.embedding is not null as embedded
        from products p join categories c on c.id = p.category_id
        """
    ).fetchall()
    names = [row["name"].lower() for row in rows]
    assert len(names) == len(set(names)), "duplicate product names"
    assert {row["category"] for row in rows} >= set(catalogue["categories"])
    assert {p["name"] for p in catalogue["products"]} <= {row["name"] for row in rows}
    assert all(row["return_policy"] for row in rows), "product without a return policy"
    # Run scripts/seed_catalogue.py if this fails: it embeds new products.
    assert all(row["embedded"] for row in rows), "product without an embedding"


def test_category_and_product_policies(db):
    seed(db, load_catalogue())
    policies = {
        row["name"]: row
        for row in db.execute(
            "select name, return_eligibility, return_window_days, allowed_resolutions"
            " from products"
        )
    }
    assert policies["Fitness Smartwatch"]["return_window_days"] == 7
    assert policies["Retro Running Trainers"]["return_window_days"] == 15
    assert policies["Matte Red Lipstick"]["return_eligibility"] == "defects_only"
    assert policies["Green Crystal Drop Earrings"]["return_eligibility"] == "defects_only"
    whey = policies["Whey Protein Powder 1 kg"]
    assert (whey["return_eligibility"], whey["allowed_resolutions"]) == ("non_returnable", [])


@pytest.mark.parametrize(
    "question, expected",
    [
        ("a book about saving and investing money", "The Psychology of Money by Morgan Housel"),
        ("protection for my head while batting", "Cricket Batting Helmet"),
        ("heels to wear with a saree at a wedding", "Golden Party Heels"),
        ("block out noise on a flight", "Noise Cancelling Over-Ear Headphones"),
        ("make chapatis", "Wooden Rolling Pin"),
    ],
)
def test_real_model_finds_new_products(db, question, expected):
    vector = real_embed([question])[0]
    top = db.execute(
        "select name from match_products(%s::extensions.vector, 3)", [vector]
    ).fetchall()
    assert expected in [row["name"] for row in top]
