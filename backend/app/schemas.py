from datetime import date, datetime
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


# The customer's own messages are kept short; the assistant's may be longer.
MAX_QUESTION_LENGTH = 1000


class ChatRequest(BaseModel):
    """The conversation so far, oldest first. The last message is the new question."""

    messages: list[ChatMessage] = Field(min_length=1, max_length=10)
    # A random id made by the browser for each conversation: groups its traces.
    session_id: UUID | None = None

    @model_validator(mode="after")
    def short_questions(self):
        if any(m.role == "user" and len(m.content) > MAX_QUESTION_LENGTH for m in self.messages):
            raise ValueError(f"Messages can be at most {MAX_QUESTION_LENGTH} characters")
        return self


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


# Checkout and orders ---------------------------------------------------------------
# Money is calculated with Decimal on the backend and sent to the browser as numbers.

INDIAN_STATES = (
    "Andaman and Nicobar Islands", "Andhra Pradesh", "Arunachal Pradesh", "Assam",
    "Bihar", "Chandigarh", "Chhattisgarh", "Dadra and Nagar Haveli and Daman and Diu",
    "Delhi", "Goa", "Gujarat", "Haryana", "Himachal Pradesh", "Jammu and Kashmir",
    "Jharkhand", "Karnataka", "Kerala", "Ladakh", "Lakshadweep", "Madhya Pradesh",
    "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha",
    "Puducherry", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu", "Telangana",
    "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal",
)
MAX_QUANTITY = 10  # Of one product in one order.
MAX_LINES = 20  # Different products in one order.

PaymentMethod = Literal["cod", "upi", "card"]


def text(low: int, high: int):
    """Text with surrounding spaces removed and a length between low and high."""
    return Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=low, max_length=high)
    ]


class CartLine(BaseModel):
    product_id: UUID
    quantity: int = Field(ge=1, le=MAX_QUANTITY)


class QuoteRequest(BaseModel):
    items: list[CartLine] = Field(min_length=1, max_length=MAX_LINES)


class QuoteLine(BaseModel):
    product_id: UUID
    name: str
    image_url: str | None
    unit_price: float
    quantity: int
    line_total: float
    stock: int
    return_eligibility: ReturnEligibility
    return_window_days: int
    return_policy: str
    allowed_resolutions: list[Resolution]


class QuoteProblem(BaseModel):
    product_id: UUID
    name: str | None  # None when the product no longer exists.
    reason: Literal["unavailable", "out_of_stock", "not_enough_stock"]
    available: int


class Quote(BaseModel):
    """Prices from the database, never from the browser."""

    lines: list[QuoteLine]
    problems: list[QuoteProblem]
    subtotal: float
    delivery_charge: float
    total: float
    free_delivery_from: float


class DeliveryDetails(BaseModel):
    customer_name: text(1, 200)
    email: Email
    phone: str = Field(max_length=20)
    address_line1: text(1, 300)
    address_line2: text(0, 300) = ""
    city: text(1, 100)
    state: Literal[INDIAN_STATES]
    postal_code: Annotated[str, StringConstraints(strip_whitespace=True, pattern=r"^[1-9][0-9]{5}$")]

    @model_validator(mode="after")
    def check(self):
        phone = clean_phone(self.phone)
        if phone is None:
            raise ValueError("Enter a 10-digit Indian mobile number")
        self.phone = phone
        return self


class PaymentChoice(BaseModel):
    """Only the method and the demo outcome. Card numbers, CVVs and UPI PINs are
    never asked for, so they can never be stored."""

    method: PaymentMethod
    # For the demo: whether the simulated online payment succeeds. Ignored for COD.
    simulate: Literal["success", "failure"] = "success"


class PlaceOrderRequest(BaseModel):
    # Made once per checkout attempt by the browser. Sending the same key again
    # (a double click, a retry after a network error) returns the same order.
    idempotency_key: UUID
    items: list[CartLine] = Field(min_length=1, max_length=MAX_LINES)
    delivery: DeliveryDetails
    payment: PaymentChoice
    # The total the customer agreed to. If prices changed since, nothing is charged.
    expected_total: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    save_address: bool = False


class OrderItem(BaseModel):
    id: UUID
    product_id: UUID | None
    product_name: str
    product_image_url: str | None
    unit_price: float
    quantity: int
    line_total: float
    return_eligibility: ReturnEligibility
    return_window_days: int
    return_policy: str
    allowed_resolutions: list[Resolution]


