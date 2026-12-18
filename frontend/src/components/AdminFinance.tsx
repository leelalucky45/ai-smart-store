"use client";

import { useCallback, useEffect, useState } from "react";
import { getAdminPayments, getAdminRefunds } from "@/lib/api";
import { formatDate, formatPrice } from "@/lib/format";
import { METHOD_LABELS } from "@/lib/orders";
import type { AdminPayment, AdminRefund } from "@/lib/types";
import ErrorMessage from "./ErrorMessage";
import { handleAuthError } from "./OrderManager";

const PAGE_SIZE = 25;
const inputStyle = "rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm";

export const PAYMENT_STATUSES: Record<string, string> = {
  pending: "Pending (cash on delivery)",
  succeeded: "Succeeded",
  failed: "Failed",
  refunded: "Refunded",
  partially_refunded: "Partly refunded",
};
const REFUND_STATUSES: Record<string, string> = {
  processing: "Processing",
  completed: "Completed",
  failed: "Failed",
};

type Page<T> = { rows: T[]; total: number };

/** A list from the admin API with a status filter and pages. */
function usePagedList<T>(
  adminKey: string,
  fetchPage: (key: string, filters: { status?: string; limit: number; offset: number }) => Promise<Page<T>>,
) {
  const [status, setStatus] = useState("");
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<Page<T> | null>(null);
  const [failed, setFailed] = useState(false);

  const load = useCallback(async () => {
    try {
      setPage(await fetchPage(adminKey, { status, limit: PAGE_SIZE, offset }));
      setFailed(false);
    } catch (error) {
      if (!handleAuthError(error, adminKey)) setFailed(true);
    }
  }, [adminKey, status, offset, fetchPage]);

  useEffect(() => {
    void (async () => load())();
  }, [load]);

  return { status, setStatus: (s: string) => (setStatus(s), setOffset(0)), offset, setOffset, page, failed, load };
}

async function fetchPayments(key: string, filters: { status?: string; limit: number; offset: number }) {
  const page = await getAdminPayments(key, filters);
  return { rows: page.payments, total: page.total };
}

async function fetchRefunds(key: string, filters: { status?: string; limit: number; offset: number }) {
  const page = await getAdminRefunds(key, filters);
  return { rows: page.refunds, total: page.total };
}

export function PaymentList({ adminKey }: { adminKey: string }) {
  const list = usePagedList<AdminPayment>(adminKey, fetchPayments);
  return (
    <ListFrame name="payments" statuses={PAYMENT_STATUSES} list={list} note="All payments are simulated: no money moves.">
      <table className="w-full text-left text-sm">
        <thead className="border-b border-slate-200 text-slate-600">
          <tr>
            <th scope="col" className="p-3 font-medium">Payment</th>
            <th scope="col" className="p-3 font-medium">Order</th>
            <th scope="col" className="p-3 font-medium">Customer</th>
            <th scope="col" className="p-3 font-medium">Method</th>
            <th scope="col" className="p-3 text-right font-medium">Amount</th>
            <th scope="col" className="p-3 font-medium">Status</th>
            <th scope="col" className="p-3 font-medium">Date</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {list.page?.rows.map((p) => (
            <tr key={p.id}>
              <td className="p-3 font-mono text-xs">{p.transaction_ref}</td>
              <td className="p-3 font-mono text-xs">{p.order_ref ?? "No order"}</td>
              <td className="p-3">{p.customer_name}</td>
              <td className="p-3">{METHOD_LABELS[p.method]}</td>
              <td className="p-3 text-right">{formatPrice(p.amount)}</td>
              <td className="p-3">
                {PAYMENT_STATUSES[p.status] ?? p.status}
                {p.failure_reason && <span className="block text-xs text-slate-500">{p.failure_reason}</span>}
              </td>
              <td className="p-3 whitespace-nowrap">{formatDate(p.created_at)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </ListFrame>
  );
}

export function RefundList({ adminKey }: { adminKey: string }) {
  const list = usePagedList<AdminRefund>(adminKey, fetchRefunds);
  return (
    <ListFrame
      name="refunds"
      statuses={REFUND_STATUSES}
      list={list}
      note="Refunds are simulated. They are created and completed from the Returns tab."
    >
      <table className="w-full text-left text-sm">
        <thead className="border-b border-slate-200 text-slate-600">
          <tr>
            <th scope="col" className="p-3 font-medium">Refund</th>
            <th scope="col" className="p-3 font-medium">Return</th>
            <th scope="col" className="p-3 font-medium">Order</th>
            <th scope="col" className="p-3 font-medium">Customer</th>
            <th scope="col" className="p-3 text-right font-medium">Amount</th>
            <th scope="col" className="p-3 font-medium">Status</th>
            <th scope="col" className="p-3 font-medium">Started</th>
            <th scope="col" className="p-3 font-medium">Completed</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">
          {list.page?.rows.map((r) => (
            <tr key={r.id}>
              <td className="p-3 font-mono text-xs">{r.refund_ref}</td>
              <td className="p-3 font-mono text-xs">{r.return_ref}</td>
              <td className="p-3 font-mono text-xs">{r.order_ref}</td>
              <td className="p-3">{r.customer_name}</td>
              <td className="p-3 text-right">{formatPrice(r.amount)}</td>
              <td className="p-3">{REFUND_STATUSES[r.status]}</td>
              <td className="p-3 whitespace-nowrap">{formatDate(r.created_at)}</td>
              <td className="p-3 whitespace-nowrap">{r.completed_at ? formatDate(r.completed_at) : "—"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </ListFrame>
  );
}

type FrameProps<T> = {
  name: string;
  statuses: Record<string, string>;
  list: ReturnType<typeof usePagedList<T>>;
  note: string;
  children: React.ReactNode;
};

function ListFrame<T>({ name, statuses, list, note, children }: FrameProps<T>) {
  const { page, failed, load, status, setStatus, offset, setOffset } = list;
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <label className="flex items-center gap-2 text-sm">
          <span>Status</span>
          <select value={status} onChange={(event) => setStatus(event.target.value)} className={inputStyle}>
            <option value="">All</option>
            {Object.entries(statuses).map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        {page && (
          <span className="text-sm text-slate-600" role="status">
            {page.total} {page.total === 1 ? name.slice(0, -1) : name}
          </span>
        )}
        <span className="text-sm text-slate-600">{note}</span>
      </div>
      {failed ? (
        <ErrorMessage onRetry={load}>We couldn&apos;t load the {name}.</ErrorMessage>
      ) : !page ? (
        <p role="status" className="text-slate-600">
          Loading {name}…
        </p>
      ) : page.rows.length === 0 ? (
        <p className="rounded-xl border border-slate-200 bg-white p-8 text-center text-slate-600">
          {status ? `No ${name} with this status.` : `No ${name} yet.`}
        </p>
      ) : (
        <>
          <div className="overflow-x-auto rounded-xl border border-slate-200 bg-white">{children}</div>
          {page.total > PAGE_SIZE && (
            <nav aria-label={`${name} pages`} className="flex items-center gap-3 text-sm">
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
