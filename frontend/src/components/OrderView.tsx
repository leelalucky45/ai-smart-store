"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ApiError, getOrder } from "@/lib/api";
import { formatDate, formatPrice, returnSummary } from "@/lib/format";
import { refreshUser, useUser } from "@/lib/session";
import type { Order } from "@/lib/types";
import ErrorMessage from "./ErrorMessage";
import ProductImage from "./ProductImage";

export const STATUS_LABELS: Record<Order["status"], string> = {
  placed: "Placed",
  confirmed: "Confirmed",
  shipped: "Shipped",
  out_for_delivery: "Out for delivery",
  delivered: "Delivered",
  cancelled: "Cancelled",
};

const METHOD_LABELS: Record<Order["payment_method"], string> = {
  cod: "Cash on Delivery",
  upi: "UPI (simulated)",
  card: "Card (simulated)",
};

function paymentText(order: Order) {
  if (order.payment_method === "cod") {
    return order.payment_status === "succeeded"
      ? "Paid in cash on delivery"
      : `Pay ${formatPrice(order.total)} in cash when it arrives`;
  }
  if (order.payment_status === "succeeded") return "Paid (simulated payment)";
  if (order.payment_status === "refunded") return "Refunded (simulated)";
  return "Payment pending";
}

export default function OrderView({ id, justPlaced }: { id: string; justPlaced: boolean }) {
  const user = useUser();
  const router = useRouter();
  // undefined = loading, null = not found (or not this customer's).
  const [order, setOrder] = useState<Order | null | undefined>(undefined);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (user === null) router.replace(`/login?next=/orders/${encodeURIComponent(id)}`);
  }, [user, router, id]);

  const load = useCallback(async () => {
    try {
      setOrder(await getOrder(id));
      setFailed(false);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) return void refreshUser();
      setFailed(true);
    }
  }, [id]);

  useEffect(() => {
    if (user) void (async () => load())();
  }, [user, load]);

  if (failed) return <ErrorMessage onRetry={load}>We couldn&apos;t load this order.</ErrorMessage>;
  if (!user || order === undefined) {
    return (
      <p role="status" className="text-slate-600">
        Loading your order…
      </p>
    );
  }
  if (order === null) {
    return (
      <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-8 text-center">
        <p className="text-slate-600">We couldn&apos;t find this order in your account.</p>
        <Link href="/" className="inline-block text-accent hover:underline">
          Continue shopping
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {justPlaced && (
        <div role="status" className="rounded-xl border border-green-200 bg-green-50 p-5 text-green-900">
          <p className="text-lg font-semibold">Thank you! Your order is placed.</p>
          <p className="text-sm">
            Your order reference is <strong>{order.order_ref}</strong>.
          </p>
        </div>
      )}

      <section className="grid gap-4 rounded-xl border border-slate-200 bg-white p-6 sm:grid-cols-2">
        <dl className="space-y-2 text-sm">
          <div>
            <dt className="text-slate-600">Order reference</dt>
            <dd className="font-mono font-medium">{order.order_ref}</dd>
          </div>
          <div>
            <dt className="text-slate-600">Placed on</dt>
            <dd>{formatDate(order.created_at)}</dd>
          </div>
          <div>
            <dt className="text-slate-600">Status</dt>
            <dd className="font-medium">{STATUS_LABELS[order.status]}</dd>
          </div>
          <div>
            <dt className="text-slate-600">
              {order.delivered_at ? "Delivered on" : "Expected delivery"}
            </dt>
            <dd>
              {order.delivered_at
                ? formatDate(order.delivered_at)
                : order.expected_delivery_date
                  ? `By ${formatDate(order.expected_delivery_date)}`
                  : "To be confirmed"}
            </dd>
          </div>
        </dl>
        <dl className="space-y-2 text-sm">
          <div>
            <dt className="text-slate-600">Payment</dt>
            <dd>
              {METHOD_LABELS[order.payment_method]}: {paymentText(order)}
              {order.payment_ref && (
                <span className="block font-mono text-xs text-slate-500">{order.payment_ref}</span>
              )}
            </dd>
          </div>
          <div>
            <dt className="text-slate-600">Delivering to</dt>
            <dd>
              {order.customer_name}, +91 {order.phone}
              <br />
              {order.address_line1}
              {order.address_line2 && `, ${order.address_line2}`}
              <br />
              {order.city}, {order.state} {order.postal_code}
            </dd>
          </div>
        </dl>
      </section>

      <section aria-labelledby="items-heading" className="rounded-xl border border-slate-200 bg-white p-6">
        <h2 id="items-heading" className="text-lg font-semibold">
          Items
        </h2>
        <ul className="divide-y divide-slate-100">
          {order.items.map((item) => (
            <li key={item.id} className="flex gap-4 py-4">
              <ProductImage src={item.product_image_url} alt="" className="h-16 w-16 shrink-0 rounded-md" />
              <div className="min-w-0 flex-1 text-sm">
                {item.product_id ? (
                  <Link href={`/products/${item.product_id}`} className="font-medium hover:underline">
                    {item.product_name}
                  </Link>
                ) : (
                  <p className="font-medium">{item.product_name}</p>
                )}
                <p className="text-slate-600">
                  {item.quantity} × {formatPrice(item.unit_price)}
                </p>
                <p className="text-xs text-slate-500">
                  {returnSummary(item)}
                  {item.return_policy && ` · ${item.return_policy}`}
                </p>
              </div>
              <p className="text-sm font-medium">{formatPrice(item.line_total)}</p>
            </li>
          ))}
        </ul>
        <dl className="ml-auto max-w-xs space-y-1 border-t border-slate-200 pt-3 text-sm">
          <div className="flex justify-between">
            <dt>Subtotal</dt>
            <dd>{formatPrice(order.subtotal)}</dd>
          </div>
          <div className="flex justify-between">
            <dt>Delivery</dt>
            <dd>{order.delivery_charge === 0 ? "Free" : formatPrice(order.delivery_charge)}</dd>
          </div>
          <div className="flex justify-between text-base font-semibold">
            <dt>Total</dt>
            <dd>{formatPrice(order.total)}</dd>
          </div>
        </dl>
      </section>

      <Link href="/" className="inline-block text-accent hover:underline">
        Continue shopping
      </Link>
    </div>
  );
}
