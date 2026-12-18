"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ApiError, getMyReturn } from "@/lib/api";
import { formatDate, formatPrice } from "@/lib/format";
import {
  REASON_LABELS,
  RESOLUTION_LABELS,
  RETURN_STATUS_HELP,
  RETURN_STATUS_LABELS,
} from "@/lib/returns";
import { refreshUser, useUser } from "@/lib/session";
import type { ReturnDetail } from "@/lib/types";
import ErrorMessage from "./ErrorMessage";
import ProductImage from "./ProductImage";
import ReturnInfoForm from "./ReturnInfoForm";
import { ReturnStatusBadge } from "./ReturnList";

const timeFormat = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeStyle: "short" });

export default function ReturnView({ id, justSubmitted }: { id: string; justSubmitted: boolean }) {
  const user = useUser();
  const router = useRouter();
  // undefined = loading, null = not found (or not this customer's).
  const [ret, setRet] = useState<ReturnDetail | null | undefined>(undefined);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (user === null) router.replace(`/login?next=/returns/${encodeURIComponent(id)}`);
  }, [user, router, id]);

  const load = useCallback(async () => {
    try {
      setRet(await getMyReturn(id));
      setFailed(false);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) return void refreshUser();
      setFailed(true);
    }
  }, [id]);

  useEffect(() => {
    if (user) void (async () => load())();
  }, [user, load]);

  if (failed) return <ErrorMessage onRetry={load}>We couldn&apos;t load this return.</ErrorMessage>;
  if (!user || ret === undefined) {
    return (
      <p role="status" className="text-slate-600">
        Loading your return…
      </p>
    );
  }
  if (ret === null) {
    return (
      <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-8 text-center">
        <p className="text-slate-600">We couldn&apos;t find this return in your account.</p>
        <Link href="/returns" className="inline-block text-accent hover:underline">
          Your returns
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      {justSubmitted && (
        <div role="status" className="rounded-xl border border-green-200 bg-green-50 p-5 text-green-900">
          <p className="text-lg font-semibold">Your return request has been submitted.</p>
          <p className="text-sm">
            Your return reference is <strong>{ret.return_ref}</strong>. Our team will review it; nothing has
            been approved automatically.
          </p>
        </div>
      )}

      <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-6">
        <div className="flex flex-wrap items-center gap-3">
          <span className="font-mono text-lg font-medium">{ret.return_ref}</span>
          <ReturnStatusBadge status={ret.status} />
        </div>
        <p className="text-sm text-slate-700">{RETURN_STATUS_HELP[ret.status]}</p>
        {ret.status === "rejected" && ret.rejection_reason && (
          <p className="rounded-md bg-red-50 p-3 text-sm text-red-900">
            <span className="font-medium">Reason:</span> {ret.rejection_reason}
          </p>
        )}
        {ret.pickup_date && (
          <p className="text-sm">
            <span className="font-medium">Pickup date:</span> {formatDate(ret.pickup_date)}
          </p>
        )}
      </section>

      {ret.status === "additional_info_required" && <ReturnInfoForm ret={ret} onAnswered={setRet} />}

      {ret.refunds.map((refund) => (
        <p key={refund.refund_ref} className="rounded-xl border border-green-200 bg-green-50 p-4 text-sm text-green-900">
          Refund <span className="font-mono">{refund.refund_ref}</span> of {formatPrice(refund.amount)}{" "}
          {refund.status === "completed" && refund.completed_at
            ? `was completed on ${formatDate(refund.completed_at)}.`
            : "is being processed."}{" "}
          This is a demo store: no real money moves.
        </p>
      ))}

      <section aria-labelledby="history-heading" className="rounded-xl border border-slate-200 bg-white p-6">
        <h2 id="history-heading" className="mb-3 text-lg font-semibold">
          Progress
        </h2>
        <ol className="space-y-3 border-l-2 border-slate-200 pl-4">
          {ret.history.map((event) => (
            <li key={`${event.to_status}-${event.created_at}`} className="text-sm">
              <p className="font-medium">
                {RETURN_STATUS_LABELS[event.to_status]}
                {event.actor === "customer" && event.from_status && (
                  <span className="font-normal text-slate-600"> · your answer</span>
                )}
              </p>
              <p className="text-slate-600">{timeFormat.format(new Date(event.created_at))}</p>
              {event.note && <p className="text-slate-600">{event.note}</p>}
            </li>
          ))}
        </ol>
      </section>

      <section aria-labelledby="details-heading" className="space-y-4 rounded-xl border border-slate-200 bg-white p-6">
        <h2 id="details-heading" className="text-lg font-semibold">
          Details
        </h2>
        <ul className="divide-y divide-slate-100">
          {ret.items.map((item) => (
            <li key={item.order_item_id} className="flex gap-4 py-2">
              <ProductImage src={item.product_image_url} alt="" className="h-16 w-16 shrink-0 rounded-md" />
              <div className="text-sm">
                <p className="font-medium">{item.product_name}</p>
                <p className="text-slate-600">
                  Returning {item.quantity} × {formatPrice(item.unit_price)}
                </p>
              </div>
            </li>
          ))}
        </ul>
        <dl className="grid gap-3 text-sm sm:grid-cols-[12rem_1fr]">
          <dt className="text-slate-600">Order</dt>
          <dd>
            <Link href={`/orders/${ret.order_id}`} className="font-mono text-accent hover:underline">
              {ret.order_ref}
            </Link>
          </dd>
          <dt className="text-slate-600">Requested on</dt>
          <dd>{formatDate(ret.created_at)}</dd>
          <dt className="text-slate-600">Reason</dt>
          <dd>{REASON_LABELS[ret.reason]}</dd>
          {ret.answers.map((a) => (
            <div key={a.id} className="contents">
              <dt className="text-slate-600">{a.question}</dt>
              <dd>{a.answer === "yes" ? "Yes" : a.answer === "no" ? "No" : a.answer}</dd>
            </div>
          ))}
          <dt className="text-slate-600">Comments</dt>
          <dd className="whitespace-pre-line">{ret.comments || "None"}</dd>
          <dt className="text-slate-600">Resolution</dt>
          <dd>{RESOLUTION_LABELS[ret.resolution]}</dd>
          {ret.resolution === "refund" && (
            <>
              <dt className="text-slate-600">Refund amount</dt>
              <dd>{formatPrice(ret.refund_amount)} (simulated; delivery isn&apos;t refunded)</dd>
            </>
          )}
          <dt className="text-slate-600">Eligibility when submitted</dt>
          <dd>{ret.eligibility_summary}</dd>
          {ret.return_policy && (
            <>
              <dt className="text-slate-600">Return policy</dt>
              <dd>{ret.return_policy}</dd>
            </>
          )}
        </dl>
      </section>

      {ret.evidence.length > 0 && (
        <section aria-labelledby="photos-heading" className="rounded-xl border border-slate-200 bg-white p-6">
          <h2 id="photos-heading" className="mb-3 text-lg font-semibold">
            Your photos
          </h2>
          <ul className="flex flex-wrap gap-3">
            {ret.evidence.map((photo, index) => (
              <li key={photo.id}>
                {photo.url ? (
                  <a href={photo.url} target="_blank" rel="noreferrer" className="block">
                    {/* A signed link that expires after a few minutes. */}
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={photo.url} alt={`Photo ${index + 1}`} className="h-28 w-28 rounded-md object-cover" />
                  </a>
                ) : (
                  <div className="flex h-28 w-28 items-center justify-center rounded-md bg-slate-100 text-xs text-slate-500">
                    Preview unavailable
                  </div>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}

      <div className="flex flex-wrap gap-x-6 gap-y-2">
        <Link href="/returns" className="text-accent hover:underline">
          All your returns
        </Link>
        <Link href="/returns-policy" className="text-accent hover:underline">
          Return policy
        </Link>
      </div>
    </div>
  );
}
