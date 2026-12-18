"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import { ApiError, getMyReturns } from "@/lib/api";
import { formatDate, formatPrice } from "@/lib/format";
import { REASON_LABELS, RESOLUTION_LABELS, RETURN_STATUS_LABELS, RETURN_STATUS_STYLES } from "@/lib/returns";
import { refreshUser, useUser } from "@/lib/session";
import type { ReturnStatus, ReturnSummary } from "@/lib/types";
import ErrorMessage from "./ErrorMessage";
import ProductImage from "./ProductImage";

export function ReturnStatusBadge({ status }: { status: ReturnStatus }) {
  return (
    <span className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ${RETURN_STATUS_STYLES[status]}`}>
      {RETURN_STATUS_LABELS[status]}
    </span>
  );
}

export default function ReturnList() {
  const user = useUser();
  const router = useRouter();
  const [list, setList] = useState<ReturnSummary[] | undefined>(undefined);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (user === null) router.replace("/login?next=/returns");
  }, [user, router]);

  const load = useCallback(async () => {
    try {
      setList(await getMyReturns());
      setFailed(false);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) return void refreshUser();
      setFailed(true);
    }
  }, []);

  useEffect(() => {
    if (user) void (async () => load())();
  }, [user, load]);

  if (failed) return <ErrorMessage onRetry={load}>We couldn&apos;t load your returns.</ErrorMessage>;
  if (!user || list === undefined) {
    return (
      <p role="status" className="text-slate-600">
        Loading your returns…
      </p>
    );
  }
  if (list.length === 0) {
    return (
      <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-8 text-center">
        <p className="text-slate-600">You haven&apos;t asked to return anything.</p>
        <p className="text-sm text-slate-600">
          To start a return, open a delivered order and choose &ldquo;Request a return&rdquo;.
        </p>
        <Link href="/orders" className="inline-block text-accent hover:underline">
          Your orders
        </Link>
      </div>
    );
  }

  return (
    <ul className="space-y-3">
      {list.map((ret) => {
        const [first] = ret.items;
        return (
          <li key={ret.id}>
            <Link
              href={`/returns/${ret.id}`}
              className="flex gap-4 rounded-xl border border-slate-200 bg-white p-4 hover:border-slate-300 hover:shadow-sm"
            >
              <ProductImage src={first?.product_image_url ?? null} alt="" className="h-16 w-16 shrink-0 rounded-md" />
              <div className="min-w-0 flex-1 space-y-1 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono font-medium">{ret.return_ref}</span>
                  <ReturnStatusBadge status={ret.status} />
                </div>
                <p className="truncate font-medium">
                  {first ? `${first.product_name}${first.quantity > 1 ? ` × ${first.quantity}` : ""}` : "No items"}
                </p>
                <p className="text-slate-600">
                  {REASON_LABELS[ret.reason]} · {RESOLUTION_LABELS[ret.resolution]}
                  {ret.resolution === "refund" && ` of ${formatPrice(ret.refund_amount)}`}
                </p>
                <p className="text-xs text-slate-500">
                  Requested on {formatDate(ret.created_at)} · Order {ret.order_ref}
                </p>
              </div>
            </Link>
          </li>
        );
      })}
    </ul>
  );
}
