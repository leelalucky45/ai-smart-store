import json
import uuid

import pytest

from app.sanitize import private_words, sanitize, words_of
from app.schemas import CurrentUser


@pytest.mark.parametrize("text, private", [
    ("mail me at riya.sharma+x@example.co.in please", "riya.sharma"),
    ("pay riya@okaxis", "okaxis"),
    ("call +91 98765 43210", "98765"),
    ("call 9876543210 now", "9876543210"),
    ("call +1 415-555-0100", "555"),
    ("card 4111 1111 1111 1111 exp 12/30", "1111"),
    ("aadhaar 1234 5678 9012", "5678"),
    ("my password is Hunter2!", "Hunter2"),
    ("OTP: 482913", "482913"),
    ("key gsk_abcdefghij1234567890", "abcdefghij"),
    ("sk-lf-1234abcd-0000", "1234abcd"),
    ("eyJhbGciOi.eyJzdWIiOi.c2lnbmF0dXJl", "eyJzdWIi"),
    ("Authorization: Bearer abc.def-ghi123", "ghi123"),
    ("My address is 14 MG Road, Bengaluru 560001", "MG Road"),
    ("please deliver it to 7 Park Street", "Park Street"),
    ("I live at Rose Villa, Pune", "Rose Villa"),
    ("Flat no 12B, Lake View, Mumbai", "Lake View"),
    ("pincode 560001", "560001"),
    ("see data:image/png;base64,iVBORw0KGgoAAAA= here", "iVBOR"),
    ("https://x.supabase.co/storage/v1/object/sign/return-evidence/a.jpg?token=abc", "return-evidence"),
])
def test_private_text_is_removed(text, private):
    assert private in text
    assert private not in sanitize(text)


@pytest.mark.parametrize("text", [
    "Show me headphones under ₹150000 with 4.5 stars",
    "Is the flat 20% off deal on the UltraBook 14 Pro still on?",
    "Where is ORD-7K2M9QXA4P? It was placed 2026-12-17 and due 2026-12-19",
    "Placed 2026-12-17 2026-12-19",
    "123e4567-e89b-12d3-a456-426614174000",
    "I want to return my damaged kettle",
    "What is the return policy for shoes?",
])
def test_ordinary_text_is_kept(text):
    assert sanitize(text) == text


def test_private_fields_are_hidden_at_any_depth():
    data = {"order": {"total": "₹10", "payment_method": "UPI", "shipping_address": {"line1": "x"}},
            "items": [{"product": "Kettle", "customer_email": "x"}], "photo": b"\x89PNG",
            "tokens_used": 5}
    clean = sanitize(data)
    assert clean["order"] == {"total": "₹10", "payment_method": "[HIDDEN]", "shipping_address": "[HIDDEN]"}
    assert clean["items"] == [{"product": "Kettle", "customer_email": "[HIDDEN]"}]
    assert clean["photo"] == "[FILE]" and clean["tokens_used"] == 5
    # Tool results reach the LLM as JSON text: the same rules apply inside it.
    assert json.loads(sanitize(json.dumps(data["order"])))["payment_method"] == "[HIDDEN]"


def test_the_customers_own_details_are_removed():
    user = CurrentUser(id=uuid.uuid4(), email="riya@example.com", full_name="Riya Sharma",
                       phone="9876543210", role="customer")
    token = private_words.set(words_of(user))
    try:
        assert sanitize("Hi Riya, the customer is Riya Sharma.") == "Hi [CUSTOMER], the customer is [CUSTOMER]."
        demo = user.model_copy(update={"full_name": "Demo Customer"})
        private_words.set(words_of(demo))
        assert sanitize("The customer is signed in as Demo Customer.") == (
            "The customer is signed in as [CUSTOMER].")
    finally:
        private_words.reset(token)
