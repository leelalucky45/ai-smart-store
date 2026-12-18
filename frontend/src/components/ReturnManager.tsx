"use client";

import { useCallback, useEffect, useState, type FormEvent } from "react";
import { ApiError, getAdminReturn, getAdminReturns, updateReturnStatus } from "@/lib/api";
import { formatDate, formatPrice } from "@/lib/format";
import { METHOD_LABELS, STATUS_LABELS } from "@/lib/orders";
import { REASON_LABELS, RESOLUTION_LABELS, RETURN_STATUS_LABELS } from "@/lib/returns";
import type { AdminReturnDetail, AdminReturnPage, ReturnStatus } from "@/lib/types";
import { PAYMENT_STATUSES } from "./AdminFinance";
import ErrorMessage from "./ErrorMessage";
import { handleAuthError } from "./OrderManager";
import ProductImage from "./ProductImage";
import { ReturnStatusBadge } from "./ReturnList";

const PAGE_SIZE = 25;
const inputStyle = "rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm";
const sectionStyle = "rounded-xl border border-slate-200 bg-white p-6";
const timeFormat = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short" });

/** What each next status means as an action, for the buttons. */
const ACTION_LABELS: Record<ReturnStatus, string> = {
  pending_review: "Back to review",
  approved: "Approve",
  additional_info_required: "Ask for more information",
  rejected: "Reject",
  pickup_scheduled: "Schedule pickup",
  item_received: "Confirm item received",
  refund_processing: "Start refund (simulated)",
  refunded: "Complete refund (simulated)",
  replacement_processing: "Start replacement",
  replacement_shipped: "Mark replacement shipped",
  completed: "Mark completed",
};

