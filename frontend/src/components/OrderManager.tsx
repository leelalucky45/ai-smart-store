"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { setAdminKey } from "@/lib/adminKey";
import { ApiError, getAdminOrder, getAdminOrders, updateOrderStatus } from "@/lib/api";
import { formatDate, formatPrice } from "@/lib/format";
import { METHOD_LABELS, STATUS_LABELS, deliveryText, paymentText } from "@/lib/orders";
import { refreshUser } from "@/lib/session";
import type { AdminOrder, AdminOrderPage, OrderStatus } from "@/lib/types";
import ErrorMessage from "./ErrorMessage";
import { StatusBadge } from "./OrderList";
import OrderTracking from "./OrderTracking";
import ProductImage from "./ProductImage";

const PAGE_SIZE = 25;
const inputStyle = "rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm";

/** Signs out when the key or session is no longer accepted. Returns true if it did. */
export function handleAuthError(error: unknown, adminKey: string) {
  if (error instanceof ApiError && error.status === 401) {
    if (adminKey) setAdminKey("");
    else void refreshUser();
    return true;
  }
  return false;
}

export default function OrderManager({ adminKey }: { adminKey: string }) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [status, setStatus] = useState<OrderStatus | "">("");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<AdminOrderPage | null>(null);
  const [failed, setFailed] = useState(false);

  const load = useCallback(async () => {
    try {
      setPage(await getAdminOrders(adminKey, { status, search, limit: PAGE_SIZE, offset }));
      setFailed(false);
    } catch (error) {
      if (!handleAuthError(error, adminKey)) setFailed(true);
    }
  }, [adminKey, status, search, offset]);

  useEffect(() => {
    if (!selectedId) void (async () => load())();
  }, [load, selectedId]);

  if (selectedId) {
    return (
      <OrderDetail adminKey={adminKey} id={selectedId} onBack={() => setSelectedId(null)} />
    );
  }

  function handleSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSearch(String(new FormData(event.currentTarget).get("search")).trim());
    setOffset(0);
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <form onSubmit={handleSearch} role="search" className="flex gap-2">
          <label className="sr-only" htmlFor="order-search">
            Search orders
          </label>
          <input
            id="order-search"
            name="search"
            type="search"
            maxLength={100}
            defaultValue={search}
            placeholder="Order ref, name or email"
            className={`${inputStyle} w-64`}
          />
          <button
            type="submit"
            className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium hover:bg-slate-100"
          >
            Search
          </button>
        </form>
        <label className="flex items-center gap-2 text-sm">
          <span>Status</span>
          <select
            value={status}
            onChange={(event) => {
              setStatus(event.target.value as OrderStatus | "");
              setOffset(0);
            }}
            className={inputStyle}
          >
            <option value="">All</option>
            {Object.entries(STATUS_LABELS).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        {page && (
          <span className="text-sm text-slate-600" role="status">
            {page.total} {page.total === 1 ? "order" : "orders"}
          </span>
        )}
      </div>

      {failed ? (
        <ErrorMessage onRetry={load}>We couldn&apos;t load the orders.</ErrorMessage>
      ) : !page ? (
        <p role="status" className="text-slate-600">
          Loading orders…
        </p>
      ) : page.orders.length === 0 ? (
        <p className="rounded-xl border border-slate-200 bg-white p-8 text-center text-slate-600">
          {search || status ? "No orders match these filters." : "No orders yet."}
        </p>
      ) : (
        <>
          <ul className="divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white">
            {page.orders.map((order) => (
              <li key={order.id}>
                <button
                  type="button"
                  onClick={() => setSelectedId(order.id)}
                  className="flex w-full flex-wrap items-center gap-x-4 gap-y-1 p-3 text-left hover:bg-slate-50"
                >
                  <span className="w-36 font-mono text-sm font-medium">{order.order_ref}</span>
                  <span className="min-w-0 flex-1 basis-48 text-sm">
                    <span className="block truncate font-medium">{order.customer_name}</span>
                    <span className="block truncate text-slate-600">{order.email}</span>
                  </span>
                  <span className="w-28 text-sm text-slate-600">{formatDate(order.created_at)}</span>
                  <span className="w-24 text-right text-sm font-medium">{formatPrice(order.total)}</span>
                  <span className="w-32 text-right">
                    <StatusBadge status={order.status} />
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {page.total > PAGE_SIZE && (
            <nav aria-label="Order pages" className="flex items-center gap-3 text-sm">
              <button
                type="button"
                disabled={offset === 0}
                onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
                className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 hover:bg-slate-100 disabled:opacity-50"
              >
                Previous
              </button>
              <span>
                {offset + 1}–{Math.min(offset + PAGE_SIZE, page.total)} of {page.total}
              </span>
              <button
                type="button"
                disabled={offset + PAGE_SIZE >= page.total}
                onClick={() => setOffset(offset + PAGE_SIZE)}
                className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 hover:bg-slate-100 disabled:opacity-50"
              >
                Next
              </button>
            </nav>
          )}
        </>
      )}
    </div>
  );
}

function OrderDetail({ adminKey, id, onBack }: { adminKey: string; id: string; onBack: () => void }) {
  const [order, setOrder] = useState<AdminOrder | null>(null);
  const [failed, setFailed] = useState(false);
  const [saving, setSaving] = useState<OrderStatus | null>(null);
  const [note, setNote] = useState("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setOrder(await getAdminOrder(adminKey, id));
      setFailed(false);
    } catch (error) {
      if (!handleAuthError(error, adminKey)) setFailed(true);
    }
  }, [adminKey, id]);

  useEffect(() => {
    void (async () => load())();
  }, [load]);

  async function changeStatus(next: OrderStatus) {
    if (!order) return;
    if (
      next === "cancelled" &&
      !window.confirm(`Cancel ${order.order_ref}? Stock goes back and any online payment is refunded.`)
    ) {
      return;
    }
    setSaving(next);
    setNotice("");
    setError("");
    try {
      setOrder(await updateOrderStatus(adminKey, order.id, next, note.trim()));
      setNote("");
      setNotice(`Marked as ${STATUS_LABELS[next].toLowerCase()}.`);
    } catch (error) {
      if (handleAuthError(error, adminKey)) return;
      const status = error instanceof ApiError ? error.status : 0;
      if (status === 403) setError("Demo mode: changes aren't saved.");
      else if (status === 409) {
        // Someone else changed it first: show where it is now.
        setError((error as ApiError).detail || "This order has moved on. Showing its latest status.");
        await load();
      } else setError("We couldn't update the order. Please try again.");
    } finally {
      setSaving(null);
    }
  }

  return (
    <div className="space-y-6">
      <button type="button" onClick={onBack} className="text-sm text-accent hover:underline">
        ← All orders
      </button>
      {failed ? (
        <ErrorMessage onRetry={load}>We couldn&apos;t load this order.</ErrorMessage>
      ) : !order ? (
        <p role="status" className="text-slate-600">
          Loading order…
        </p>
      ) : (
        <>
          <div className="flex flex-wrap items-center gap-3">
            <h2 className="font-mono text-xl font-semibold">{order.order_ref}</h2>
            <StatusBadge status={order.status} />
          </div>

          <section
            aria-labelledby="update-heading"
            className="space-y-3 rounded-xl border border-slate-200 bg-white p-6"
          >
            <h3 id="update-heading" className="text-lg font-semibold">
              Update status
            </h3>
            {order.next_statuses.length === 0 ? (
              <p className="text-sm text-slate-600">
                {STATUS_LABELS[order.status]} is a final status. Nothing more to update.
              </p>
            ) : (
              <>
                <label className="block space-y-1">
                  <span className="text-sm font-medium">Note for the customer (optional)</span>
                  <textarea
                    value={note}
                    onChange={(event) => setNote(event.target.value)}
                    maxLength={500}
                    rows={2}
                    className={`${inputStyle} w-full`}
                  />
                </label>
                <div className="flex flex-wrap gap-2">
                  {order.next_statuses.map((next) => (
                    <button
                      key={next}
                      type="button"
                      disabled={saving !== null}
                      onClick={() => changeStatus(next)}
                      className={
                        next === "cancelled"
                          ? "rounded-lg border border-red-300 bg-white px-4 py-2 text-sm font-medium text-red-700 hover:bg-red-50 disabled:opacity-60"
                          : "rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white hover:bg-accent-dark disabled:opacity-60"
                      }
                    >
                      {saving === next
                        ? "Saving…"
                        : next === "cancelled"
                          ? "Cancel order"
                          : `Mark as ${STATUS_LABELS[next].toLowerCase()}`}
                    </button>
                  ))}
                </div>
              </>
            )}
            <p role="status" className="text-sm text-accent-dark empty:hidden">
              {notice}
            </p>
            {error && (
              <p role="alert" className="text-sm text-red-700">
                {error}
              </p>
            )}
          </section>

          <section className="grid gap-4 rounded-xl border border-slate-200 bg-white p-6 text-sm sm:grid-cols-2">
            <dl className="space-y-2">
              <div>
                <dt className="text-slate-600">Customer</dt>
                <dd>
                  {order.customer_name}
                  <br />
                  <span className="break-all">{order.email}</span>
                  <br />
                  +91 {order.phone}
                </dd>
              </div>
              <div>
                <dt className="text-slate-600">Delivery address</dt>
                <dd>
                  {order.address_line1}
                  {order.address_line2 && `, ${order.address_line2}`}
                  <br />
                  {order.city}, {order.state} {order.postal_code}
                </dd>
              </div>
            </dl>
            <dl className="space-y-2">
              <div>
                <dt className="text-slate-600">Placed on</dt>
                <dd>{formatDate(order.created_at)}</dd>
              </div>
              <div>
                <dt className="text-slate-600">Delivery</dt>
                <dd>{deliveryText(order)}</dd>
              </div>
              <div>
                <dt className="text-slate-600">Payment</dt>
                <dd>
                  {METHOD_LABELS[order.payment_method]}: {paymentText(order)}
                  {order.payment_ref && (
                    <span className="block font-mono text-xs text-slate-500">{order.payment_ref}</span>
                  )}
                </dd>
              </div>
            </dl>
          </section>

          <section aria-labelledby="admin-items-heading" className="rounded-xl border border-slate-200 bg-white p-6">
            <h3 id="admin-items-heading" className="text-lg font-semibold">
              Items
            </h3>
            <ul className="divide-y divide-slate-100">
              {order.items.map((item) => (
                <li key={item.id} className="flex items-center gap-4 py-3 text-sm">
                  <ProductImage src={item.product_image_url} alt="" className="h-12 w-12 shrink-0 rounded-md" />
                  <span className="min-w-0 flex-1">
                    <span className="block font-medium">{item.product_name}</span>
                    <span className="text-slate-600">
                      {item.quantity} × {formatPrice(item.unit_price)}
                    </span>
                  </span>
                  <span className="font-medium">{formatPrice(item.line_total)}</span>
                </li>
              ))}
            </ul>
            <p className="border-t border-slate-200 pt-3 text-right text-sm">
              Subtotal {formatPrice(order.subtotal)} · Delivery{" "}
              {order.delivery_charge === 0 ? "free" : formatPrice(order.delivery_charge)} ·{" "}
              <strong>Total {formatPrice(order.total)}</strong>
            </p>
          </section>

          <OrderTracking order={order} />
        </>
      )}
    </div>
  );
}
