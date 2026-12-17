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
};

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
  created_at: string;
  items: OrderItem[];
};