export default function ReturnManager({ adminKey }: { adminKey: string }) {
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [status, setStatus] = useState<ReturnStatus | "">("pending_review");
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<AdminReturnPage | null>(null);
  const [failed, setFailed] = useState(false);

  const load = useCallback(async () => {
    try {
      setPage(await getAdminReturns(adminKey, { status, search, limit: PAGE_SIZE, offset }));
      setFailed(false);
    } catch (error) {
      if (!handleAuthError(error, adminKey)) setFailed(true);
    }
  }, [adminKey, status, search, offset]);

  useEffect(() => {
    if (!selectedId) void (async () => load())();
  }, [load, selectedId]);

  if (selectedId) {
    return <ReturnDetailView adminKey={adminKey} id={selectedId} onBack={() => setSelectedId(null)} />;
  }

  function handleSearch(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSearch(String(new FormData(event.currentTarget).get("search")).trim());
    setOffset(0);
  }

  const count = (s: ReturnStatus) => page?.counts[s] ?? 0;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-end gap-3">
        <form onSubmit={handleSearch} role="search" className="flex gap-2">
          <label className="sr-only" htmlFor="return-search">
            Search returns
          </label>
          <input
            id="return-search"
            name="search"
            type="search"
            maxLength={100}
            defaultValue={search}
            placeholder="Return or order ref, name or email"
            className={`${inputStyle} w-72`}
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
              setStatus(event.target.value as ReturnStatus | "");
              setOffset(0);
            }}
            className={inputStyle}
          >
            <option value="">All</option>
            {(Object.keys(RETURN_STATUS_LABELS) as ReturnStatus[]).map((value) => (
              <option key={value} value={value}>
                {RETURN_STATUS_LABELS[value]} ({count(value)})
              </option>
            ))}
          </select>
        </label>
        {page && (
          <span className="text-sm text-slate-600" role="status">
            {page.total} {page.total === 1 ? "return" : "returns"}
          </span>
        )}
      </div>

      {failed ? (
        <ErrorMessage onRetry={load}>We couldn&apos;t load the returns.</ErrorMessage>
      ) : !page ? (
        <p role="status" className="text-slate-600">
          Loading returns…
        </p>
      ) : page.returns.length === 0 ? (
        <p className="rounded-xl border border-slate-200 bg-white p-8 text-center text-slate-600">
          {search || status ? "No returns match these filters." : "No return requests yet."}
        </p>
      ) : (
        <>
          <ul className="divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white">
            {page.returns.map((ret) => (
              <li key={ret.id}>
                <button
                  type="button"
                  onClick={() => setSelectedId(ret.id)}
                  className="flex w-full flex-wrap items-center gap-x-4 gap-y-1 p-3 text-left hover:bg-slate-50"
                >
                  <span className="w-36 font-mono text-sm font-medium">{ret.return_ref}</span>
                  <span className="min-w-0 flex-1 basis-48 text-sm">
                    <span className="block truncate font-medium">
                      {ret.items[0]?.product_name ?? "No items"}
                      {ret.items[0] && ret.items[0].quantity > 1 && ` × ${ret.items[0].quantity}`}
                    </span>
                    <span className="block truncate text-slate-600">
                      {ret.customer_name} · {REASON_LABELS[ret.reason]}
                    </span>
                  </span>
                  <span className="w-28 text-sm text-slate-600">{formatDate(ret.created_at)}</span>
                  <span className="w-28 text-right text-sm">
                    {ret.resolution === "refund" ? formatPrice(ret.refund_amount) : "Replacement"}
                  </span>
                  <span className="w-44 text-right">
                    <ReturnStatusBadge status={ret.status} />
                  </span>
                </button>
              </li>
            ))}
          </ul>
          {page.total > PAGE_SIZE && (
            <nav aria-label="Return pages" className="flex items-center gap-3 text-sm">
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

function todayInIndia() {
  // "en-CA" writes dates as YYYY-MM-DD, the format date inputs use.
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Asia/Kolkata" }).format(new Date());
}

function ReturnDetailView({ adminKey, id, onBack }: { adminKey: string; id: string; onBack: () => void }) {
  const [ret, setRet] = useState<AdminReturnDetail | null>(null);
  const [failed, setFailed] = useState(false);
  const [saving, setSaving] = useState<ReturnStatus | null>(null);
  const [note, setNote] = useState("");
  const [rejection, setRejection] = useState("");
  const [pickupDate, setPickupDate] = useState(todayInIndia);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setRet(await getAdminReturn(adminKey, id));
      setFailed(false);
    } catch (error) {
      if (!handleAuthError(error, adminKey)) setFailed(true);
    }
  }, [adminKey, id]);

  useEffect(() => {
    void (async () => load())();
  }, [load]);

  async function changeStatus(next: ReturnStatus) {
    if (!ret) return;
    setNotice("");
    setError("");
    if (next === "rejected" && !rejection.trim()) return setError("Please give the customer a reason for the rejection.");
    if (next === "additional_info_required" && !note.trim()) {
      return setError("Please write what information you need in the note for the customer.");
    }
    if (next === "refunded" && !window.confirm(`Complete the simulated refund of ${formatPrice(ret.refund_amount)}?`)) {
      return;
    }
    setSaving(next);
    try {
      setRet(
        await updateReturnStatus(adminKey, ret.id, {
          status: next,
          note: note.trim(),
          ...(next === "rejected" ? { rejection_reason: rejection.trim() } : {}),
          ...(next === "pickup_scheduled" ? { pickup_date: pickupDate } : {}),
        }),
      );
      setNote("");
      setRejection("");
      setNotice(`Marked as ${RETURN_STATUS_LABELS[next].toLowerCase()}.`);
    } catch (error) {
      if (handleAuthError(error, adminKey)) return;
      const status = error instanceof ApiError ? error.status : 0;
      if (status === 403) setError("Demo mode: changes aren't saved.");
      else if (status === 409 || status === 422) {
        setError((error as ApiError).detail || "This return has moved on. Showing its latest status.");
        if (status === 409) await load();
      } else setError("We couldn't update the return. Please try again.");
    } finally {
      setSaving(null);
    }
  }

  if (failed) return <ErrorMessage onRetry={load}>We couldn&apos;t load this return.</ErrorMessage>;
  if (!ret) {
    return (
      <p role="status" className="text-slate-600">
        Loading return…
      </p>
    );
  }

  const eligibility = ret.eligibility as {
    summary?: string;
    return_deadline?: string;
    days_left?: number;
    return_window_days?: number;
    evidence_required?: number;
    checked_at?: string;
  };
  const canReject = ret.next_statuses.includes("rejected");
  const canSchedule = ret.next_statuses.includes("pickup_scheduled");

  return (
    <div className="space-y-6">
      <button type="button" onClick={onBack} className="text-sm text-accent hover:underline">
        ← All returns
      </button>
      <div className="flex flex-wrap items-center gap-3">
        <h2 className="font-mono text-xl font-semibold">{ret.return_ref}</h2>
        <ReturnStatusBadge status={ret.status} />
        <span className="text-sm text-slate-600">
          Submitted {ret.channel === "chat" ? "through the chatbot" : "with the return form"} on{" "}
          {formatDate(ret.created_at)}
        </span>
      </div>

      <section aria-labelledby="decision-heading" className={`${sectionStyle} space-y-3`}>
        <h3 id="decision-heading" className="text-lg font-semibold">
          Decision
        </h3>
        {ret.next_statuses.length === 0 ? (
          <p className="text-sm text-slate-600">
            {RETURN_STATUS_LABELS[ret.status]} is a final status. Nothing more to update.
          </p>
        ) : (
          <>
            {ret.status === "pending_review" && (
              <p className="rounded-md bg-amber-50 p-3 text-sm text-amber-900">
                Review the answers and photos below before deciding. The store&apos;s rules checked the dates and
                policy; whether the claim is genuine is your call. The AI assistant never approves returns.
              </p>
            )}
            <label className="block space-y-1">
              <span className="text-sm font-medium">
                Note for the customer {ret.next_statuses.includes("additional_info_required") ? "" : "(optional)"}
              </span>
              <textarea
                value={note}
                onChange={(event) => setNote(event.target.value)}
                maxLength={1000}
                rows={2}
                placeholder={
                  ret.next_statuses.includes("additional_info_required")
                    ? "Required when asking for more information, e.g. “Please send a photo of the serial number.”"
                    : ""
                }
                className={`${inputStyle} w-full`}
              />
            </label>
            {canReject && (
              <label className="block space-y-1">
                <span className="text-sm font-medium">Reason for rejecting (needed to reject; shown to the customer)</span>
                <textarea
                  value={rejection}
                  onChange={(event) => setRejection(event.target.value)}
                  maxLength={1000}
                  rows={2}
                  className={`${inputStyle} w-full`}
                />
              </label>
            )}
            {canSchedule && (
              <label className="flex items-center gap-2 text-sm">
                <span className="font-medium">Pickup date</span>
                <input
                  type="date"
                  value={pickupDate}
                  min={todayInIndia()}
                  onChange={(event) => setPickupDate(event.target.value)}
                  className={inputStyle}
                />
              </label>
            )}
            <div className="flex flex-wrap gap-2">
              {ret.next_statuses.map((next) => (
                <button
                  key={next}
                  type="button"
                  disabled={saving !== null}
                  onClick={() => void changeStatus(next)}
                  className={
                    next === "rejected"
                      ? "rounded-lg border border-red-300 bg-white px-4 py-2 text-sm font-medium text-red-700 hover:bg-red-50 disabled:opacity-60"
                      : next === "additional_info_required"
                        ? "rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium hover:bg-slate-100 disabled:opacity-60"
                        : "rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white hover:bg-accent-dark disabled:opacity-60"
                  }
                >
                  {saving === next
                    ? "Saving…"
                    : next === "pickup_scheduled" && ret.status === "pickup_scheduled"
                      ? "Reschedule pickup"
                      : ACTION_LABELS[next]}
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

      <section className={`${sectionStyle} grid gap-4 text-sm sm:grid-cols-2`}>
        <dl className="space-y-2">
          <div>
            <dt className="text-slate-600">Customer</dt>
            <dd>
              {ret.customer_name}
              <br />
              <span className="break-all">{ret.email}</span>
              <br />
              +91 {ret.phone}
            </dd>
          </div>
          <div>
            <dt className="text-slate-600">Order</dt>
            <dd>
              <span className="font-mono">{ret.order_ref}</span> · {STATUS_LABELS[ret.order_status]} · placed{" "}
              {formatDate(ret.ordered_at)}
              {ret.delivered_at && `, delivered ${formatDate(ret.delivered_at)}`}
            </dd>
          </div>
          <div>
            <dt className="text-slate-600">Payment</dt>
            <dd>
              {METHOD_LABELS[ret.payment_method]} ·{" "}
              {ret.payment_status ? (PAYMENT_STATUSES[ret.payment_status] ?? ret.payment_status) : "No payment"} · order total{" "}
              {formatPrice(ret.order_total)}
            </dd>
          </div>
        </dl>
        <dl className="space-y-2">
          <div>
            <dt className="text-slate-600">Reason</dt>
            <dd className="font-medium">{REASON_LABELS[ret.reason]}</dd>
          </div>
          <div>
            <dt className="text-slate-600">Requested resolution</dt>
            <dd>
              {RESOLUTION_LABELS[ret.resolution]}
              {ret.resolution === "refund" &&
                ` of ${formatPrice(ret.refund_amount)} (item price × quantity; delivery not refunded)`}
            </dd>
          </div>
          {ret.pickup_date && (
            <div>
              <dt className="text-slate-600">Pickup date</dt>
              <dd>{formatDate(ret.pickup_date)}</dd>
            </div>
          )}
          {ret.rejection_reason && (
            <div>
              <dt className="text-slate-600">Rejection reason</dt>
              <dd>{ret.rejection_reason}</dd>
            </div>
          )}
        </dl>
      </section>

      <section aria-labelledby="return-items-heading" className={sectionStyle}>
        <h3 id="return-items-heading" className="text-lg font-semibold">
          Product
        </h3>
        <ul className="divide-y divide-slate-100">
          {ret.items.map((item) => (
            <li key={item.order_item_id} className="flex items-center gap-4 py-3 text-sm">
              <ProductImage src={item.product_image_url} alt="" className="h-12 w-12 shrink-0 rounded-md" />
              <span className="min-w-0 flex-1">
                <span className="block font-medium">{item.product_name}</span>
                <span className="text-slate-600">
                  Returning {item.quantity} × {formatPrice(item.unit_price)}
                </span>
              </span>
            </li>
          ))}
        </ul>
      </section>

      <section aria-labelledby="eligibility-heading" className={`${sectionStyle} space-y-2 text-sm`}>
        <h3 id="eligibility-heading" className="text-lg font-semibold">
          Eligibility check at submission
        </h3>
        <p>{eligibility.summary ?? ret.eligibility_summary}</p>
        <p className="text-slate-600">
          {eligibility.return_window_days != null && `${eligibility.return_window_days}-day window`}
          {eligibility.return_deadline && ` · deadline ${formatDate(eligibility.return_deadline)}`}
          {eligibility.evidence_required ? " · photo required for this reason" : ""}
          {eligibility.checked_at && ` · checked ${timeFormat.format(new Date(eligibility.checked_at))}`}
        </p>
        {ret.return_policy && <p className="text-slate-600">Policy: {ret.return_policy}</p>}
      </section>

      <section aria-labelledby="answers-heading" className={`${sectionStyle} space-y-3 text-sm`}>
        <h3 id="answers-heading" className="text-lg font-semibold">
          Customer&apos;s answers
        </h3>
        {ret.answers.length === 0 && !ret.comments && <p className="text-slate-600">No answers.</p>}
        <dl className="grid gap-2 sm:grid-cols-[16rem_1fr]">
          {ret.answers.map((a) => (
            <div key={a.id} className="contents">
              <dt className="text-slate-600">{a.question}</dt>
              <dd>{a.answer === "yes" ? "Yes" : a.answer === "no" ? "No" : a.answer}</dd>
            </div>
          ))}
          {ret.comments && (
            <>
              <dt className="text-slate-600">Comments</dt>
              <dd className="whitespace-pre-line">{ret.comments}</dd>
            </>
          )}
        </dl>
      </section>

      <section aria-labelledby="evidence-heading" className={sectionStyle}>
        <h3 id="evidence-heading" className="mb-3 text-lg font-semibold">
          Photo evidence
        </h3>
        {ret.evidence.length === 0 ? (
          <p className="text-sm text-slate-600">No photos were uploaded.</p>
        ) : (
          <ul className="flex flex-wrap gap-3">
            {ret.evidence.map((photo, index) => (
              <li key={photo.id}>
                {photo.url ? (
                  <a href={photo.url} target="_blank" rel="noreferrer" className="block">
                    {/* A signed link that expires after a few minutes. */}
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img
                      src={photo.url}
                      alt={`Evidence photo ${index + 1}`}
                      className="h-40 w-40 rounded-md border border-slate-200 object-cover"
                    />
                  </a>
                ) : (
                  <div className="flex h-40 w-40 items-center justify-center rounded-md bg-slate-100 p-2 text-center text-xs text-slate-500">
                    Photo hidden (demo mode or unavailable)
                  </div>
                )}
              </li>
            ))}
          </ul>
        )}
        <p className="mt-2 text-xs text-slate-500">
          Photos are stored privately. Links expire after 10 minutes; reload the page for new ones.
        </p>
      </section>

      {ret.refunds.length > 0 && (
        <section aria-labelledby="refunds-heading" className={`${sectionStyle} text-sm`}>
          <h3 id="refunds-heading" className="mb-2 text-lg font-semibold">
            Refund (simulated)
          </h3>
          {ret.refunds.map((refund) => (
            <p key={refund.refund_ref}>
              <span className="font-mono">{refund.refund_ref}</span> · {formatPrice(refund.amount)} ·{" "}
              {refund.status === "completed" && refund.completed_at
                ? `completed ${formatDate(refund.completed_at)}`
                : refund.status}
            </p>
          ))}
        </section>
      )}

      <section aria-labelledby="return-history-heading" className={sectionStyle}>
        <h3 id="return-history-heading" className="mb-3 text-lg font-semibold">
          History
        </h3>
        <ol className="space-y-3 border-l-2 border-slate-200 pl-4 text-sm">
          {ret.history.map((event) => (
            <li key={`${event.to_status}-${event.created_at}`}>
              <p className="font-medium">
                {RETURN_STATUS_LABELS[event.to_status]}{" "}
                <span className="font-normal text-slate-600">
                  by the {event.actor === "customer" ? "customer" : "store"}
                </span>
              </p>
              <p className="text-slate-600">{timeFormat.format(new Date(event.created_at))}</p>
              {event.note && <p className="whitespace-pre-line">{event.note}</p>}
            </li>
          ))}
        </ol>
      </section>
    </div>
  );
}