OrderStatus = Literal["placed", "confirmed", "shipped", "out_for_delivery", "delivered", "cancelled"]


class OrderStatusEvent(BaseModel):
    """One step in an order's tracking timeline."""

    from_status: OrderStatus | None
    to_status: OrderStatus
    note: str
    created_at: datetime


class Order(BaseModel):
    id: UUID
    order_ref: str
    status: OrderStatus
    payment_method: PaymentMethod
    payment_status: str | None
    payment_ref: str | None
    subtotal: float
    delivery_charge: float
    total: float
    customer_name: str
    email: str
    phone: str
    address_line1: str
    address_line2: str
    city: str
    state: str
    postal_code: str
    expected_delivery_date: date | None
    delivered_at: datetime | None
    cancelled_at: datetime | None
    created_at: datetime
    items: list[OrderItem]
    history: list[OrderStatusEvent]


class OrderItemSummary(BaseModel):
    product_name: str
    product_image_url: str | None
    quantity: int


class OrderSummary(BaseModel):
    """An order as the My Orders list shows it."""

    id: UUID
    order_ref: str
    status: OrderStatus
    payment_method: PaymentMethod
    payment_status: str | None
    total: float
    expected_delivery_date: date | None
    delivered_at: datetime | None
    created_at: datetime
    items: list[OrderItemSummary]


class AdminOrderSummary(OrderSummary):
    customer_name: str
    email: str


class AdminOrderPage(BaseModel):
    orders: list[AdminOrderSummary]
    total: int


class AdminOrder(Order):
    # The statuses this order can move to next, so the page offers only those.
    next_statuses: list[OrderStatus]


class OrderStatusUpdate(BaseModel):
    status: OrderStatus
    # Shown to the customer in the order's tracking timeline.
    note: str = Field(default="", max_length=500)


class PaymentFailed(BaseModel):
    """Returned with status 402 when a simulated online payment fails. No order is made."""

    detail: str
    payment_ref: str


class SavedAddress(BaseModel):
    full_name: str
    phone: str
    line1: str
    line2: str
    city: str
    state: str
    postal_code: str


class CheckoutConfig(BaseModel):
    states: list[str]
    delivery_charge: float
    free_delivery_from: float
    max_quantity: int


# Returns -------------------------------------------------------------------------

ReturnReason = Literal[
    "damaged", "defective", "wrong_item", "missing_parts", "size_fit",
    "not_as_described", "quality_issue", "changed_mind", "other",
]


class ReturnProblem(BaseModel):
    """Why a return isn't allowed, e.g. {"code": "window_closed", "message": "..."}."""

    code: str
    message: str


class ItemEligibility(BaseModel):
    """Whether one order item can be returned. Worked out by fixed rules, never an LLM."""

    eligible: bool
    order_id: UUID
    order_ref: str
    order_item_id: UUID
    product_id: UUID | None
    product_name: str
    unit_price: float
    ordered_quantity: int
    returnable_quantity: int
    return_eligibility: ReturnEligibility
    return_window_days: int
    return_policy: str
    delivered_at: datetime | None
    return_deadline: datetime | None
    days_left: int | None
    allowed_reasons: list[ReturnReason]
    allowed_resolutions: list[Resolution]
    summary: str
    problems: list[ReturnProblem]
    # Only when a specific request was checked.
    quantity: int | None = None
    reason: str | None = None
    evidence_required: int | None = None
    resolution: str | None = None
    refund_amount: float | None = None


class OrderEligibility(BaseModel):
    order_id: UUID
    items: list[ItemEligibility]


# Question id -> answer. Checked against the reason's questions in app/returns.py.
Answers = Annotated[
    dict[Annotated[str, StringConstraints(max_length=50)], Annotated[str, StringConstraints(max_length=1000)]],
    Field(max_length=20),
]


class ReturnCheckRequest(BaseModel):
    """A return the customer is putting together. Leave out what isn't chosen yet."""

    order_item_id: UUID
    quantity: int | None = Field(default=None, ge=-1000, le=1000)
    # Any text is accepted here so an unknown reason gets a clear answer, not a 422.
    reason: str | None = Field(default=None, max_length=50)
    comments: str = Field(default="", max_length=2000)
    evidence_count: int | None = Field(default=None, ge=0, le=100)
    resolution: str | None = Field(default=None, max_length=50)
    # Answers to the reason's follow-up questions. Leave out to skip that check.
    answers: Answers | None = None


