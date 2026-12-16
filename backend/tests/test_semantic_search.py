import json
from uuid import uuid4

import pytest

from app import embeddings
from tests.test_products import body_of, ids

real_embed = embeddings.embed


def search(client, text, **params):
    return client.get("/api/products/search", params={"search": text, **params})


def test_finds_products_by_meaning(client, product, fake_model):
    # The product's text never mentions tea, so only its embedding can match.
    assert product["id"] in ids(search(client, "make tea"))
    assert fake_model.calls == [
        ["Zyxtest Kettle: Boils 100% of the water"],
        ["make tea"],
    ]


def test_leaves_out_unrelated_products(client, product):
    assert product["id"] not in ids(search(client, "qqqxyz"))


def test_exact_matches_are_listed_once_and_first(client, product):
    found = ids(search(client, "zyxtest kettle"))
    assert found[0] == product["id"]
    assert found.count(product["id"]) == 1


def test_category_filter(client, product, category):
    assert product["id"] in ids(search(client, "make tea", category_id=category["id"]))
    assert ids(search(client, "make tea", category_id=str(uuid4()))) == []


def test_falls_back_to_keywords_when_the_model_fails(client, product, fake_model):
    fake_model.fails = True
    assert ids(search(client, "zyxtest")) == [product["id"]]
    assert ids(search(client, "make tea zyx")) == []


def test_embedding_changes_only_with_the_text(client, admin, product, fake_model):
    url = f"/api/products/{product['id']}"
    fake_model.calls.clear()
    client.put(url, json=body_of(product, price=1, stock=1), headers=admin)
    assert fake_model.calls == []
    client.put(url, json=body_of(product, name="Zyxtest Ball"), headers=admin)
    assert len(fake_model.calls) == 1
    assert product["id"] not in ids(search(client, "make tea"))


def test_product_is_saved_without_the_model_and_embedded_later(
    client, admin, product, fake_model
):
    url = f"/api/products/{product['id']}"
    fake_model.fails = True
    changed = body_of(product, description="Heats water")
    assert client.put(url, json=changed, headers=admin).status_code == 200
    fake_model.fails = False
    # The outdated embedding was removed, and the next save creates a new one.
    assert product["id"] not in ids(search(client, "make tea"))
    client.put(url, json=changed, headers=admin)
    assert product["id"] in ids(search(client, "make tea"))


def test_invalid_search_text(client):
    assert search(client, "").status_code == 422
    assert search(client, "x" * 201).status_code == 422
    assert search(client, "a\x00b").status_code == 400


def test_real_model_understands_meaning():
    texts = ["shoes for jogging", "Cushioned sneakers for runners", "A wooden kitchen board"]
    query, sneakers, board = [json.loads(vector) for vector in real_embed(texts)]
    assert len(query) == 384

    def similarity(a, b):  # The model's vectors have length 1, so this is the cosine.
        return sum(x * y for x, y in zip(a, b))

    assert similarity(query, sneakers) > 0.4 > similarity(query, board)


def test_model_problems_are_reported(monkeypatch):
    def broken():
        raise OSError("download failed")

    monkeypatch.setattr(embeddings, "load_model", broken)
    with pytest.raises(embeddings.EmbeddingError):
        real_embed(["a"])
