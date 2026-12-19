"""Removes private data from text and records before they are sent to Langfuse.

Three layers:
1. Fields that hold private data are dropped by name (password, address, payment...).
2. The signed-in customer's own name, email and phone are removed wherever they appear.
3. Patterns catch what people type into the chat: emails, phone and card numbers,
   keys, passwords and addresses. An address in free text has no fixed shape, so that
   rule catches the usual phrasings, not every possible one.
"""

import json
import re
from contextvars import ContextVar
from typing import Any

from app.schemas import CurrentUser

HIDDEN = "[HIDDEN]"

# A field is private if any word of its name is here: "payment_method", "customer_email".
PRIVATE_FIELD_WORDS = frozenset({
    "password", "passcode", "secret", "token", "authorization", "cookie", "apikey",
    "address", "pincode", "phone", "email", "payment", "card", "cvv", "upi", "evidence",
})
PRIVATE_FIELDS = frozenset({"api_key", "full_name", "customer_name", "photo_url", "image_data"})

PATTERNS = [(re.compile(pattern), replacement) for pattern, replacement in (
    # Files, and links that open private photos.
    (r"data:[\w/+.-]+;base64,[\w+/=]+", "[FILE]"),
    (r"https?://\S+/storage/v1/object/(?:sign|authenticated)/\S+", "[PRIVATE FILE]"),
    # Keys and tokens.
    (r"\beyJ[\w-]+\.[\w-]+\.[\w-]*", "[SECRET]"),
    (r"(?i)\bbearer\s+[\w.~+/=-]{8,}", "[SECRET]"),
    (r"\b(?:gsk|sk|pk|jina|ghp|whsec|sb_secret|sb_publishable)[_-][\w-]{8,}", "[SECRET]"),
    (r"(?i)\b(password|passcode|passwd|pwd|otp|cvv|upi pin|api[ _-]?key|secret)(\s*(?:is|:|=)\s*)\S+",
     r"\1\2[SECRET]"),
    # Addresses: "deliver to ...", "my address is ...", "flat no 12 ...", "pincode 560001".
    (r"(?i)\b((?:address(?:\s+is|\s+to|\s*:))|(?:deliver|send|ship)(?:ed)?\s+(?:(?:it|this|them)\s+)?to"
     r"|i(?:'m| am)?\s+liv(?:e|ing)\s+(?:at|in))\b[^\n?!]*", r"\1 [ADDRESS]"),
    (r"(?i)\b(?:flat|house|door|plot|apartment|apt)\s*(?:no\.?|number|#)?\s*[a-z]{0,2}-?\d+[a-z]?\b(?!\s*%)[^\n?!]*",
     "[ADDRESS]"),
    (r"(?i)\b(pin\s?code|zip\s?code|postal code)(\s*(?:is|:|=)?\s*)\d[\d ]{3,6}\d", r"\1\2[ADDRESS]"),
    # Emails, and UPI ids (name@bank).
    (r"[\w.+-]+@[\w-]+(?:\.[\w-]+)*", "[EMAIL]"),
    # Card and identity numbers: 12 to 19 digits, but not two dates side by side.
    (r"(?<![\w.-])(?!\d{4}-\d\d-\d\d)\d(?:[ -]?\d){11,18}(?![\w-])", "[NUMBER]"),
    # Phone numbers, Indian and international.
    (r"(?<![\w.-])(?:\+?91[ -]?|0)?[6-9]\d{4}[ -]?\d{5}(?![\w-])", "[PHONE]"),
    (r"(?<![\w.-])\+\d(?:[ ()-]?\d){7,14}(?![\w-])", "[PHONE]"),
    (r"(?<![\w.-])\d{3}[ -]\d{3}[ -]\d{4}(?![\w-])", "[PHONE]"),
)]

# The signed-in customer's own details, while their request is being traced.
private_words: ContextVar[re.Pattern | None] = ContextVar("private_words", default=None)
# Parts of a name that are ordinary words here: hiding them would garble every prompt.
COMMON_WORDS = frozenset({"customer", "demo", "admin", "user", "store", "test", "the"})


def words_of(user: CurrentUser | None) -> re.Pattern | None:
    if user is None:
        return None
    parts = [p for p in user.full_name.split() if len(p) > 2 and p.lower() not in COMMON_WORDS]
    words = [w for w in (user.full_name.strip(), user.email, user.phone, *parts) if w]
    if not words:
        return None
    words.sort(key=len, reverse=True)  # The full name before its parts.
    return re.compile(rf"(?<!\w)(?:{'|'.join(map(re.escape, words))})(?!\w)", re.IGNORECASE)


def sanitize(data: Any) -> Any:
    """A copy of the data without private details."""
    if isinstance(data, str):
        return clean_text(data)
    if isinstance(data, dict):
        return {key: HIDDEN if is_private(key) else sanitize(value) for key, value in data.items()}
    if isinstance(data, (list, tuple, set)):
        return [sanitize(item) for item in data]
    if isinstance(data, (bytes, bytearray, memoryview)):
        return "[FILE]"
    if data is None or isinstance(data, (bool, int, float)):
        return data
    return clean_text(str(data))


def is_private(field: Any) -> bool:
    name = str(field).lower()
    return name in PRIVATE_FIELDS or not PRIVATE_FIELD_WORDS.isdisjoint(re.split(r"[^a-z]+", name))


def clean_text(text: str) -> str:
    # Tool arguments and results travel as JSON text: clean them field by field.
    if text[:1] in ("{", "["):
        try:
            return json.dumps(sanitize(json.loads(text)), ensure_ascii=False)
        except (ValueError, RecursionError):
            pass
    words = private_words.get()
    if words:
        text = words.sub("[CUSTOMER]", text)
    for pattern, replacement in PATTERNS:
        text = pattern.sub(replacement, text)
    return text