class ReturnReasonInfo(BaseModel):
    code: ReturnReason
    label: str
    evidence_required: bool
    comments_required: bool
    defects_only_allowed: bool


class EligibilityType(BaseModel):
    code: ReturnEligibility
    label: str


class CategoryReturnRule(BaseModel):
    category: str
    return_eligibility: ReturnEligibility
    return_window_days: int
    products: int


class ReturnQuestion(BaseModel):
    id: str
    text: str
    kind: Literal["yes_no", "choice", "text"]
    options: list[str]


class ReturnPolicyOverview(BaseModel):
    reasons: list[ReturnReasonInfo]
    eligibility_types: list[EligibilityType]
    categories: list[CategoryReturnRule]
    # The follow-up questions asked for each reason, in order.
    questions: dict[ReturnReason, list[ReturnQuestion]]
    max_images: int
    max_image_mb: int
    image_types: list[str]


# Return requests (Phase 16) --------------------------------------------------------

ReturnStatus = Literal[
    "pending_review", "additional_info_required", "approved", "rejected",
    "pickup_scheduled", "item_received", "refund_processing", "refunded",
    "replacement_processing", "replacement_shipped", "completed",
]


class Evidence(BaseModel):
    """An uploaded photo. url is a signed link that expires after a few minutes."""

    id: UUID
    content_type: str
    size_bytes: int
    created_at: datetime
    url: str | None


class ReturnSubmitRequest(BaseModel):
    # Made once by the browser per return, so a repeated submit finds the same request.
    idempotency_key: UUID
    order_item_id: UUID
    quantity: int = Field(ge=1, le=100)
    reason: ReturnReason
    comments: str = Field(default="", max_length=2000)
    answers: Answers = {}
    evidence_ids: list[UUID] = Field(default=[], max_length=10)
    resolution: Resolution


class ReturnItem(BaseModel):
    order_item_id: UUID
    product_id: UUID | None
    product_name: str
    product_image_url: str | None
    quantity: int
    unit_price: float


class ReturnAnswer(BaseModel):
    id: str
    question: str
    answer: str


class ReturnStatusEvent(BaseModel):
    from_status: ReturnStatus | None
    to_status: ReturnStatus
    note: str
    created_at: datetime
    actor: Literal["customer", "store"]


class RefundInfo(BaseModel):
    """A simulated refund. No money moves."""

    refund_ref: str
    amount: float
    status: Literal["processing", "completed", "failed"]
    created_at: datetime
    completed_at: datetime | None


class ReturnSummary(BaseModel):
    id: UUID
    return_ref: str
    status: ReturnStatus
    order_id: UUID
    order_ref: str
    reason: ReturnReason
    resolution: Resolution
    refund_amount: float
    created_at: datetime
    updated_at: datetime
    items: list[ReturnItem]


class ReturnDetail(ReturnSummary):
    comments: str
    answers: list[ReturnAnswer]
    channel: Literal["form", "chat"]
    rejection_reason: str | None
    pickup_date: date | None
    delivered_at: datetime | None
    # The eligibility check as it was when the request was submitted.
    eligibility_summary: str
    return_deadline: datetime | None
    return_policy: str
    evidence: list[Evidence]
    history: list[ReturnStatusEvent]
    refunds: list[RefundInfo]


# The chatbot's return workflow (Phase 17) ---------------------------------------------

WorkflowState = Literal[
    "IDLE", "SELECT_ORDER", "SELECT_PRODUCT", "CHECK_ELIGIBILITY", "SELECT_REASON",
    "COLLECT_DETAILS", "UPLOAD_EVIDENCE", "SELECT_RESOLUTION", "CONFIRM_REQUEST", "SUBMITTED",
]
WorkflowActionName = Literal[
    "start", "restart", "cancel", "back_to_orders", "back_to_items", "select_order",
    "select_item", "quantity", "reason", "answer", "skip_comments", "evidence_done",
    "resolution", "edit", "confirm",
]


class WorkflowAction(BaseModel):
    """A button the customer pressed (or text they typed) in the return workflow."""

    action: WorkflowActionName
    value: str = Field(default="", max_length=2000)
    session_id: UUID | None = None  # The same id as in ChatRequest.


class WorkflowOption(BaseModel):
    action: WorkflowActionName
    value: str
    label: str


class WorkflowOrderItem(BaseModel):
    product_name: str
    product_image_url: str | None
    quantity: int
    unit_price: float


