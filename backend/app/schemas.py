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
