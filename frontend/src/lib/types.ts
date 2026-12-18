export type Category = {
  id: string;
  name: string;
};

/** returnable: any reason. defects_only: damaged, defective or wrong items only. */
export type ReturnEligibility = "returnable" | "defects_only" | "non_returnable";
export type Resolution = "refund" | "replacement";

export type Product = {
  id: string;
  name: string;
  description: string;
  price: number;
  category_id: string;
  category_name: string;
  image_url: string | null;
  stock: number;
  return_eligibility: ReturnEligibility;
  return_window_days: number; // Counted from the delivery date.
  return_policy: string;
  allowed_resolutions: Resolution[];
  created_at: string;
};

export type ChatMessage = {
  role: "user" | "assistant";
  content: string;
};

export type ChatReply = {
  reply: string;
  products: Product[];
  /** Cards for the customer's own orders and returns named in the reply (from the database). */
  orders: ChatOrderCard[];
  returns: ChatReturnCard[];
  /** The return workflow's current step, when one is in progress. */
  workflow: WorkflowView | null;
  /** The question needs the customer's account. */
  login_required: boolean;
};

export type ChatOrderCard = {
  id: string;
  order_ref: string;
  status: OrderStatus;
  total: number;
  created_at: string;
  delivered_at: string | null;
};

export type ChatReturnCard = { id: string; return_ref: string; status: ReturnStatus; product_name: string };

/** The fields an admin can edit. */
export type ProductInput = Omit<Product, "id" | "category_name" | "created_at">;

/** The signed-in customer or admin. The role is decided by the backend. */
export type User = {
  id: string;
  email: string;
  full_name: string;
  phone: string | null;
  role: "customer" | "admin";
};

// Checkout and orders. Every amount is calculated by the backend.

export type CheckoutConfig = {
  states: string[];
  delivery_charge: number;
  free_delivery_from: number;
  max_quantity: number;
};

export type QuoteLine = Pick<
  Product,
  "name" | "image_url" | "stock" | "return_eligibility" | "return_window_days" | "return_policy" | "allowed_resolutions"
> & { product_id: string; unit_price: number; quantity: number; line_total: number };

export type QuoteProblem = {
  product_id: string;
  name: string | null;
  reason: "unavailable" | "out_of_stock" | "not_enough_stock";
  available: number;
};

export type Quote = {
  lines: QuoteLine[];
  problems: QuoteProblem[];
  subtotal: number;
  delivery_charge: number;
  total: number;
  free_delivery_from: number;
};

export type DeliveryDetails = {
  customer_name: string;
  email: string;
  phone: string;
  address_line1: string;
  address_line2: string;
  city: string;
  state: string;
  postal_code: string;
};

export type SavedAddress = {
  full_name: string;
  phone: string;
  line1: string;
  line2: string;
  city: string;
  state: string;
  postal_code: string;
};

export type PaymentMethod = "cod" | "upi" | "card";

export type OrderStatus =
  | "placed"
  | "confirmed"
  | "shipped"
  | "out_for_delivery"
  | "delivered"
  | "cancelled";

export type OrderItem = Pick<
  Product,
  "return_eligibility" | "return_window_days" | "return_policy" | "allowed_resolutions"
> & {
  id: string;
  product_id: string | null;
  product_name: string;
  product_image_url: string | null;
  unit_price: number;
  quantity: number;
  line_total: number;
};

export type Order = DeliveryDetails & {
  id: string;
  order_ref: string;
  status: OrderStatus;
  payment_method: PaymentMethod;
  payment_status: "pending" | "succeeded" | "failed" | "refunded" | "partially_refunded" | null;
  payment_ref: string | null;
  subtotal: number;
  delivery_charge: number;
  total: number;
  expected_delivery_date: string | null;
  delivered_at: string | null;
  cancelled_at: string | null;
  created_at: string;
  items: OrderItem[];
  history: OrderStatusEvent[];
};

/** One step in an order's tracking timeline. */
export type OrderStatusEvent = {
  from_status: OrderStatus | null;
  to_status: OrderStatus;
  note: string;
  created_at: string;
};