class WorkflowOrder(BaseModel):
    id: UUID
    order_ref: str
    status: OrderStatus
    created_at: datetime
    delivered_at: datetime | None
    total: float
    items: list[WorkflowOrderItem]


class WorkflowItem(BaseModel):
    order_item_id: UUID
    product_name: str
    product_image_url: str | None
    quantity: int
    unit_price: float
    eligible: bool
    summary: str


class WorkflowQuestion(BaseModel):
    id: str
    text: str
    kind: Literal["yes_no", "choice", "text"]


class WorkflowUpload(BaseModel):
    order_item_id: UUID
    photos: list[Evidence]
    required: int
    max_images: int
    max_image_mb: int
    image_types: list[str]


class WorkflowSummary(BaseModel):
    order_ref: str
    product_name: str
    quantity: int
    reason: str
    answers: list[ReturnAnswer]
    comments: str
    photos: list[Evidence]
    resolution: str
    refund_amount: float | None


class WorkflowSubmitted(BaseModel):
    id: UUID
    return_ref: str
    status: ReturnStatus


class WorkflowView(BaseModel):
    """What the chat shows for the current step. Built by the backend from saved state."""

    state: WorkflowState
    message: str
    # Why the last action was refused, if it was.
    notice: str | None
    options: list[WorkflowOption]
    orders: list[WorkflowOrder]
    items: list[WorkflowItem]
    question: WorkflowQuestion | None
    # True when typed text answers the current step (a text question or comments).
    expects_text: bool
    upload: WorkflowUpload | None
    summary: WorkflowSummary | None
    submitted: WorkflowSubmitted | None


class ChatOrderCard(BaseModel):
    id: UUID
    order_ref: str
    status: OrderStatus
    total: float
    created_at: datetime
    delivered_at: datetime | None


class ChatReturnCard(BaseModel):
    id: UUID
    return_ref: str
    status: ReturnStatus
    product_name: str


class ChatResponse(BaseModel):
    reply: str
    # Cards for what the reply mentions, taken from the database, not from the LLM.
    products: list[Product]
    orders: list[ChatOrderCard] = []
    returns: list[ChatReturnCard] = []
    # The return workflow's current step, when one is in progress.
    workflow: WorkflowView | None = None
    # The question needs the customer's account: show a sign-in link.
    login_required: bool = False


# Admin return management (Phase 18) ---------------------------------------------------

class ReturnStatusUpdate(BaseModel):
    status: ReturnStatus
    # Shown to the customer in the return's history.
    note: str = Field(default="", max_length=1000)
    # Required when rejecting; shown to the customer.
    rejection_reason: str | None = Field(default=None, max_length=1000)
    # Required when scheduling a pickup.
    pickup_date: date | None = None


class ReturnInfoResponse(BaseModel):
    """The customer's answer when the store asks for more information."""

    comments: str = Field(default="", max_length=2000)
    evidence_ids: list[UUID] = Field(default=[], max_length=3)


class AdminReturnSummary(ReturnSummary):
    channel: Literal["form", "chat"]
    customer_name: str
    email: str


class AdminReturnPage(BaseModel):
    returns: list[AdminReturnSummary]
    total: int
    # How many returns are in each status, for the filter.
    counts: dict[ReturnStatus, int]


class AdminReturnDetail(ReturnDetail):
    customer_name: str
    email: str
    phone: str
    order_status: OrderStatus
    payment_method: Literal["cod", "upi", "card"]
    payment_status: str | None
    order_total: float
    ordered_at: datetime
    # The full eligibility check saved when the request was submitted.
    eligibility: dict
    next_statuses: list[ReturnStatus]


class AdminPayment(BaseModel):
    id: UUID
    transaction_ref: str
    method: Literal["cod", "upi", "card"]
    status: str
    amount: float
    failure_reason: str | None
    created_at: datetime
    order_id: UUID | None
    order_ref: str | None
    customer_name: str


class AdminPaymentPage(BaseModel):
    payments: list[AdminPayment]
    total: int


class AdminRefund(BaseModel):
    id: UUID
    refund_ref: str
    amount: float
    status: Literal["processing", "completed", "failed"]
    created_at: datetime
    completed_at: datetime | None
    return_id: UUID
    return_ref: str
    order_ref: str
    customer_name: str
    payment_method: Literal["cod", "upi", "card"] | None


class AdminRefundPage(BaseModel):
    refunds: list[AdminRefund]
    total: int
