"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ApiError, getMyOrders } from "@/lib/api";
import { formatDate, formatPrice } from "@/lib/format";
import { STATUS_LABELS, STATUS_STYLES, deliveryText, paymentText } from "@/lib/orders";
import { refreshUser, useUser } from "@/lib/session";
import type { OrderSummary } from "@/lib/types";
import ErrorMessage from "./ErrorMessage";
import ProductImage from "./ProductImage";

export function StatusBadge({ status }: { status: OrderSummary["status"] }) {
  return (
    <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${STATUS_STYLES[status]}`}>
      {STATUS_LABELS[status]}
    </span>
  );
}

/** "Wireless Earbuds and 2 more items" */
function itemsText(items: OrderSummary["items"]) {
  if (items.length === 0) return "No items";
  const [first, ...rest] = items;
  const firstText = first.quantity > 1 ? `${first.product_name} × ${first.quantity}` : first.product_name;
  if (rest.length === 0) return firstText;
  return `${firstText} and ${rest.length} more ${rest.length === 1 ? "item" : "items"}`;
}

export default function OrderList() {
  const user = useUser();
  const router = useRouter();
  const [orders, setOrders] = useState<OrderSummary[] | undefined>(undefined);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (user === null) router.replace("/login?next=/orders");
  }, [user, router]);

  const load = useCallback(async () => {
    try {
      setOrders(await getMyOrders());
      setFailed(false);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) return void refreshUser();
      setFailed(true);
    }
  }, []);

  useEffect(() => {
    if (user) void (async () => load())();
  }, [user, load]);

  if (failed) return <ErrorMessage onRetry={load}>We couldn&apos;t load your orders.</ErrorMessage>;
  if (!user || orders === undefined) {
    return (
      <p role="status" className="text-slate-600">
        Loading your orders…
      </p>
    );
  }
  if (orders.length === 0) {
    return (
      <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-8 text-center">
        <p className="text-slate-600">You haven&apos;t placed any orders yet.</p>
        <Link href="/" className="inline-block text-accent hover:underline">
          Start shopping
        </Link>
      </div>
    );
  }

  return (
    <ul className="space-y-4">
      {orders.map((order) => (
        <li key={order.id}>
          <Link
            href={`/orders/${order.id}`}
            className="block rounded-xl border border-slate-200 bg-white p-5 hover:border-accent focus-visible:border-accent"
          >
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="font-mono text-sm font-medium">{order.order_ref}</p>
              <StatusBadge status={order.status} />
            </div>
            <div className="mt-3 flex gap-4">
              <div className="flex shrink-0 -space-x-3">
                {order.items.slice(0, 3).map((item, index) => (
                  <ProductImage
                    key={index}
                    src={item.product_image_url}
                    alt=""
                    className="h-14 w-14 rounded-lg border-2 border-white"
                  />
                ))}
              </div>
              <div className="min-w-0 flex-1 text-sm">
                <p className="truncate font-medium">{itemsText(order.items)}</p>
                <p className="text-slate-600">
                  Ordered {formatDate(order.created_at)} · {deliveryText(order)}
                </p>
                <p className="text-slate-600">{paymentText(order)}</p>
              </div>
              <p className="shrink-0 font-semibold">{formatPrice(order.total)}</p>
            </div>
          </Link>
        </li>
      ))}
    </ul>
  );
}