/** An order as the My Orders list shows it. */
export type OrderSummary = Pick<
  Order,
  | "id"
  | "order_ref"
  | "status"
  | "payment_method"
  | "payment_status"
  | "total"
  | "expected_delivery_date"
  | "delivered_at"
  | "created_at"
> & {
  items: { product_name: string; product_image_url: string | null; quantity: number }[];
};

export type AdminOrderSummary = OrderSummary & { customer_name: string; email: string };

export type AdminOrderPage = { orders: AdminOrderSummary[]; total: number };

/** next_statuses: the statuses this order can move to now. */
export type AdminOrder = Order & { next_statuses: OrderStatus[] };

// Returns. Eligibility is decided by fixed backend rules, never by the AI.

export type ReturnReason =
  | "damaged"
  | "defective"
  | "wrong_item"
  | "missing_parts"
  | "size_fit"
  | "not_as_described"
  | "quality_issue"
  | "changed_mind"
  | "other";

/** Whether one order item can be returned, and why not if it can't. */
export type ItemEligibility = {
  eligible: boolean;
  order_id: string;
  order_ref: string;
  order_item_id: string;
  product_id: string | null;
  product_name: string;
  unit_price: number;
  ordered_quantity: number;
  returnable_quantity: number;
  return_eligibility: ReturnEligibility;
  return_window_days: number;
  return_policy: string;
  delivered_at: string | null;
  return_deadline: string | null;
  days_left: number | null;
  allowed_reasons: ReturnReason[];
  allowed_resolutions: Resolution[];
  /** One sentence for the customer, e.g. "You can return this item until 24 Dec 2026 …". */
  summary: string;
  problems: { code: string; message: string }[];
  /** Filled in only when a specific request was checked. */
  quantity?: number | null;
  evidence_required?: number | null;
  refund_amount?: number | null;
};

export type OrderEligibility = { order_id: string; items: ItemEligibility[] };

export type ReturnPolicyOverview = {
  reasons: {
    code: ReturnReason;
    label: string;
    evidence_required: boolean;
    comments_required: boolean;
    defects_only_allowed: boolean;
  }[];
  eligibility_types: { code: ReturnEligibility; label: string }[];
  categories: {
    category: string;
    return_eligibility: ReturnEligibility;
    return_window_days: number;
    products: number;
  }[];
  /** The follow-up questions asked for each reason, in order. */
  questions: Record<ReturnReason, ReturnQuestion[]>;
  max_images: number;
  max_image_mb: number;
  image_types: string[];
};

export type ReturnQuestion = {
  id: string;
  text: string;
  kind: "yes_no" | "choice" | "text";
  options: string[];
};

/** A photo uploaded as evidence. url is a signed link that expires after a few minutes. */
export type Evidence = {
  id: string;
  content_type: string;
  size_bytes: number;
  created_at: string;
  url: string | null;
};

export type ReturnStatus =
  | "pending_review"
  | "additional_info_required"
  | "approved"
  | "rejected"
  | "pickup_scheduled"
  | "item_received"
  | "refund_processing"
  | "refunded"
  | "replacement_processing"
  | "replacement_shipped"
  | "completed";

export type ReturnItem = {
  order_item_id: string;
  product_id: string | null;
  product_name: string;
  product_image_url: string | null;
  quantity: number;
  unit_price: number;
};

export type ReturnSummary = {
  id: string;
  return_ref: string;
  status: ReturnStatus;
  order_id: string;
  order_ref: string;
  reason: ReturnReason;
  resolution: Resolution;
  refund_amount: number;
  created_at: string;
  updated_at: string;
  items: ReturnItem[];
};

export type ReturnDetail = ReturnSummary & {
  comments: string;
  answers: { id: string; question: string; answer: string }[];
  channel: "form" | "chat";
  rejection_reason: string | null;
  pickup_date: string | null;
  delivered_at: string | null;
  /** The eligibility check as it was when the request was submitted. */
  eligibility_summary: string;
  return_deadline: string | null;
  return_policy: string;
  evidence: Evidence[];
  history: {
    from_status: ReturnStatus | null;
    to_status: ReturnStatus;
    note: string;
    created_at: string;
    /** Who made the change: the customer, or the store's team. */
    actor: "customer" | "store";
  }[];
  /** Simulated refunds: no money moves. */
  refunds: RefundInfo[];
};

