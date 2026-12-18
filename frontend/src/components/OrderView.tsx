"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ApiError, getOrder, getReturnEligibility } from "@/lib/api";
import { formatDate, formatPrice, returnSummary } from "@/lib/format";
import { METHOD_LABELS, STATUS_LABELS, paymentText } from "@/lib/orders";
import { refreshUser, useUser } from "@/lib/session";
import type { ItemEligibility, Order } from "@/lib/types";
import ErrorMessage from "./ErrorMessage";
import OrderTracking from "./OrderTracking";
import ProductImage from "./ProductImage";
import ReturnEligibilityNote from "./ReturnEligibilityNote";

export default function OrderView({ id, justPlaced }: { id: string; justPlaced: boolean }) {
  const user = useUser();
  const router = useRouter();
  // undefined = loading, null = not found (or not this customer's).
  const [order, setOrder] = useState<Order | null | undefined>(undefined);
  const [failed, setFailed] = useState(false);
  // Return status per order item, once the order is delivered. Empty if it couldn't load.
  const [returns, setReturns] = useState<Record<string, ItemEligibility>>({});

  useEffect(() => {
    if (user === null) router.replace(`/login?next=/orders/${encodeURIComponent(id)}`);
  }, [user, router, id]);

  const load = useCallback(async () => {
    try {
      const found = await getOrder(id);
      setOrder(found);
      setFailed(false);
      if (found?.status === "delivered") {
        // Not essential: without it the items still show their policy.
        getReturnEligibility(found.id)
          .then((result) => setReturns(Object.fromEntries(result.items.map((i) => [i.order_item_id, i]))))
          .catch(() => setReturns({}));
      }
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
              {order.delivered_at
                ? "Delivered on"
                : order.cancelled_at
                  ? "Cancelled on"
                  : "Expected delivery"}
            </dt>
            <dd>
              {order.delivered_at
                ? formatDate(order.delivered_at)
                : order.cancelled_at
                  ? formatDate(order.cancelled_at)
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

      <OrderTracking order={order} />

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
                {returns[item.id] && <ReturnEligibilityNote item={returns[item.id]} />}
                {returns[item.id]?.eligible && (
                  <Link
                    href={`/returns/new?order=${encodeURIComponent(order.id)}&item=${encodeURIComponent(item.id)}`}
                    className="mt-2 inline-block rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium hover:bg-slate-100"
                  >
                    Request a return<span className="sr-only"> of {item.product_name}</span>
                  </Link>
                )}
                {returns[item.id]?.problems.some((p) => p.code === "return_in_progress") && (
                  <Link href="/returns" className="mt-2 inline-block text-xs text-accent hover:underline">
                    Track your return
                  </Link>
                )}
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

      <div className="flex flex-wrap gap-x-6 gap-y-2">
        <Link href="/orders" className="text-accent hover:underline">
          All your orders
        </Link>
        <Link href="/returns" className="text-accent hover:underline">
          Your returns
        </Link>
        <Link href="/returns-policy" className="text-accent hover:underline">
          Return policy
        </Link>
        <Link href="/" className="text-accent hover:underline">
          Continue shopping
        </Link>
      </div>
    </div>
  );
}
