from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, HttpUrl, StringConstraints

ProductName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]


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