export type RefundInfo = {
  refund_ref: string;
  amount: number;
  status: "processing" | "completed" | "failed";
  created_at: string;
  completed_at: string | null;
};

// Admin return management.

export type AdminReturnSummary = ReturnSummary & { channel: "form" | "chat"; customer_name: string; email: string };

export type AdminReturnPage = {
  returns: AdminReturnSummary[];
  total: number;
  counts: Partial<Record<ReturnStatus, number>>;
};

export type AdminReturnDetail = ReturnDetail & {
  customer_name: string;
  email: string;
  phone: string;
  order_status: OrderStatus;
  payment_method: PaymentMethod;
  payment_status: string | null;
  order_total: number;
  ordered_at: string;
  /** The eligibility check saved when the request was submitted. */
  eligibility: Record<string, unknown>;
  next_statuses: ReturnStatus[];
};

export type AdminPayment = {
  id: string;
  transaction_ref: string;
  method: PaymentMethod;
  status: string;
  amount: number;
  failure_reason: string | null;
  created_at: string;
  order_id: string | null;
  order_ref: string | null;
  customer_name: string;
};

export type AdminRefund = {
  id: string;
  refund_ref: string;
  amount: number;
  status: RefundInfo["status"];
  created_at: string;
  completed_at: string | null;
  return_id: string;
  return_ref: string;
  order_ref: string;
  customer_name: string;
  payment_method: PaymentMethod | null;
};

/** What the customer is asking for, sent to /returns/check and /returns. */
export type ReturnChoice = {
  order_item_id: string;
  quantity: number;
  reason: ReturnReason;
  comments: string;
  answers: Record<string, string>;
  resolution: Resolution;
};

// The chatbot's return workflow. Every step is checked by the backend.

export type WorkflowState =
  | "IDLE"
  | "SELECT_ORDER"
  | "SELECT_PRODUCT"
  | "CHECK_ELIGIBILITY"
  | "SELECT_REASON"
  | "COLLECT_DETAILS"
  | "UPLOAD_EVIDENCE"
  | "SELECT_RESOLUTION"
  | "CONFIRM_REQUEST"
  | "SUBMITTED";

export type WorkflowActionName =
  | "start"
  | "restart"
  | "cancel"
  | "back_to_orders"
  | "back_to_items"
  | "select_order"
  | "select_item"
  | "quantity"
  | "reason"
  | "answer"
  | "skip_comments"
  | "evidence_done"
  | "resolution"
  | "edit"
  | "confirm";

export type WorkflowOption = { action: WorkflowActionName; value: string; label: string };

export type WorkflowView = {
  state: WorkflowState;
  message: string;
  notice: string | null;
  options: WorkflowOption[];
  orders: {
    id: string;
    order_ref: string;
    status: OrderStatus;
    created_at: string;
    delivered_at: string | null;
    total: number;
    items: { product_name: string; product_image_url: string | null; quantity: number; unit_price: number }[];
  }[];
  items: {
    order_item_id: string;
    product_name: string;
    product_image_url: string | null;
    quantity: number;
    unit_price: number;
    eligible: boolean;
    summary: string;
  }[];
  question: { id: string; text: string; kind: "yes_no" | "choice" | "text" } | null;
  expects_text: boolean;
  upload: {
    order_item_id: string;
    photos: Evidence[];
    required: number;
    max_images: number;
    max_image_mb: number;
    image_types: string[];
  } | null;
  summary: {
    order_ref: string;
    product_name: string;
    quantity: number;
    reason: string;
    answers: { id: string; question: string; answer: string }[];
    comments: string;
    photos: Evidence[];
    resolution: string;
    refund_amount: number | null;
  } | null;
  submitted: { id: string; return_ref: string; status: ReturnStatus } | null;
};
