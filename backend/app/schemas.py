from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, HttpUrl, StringConstraints, model_validator

ProductName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]

# returnable: any listed reason. defects_only: only damaged, defective, wrong or
# missing items. non_returnable: no returns at all.
ReturnEligibility = Literal["returnable", "defects_only", "non_returnable"]
Resolution = Literal["refund", "replacement"]


class Category(BaseModel):
    id: UUID
    name: str


class ProductInput(BaseModel):
    """What an admin sends to create or update a product."""

    name: ProductName
    description: str = Field(default="", max_length=2000)
    price: Decimal = Field(ge=0, max_digits=10, decimal_places=2)
    category_id: UUID
    image_url: HttpUrl | None = None
    stock: int = Field(default=0, ge=0, le=1_000_000)
    return_eligibility: ReturnEligibility = "returnable"
    return_window_days: int = Field(default=7, ge=0, le=90)
    return_policy: str = Field(default="", max_length=1000)
    allowed_resolutions: list[Resolution] = Field(
        default=["refund", "replacement"], max_length=2
    )

    @model_validator(mode="after")
    def check_return_policy(self):
        self.allowed_resolutions = sorted(set(self.allowed_resolutions))
        if not self.allowed_resolutions and self.return_eligibility != "non_returnable":
            raise ValueError("A returnable product needs at least one resolution")
        return self


class Product(BaseModel):
    """What the API returns."""

    id: UUID
    name: str
    description: str
    price: float
    category_id: UUID
    category_name: str
    image_url: str | None
    stock: int
    return_eligibility: ReturnEligibility
    return_window_days: int
    return_policy: str
    allowed_resolutions: list[Resolution]
    created_at: datetime


class ChatMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)
    ]


class ChatRequest(BaseModel):
    """The conversation so far, oldest first. The last message is the new question."""

    messages: list[ChatMessage] = Field(min_length=1, max_length=10)


class ChatResponse(BaseModel):
    reply: str
    products: list[Product]


# Accounts --------------------------------------------------------------------------

Email = Annotated[
    str,
    StringConstraints(
        strip_whitespace=True, to_lower=True, max_length=254,
        pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$",
    ),
]
FullName = Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)]


def clean_phone(phone: str | None) -> str | None:
    """Accept "+91 98765 43210", "098765-43210" and so on; store "9876543210"."""
    if phone is None:
        return None
    digits = "".join(ch for ch in phone if ch.isdigit())
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    elif len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if not digits:
        return None
    if len(digits) != 10 or digits[0] not in "6789":
        raise ValueError("Enter a 10-digit Indian mobile number")
    return digits


class CurrentUser(BaseModel):
    """The signed-in user, as the API returns it."""

    id: UUID
    email: str
    full_name: str
    phone: str | None
    role: Literal["customer", "admin"]


class LoginRequest(BaseModel):
    email: Email
    password: str = Field(min_length=1, max_length=72)


class RegisterRequest(BaseModel):
    full_name: Annotated[FullName, StringConstraints(min_length=1)]
    email: Email
    # 72 is the most that Supabase's password hashing (bcrypt) can use.
    password: str = Field(min_length=8, max_length=72)
    phone: str | None = Field(default=None, max_length=20)

    @model_validator(mode="after")
    def check(self):
        if not (any(c.isalpha() for c in self.password) and any(c.isdigit() for c in self.password)):
            raise ValueError("The password needs at least one letter and one number")
        self.phone = clean_phone(self.phone)
        return self


class ProfileUpdate(BaseModel):
    full_name: Annotated[FullName, StringConstraints(min_length=1)]
    phone: str | None = Field(default=None, max_length=20)

    @model_validator(mode="after")
    def check(self):
        self.phone = clean_phone(self.phone)
        return self
