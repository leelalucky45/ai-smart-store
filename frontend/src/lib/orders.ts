import { formatDate, formatPrice } from "./format";
import type { Order, OrderStatus, OrderSummary } from "./types";

export const STATUS_LABELS: Record<OrderStatus, string> = {
  placed: "Placed",
  confirmed: "Confirmed",
  shipped: "Shipped",
  out_for_delivery: "Out for delivery",
  delivered: "Delivered",
  cancelled: "Cancelled",
};

/** The normal journey of an order, for the tracking steps. */
export const DELIVERY_STEPS: OrderStatus[] = [
  "placed",
  "confirmed",
  "shipped",
  "out_for_delivery",
  "delivered",
];

export const STATUS_STYLES: Record<OrderStatus, string> = {
  placed: "bg-slate-100 text-slate-800",
  confirmed: "bg-blue-50 text-blue-800",
  shipped: "bg-indigo-50 text-indigo-800",
  out_for_delivery: "bg-amber-50 text-amber-900",
  delivered: "bg-green-50 text-green-800",
  cancelled: "bg-red-50 text-red-800",
};

export const METHOD_LABELS: Record<Order["payment_method"], string> = {
  cod: "Cash on Delivery",
  upi: "UPI (simulated)",
  card: "Card (simulated)",
};

type PaymentInfo = Pick<Order, "payment_method" | "payment_status" | "status" | "total">;

export function paymentText(order: PaymentInfo) {
  if (order.payment_status === "refunded") return "Refunded (simulated)";
  if (order.payment_method === "cod") {
    if (order.payment_status === "succeeded") return "Paid in cash on delivery";
    if (order.status === "cancelled") return "Nothing to pay: the order was cancelled";
    return `Pay ${formatPrice(order.total)} in cash when it arrives`;
  }
  if (order.payment_status === "succeeded") return "Paid (simulated payment)";
  return "Payment pending";
}

type DeliveryInfo = Pick<OrderSummary, "status" | "delivered_at" | "expected_delivery_date">;

/** "Delivered on 17 Dec 2026", "Expected by 22 Dec 2026" or "Cancelled". */
export function deliveryText(order: DeliveryInfo) {
  if (order.delivered_at) return `Delivered on ${formatDate(order.delivered_at)}`;
  if (order.status === "cancelled") return "Cancelled";
  if (order.expected_delivery_date) return `Expected by ${formatDate(order.expected_delivery_date)}`;
  return "Delivery date to be confirmed";
}
