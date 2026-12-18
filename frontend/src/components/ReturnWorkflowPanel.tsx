"use client";

import Link from "next/link";
import { useState } from "react";
import { formatDate, formatPrice } from "@/lib/format";
import { STATUS_LABELS } from "@/lib/orders";
import type { Evidence, WorkflowOption, WorkflowView } from "@/lib/types";
import EvidenceUploader from "./EvidenceUploader";
import ProductImage from "./ProductImage";

type Props = {
  view: WorkflowView;
  /** Only the newest step can be used; older ones stay as a record. */
  active: boolean;
  busy: boolean;
  onStep: (option: WorkflowOption) => void;
};

const cardStyle =
  "flex w-full gap-3 rounded-lg border border-slate-200 bg-white p-2 text-left text-sm enabled:hover:border-accent enabled:hover:bg-teal-50 disabled:opacity-70";

/** The return workflow's current step inside the chat: cards, buttons, photos and summary. */
export default function ReturnWorkflowPanel({ view, active, busy, onStep }: Props) {
  const disabled = !active || busy;
  return (
    <div className="space-y-2">
      {view.orders.length > 0 && (
        <ul className="space-y-2" aria-label="Your orders">
          {view.orders.map((order) => {
            const [first, ...rest] = order.items;
            return (
              <li key={order.id}>
                <button
                  type="button"
                  disabled={disabled}
                  onClick={() => onStep({ action: "select_order", value: order.id, label: order.order_ref })}
                  className={cardStyle}
                >
                  <ProductImage src={first?.product_image_url ?? null} alt="" className="h-12 w-12 shrink-0 rounded" />
                  <span className="min-w-0 flex-1">
                    <span className="block font-mono text-xs">{order.order_ref}</span>
                    <span className="block truncate font-medium">
                      {first?.product_name}
                      {rest.length > 0 && ` + ${rest.length} more`}
                    </span>
                    <span className="block text-xs text-slate-600">
                      {formatPrice(order.total)} · Ordered {formatDate(order.created_at)} ·{" "}
                      {order.delivered_at ? `Delivered ${formatDate(order.delivered_at)}` : STATUS_LABELS[order.status]}
                    </span>
                  </span>
                </button>
              </li>
            );
          })}
        </ul>
      )}

      {view.items.length > 0 && (
        <ul className="space-y-2" aria-label="Items in this order">
          {view.items.map((item) => (
            <li key={item.order_item_id}>
              <button
                type="button"
                disabled={disabled}
                onClick={() => onStep({ action: "select_item", value: item.order_item_id, label: item.product_name })}
                className={cardStyle}
              >
                <ProductImage src={item.product_image_url} alt="" className="h-12 w-12 shrink-0 rounded" />
                <span className="min-w-0 flex-1">
                  <span className="block font-medium">{item.product_name}</span>
                  <span className="block text-xs text-slate-600">
                    {item.quantity} × {formatPrice(item.unit_price)}
                  </span>
                  <span className={`block text-xs ${item.eligible ? "text-green-800" : "text-slate-600"}`}>
                    {item.summary}
                  </span>
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}

      {view.upload && active && <ChatUploader upload={view.upload} />}

      {view.summary && (
        <dl className="space-y-1 rounded-lg border border-slate-200 bg-white p-3 text-xs">
          <SummaryRow term="Order" detail={view.summary.order_ref} />
          <SummaryRow term="Product" detail={`${view.summary.product_name} × ${view.summary.quantity}`} />
          <SummaryRow term="Reason" detail={view.summary.reason} />
          {view.summary.answers.map((a) => (
            <SummaryRow key={a.id} term={a.question} detail={yesNo(a.answer)} />
          ))}
          {view.summary.comments && <SummaryRow term="Comments" detail={view.summary.comments} />}
          <SummaryRow
            term="Photos"
            detail={view.summary.photos.length ? `${view.summary.photos.length} uploaded` : "None"}
          />
          <SummaryRow term="Resolution" detail={view.summary.resolution} />
          {view.summary.refund_amount != null && (
            <SummaryRow term="Estimated refund" detail={`${formatPrice(view.summary.refund_amount)} (simulated)`} />
          )}
        </dl>
      )}

      {view.submitted && (
        <Link
          href={`/returns/${view.submitted.id}`}
          className="block rounded-lg border border-green-200 bg-green-50 p-3 text-sm text-green-900 hover:bg-green-100"
        >
          <span className="font-mono font-medium">{view.submitted.return_ref}</span> · Pending review · Track it
        </Link>
      )}

      {view.options.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {view.options.map((option) => (
            <button
              key={`${option.action}-${option.value}`}
              type="button"
              disabled={disabled}
              onClick={() => onStep(option)}
              className={
                option.action === "confirm"
                  ? "rounded-full bg-accent px-3 py-1.5 text-sm font-medium text-white enabled:hover:bg-accent-dark disabled:opacity-60"
                  : option.action === "cancel"
                    ? "rounded-full px-3 py-1.5 text-sm text-slate-600 underline enabled:hover:text-slate-900 disabled:opacity-60"
                    : "rounded-full border border-accent px-3 py-1.5 text-sm text-accent enabled:hover:bg-teal-50 disabled:opacity-60"
              }
            >
              {option.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

function yesNo(answer: string) {
  return answer === "yes" ? "Yes" : answer === "no" ? "No" : answer;
}

function SummaryRow({ term, detail }: { term: string; detail: string }) {
  return (
    <div className="flex gap-2">
      <dt className="w-28 shrink-0 text-slate-600">{term}</dt>
      <dd className="min-w-0 wrap-anywhere">{detail}</dd>
    </div>
  );
}

function ChatUploader({ upload }: { upload: NonNullable<WorkflowView["upload"]> }) {
  // The backend keeps the photos as drafts for this item; "Continue" checks them.
  const [photos, setPhotos] = useState<Evidence[]>(upload.photos);
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3">
      <EvidenceUploader
        orderItemId={upload.order_item_id}
        photos={photos}
        onChange={setPhotos}
        maxImages={upload.max_images}
        maxMb={upload.max_image_mb}
        types={upload.image_types}
        required={upload.required}
      />
    </div>
  );
}
