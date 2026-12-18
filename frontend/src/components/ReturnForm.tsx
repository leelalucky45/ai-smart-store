"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";
import {
  ApiError,
  checkReturn,
  getDraftEvidence,
  getReturnEligibility,
  getReturnPolicy,
  submitReturn,
} from "@/lib/api";
import { formatDate, formatPrice } from "@/lib/format";
import { REASON_LABELS, RESOLUTION_LABELS } from "@/lib/returns";
import { refreshUser, useUser } from "@/lib/session";
import type {
  Evidence,
  ItemEligibility,
  Resolution,
  ReturnPolicyOverview,
  ReturnQuestion,
  ReturnReason,
} from "@/lib/types";
import ErrorMessage from "./ErrorMessage";
import EvidenceUploader from "./EvidenceUploader";
import { inputStyle } from "./LoginForm";
import ReturnEligibilityNote from "./ReturnEligibilityNote";

type Draft = {
  quantity: number;
  reason: ReturnReason | "";
  answers: Record<string, string>;
  comments: string;
  resolution: Resolution | "";
};

const EMPTY: Draft = { quantity: 1, reason: "", answers: {}, comments: "", resolution: "" };

// The form is kept in this tab's session storage, so a refresh doesn't lose it.
// Photos are already saved on the server as drafts for this item.
function draftKey(itemId: string) {
  return `return-draft:${itemId}`;
}

function loadDraft(itemId: string): Draft {
  try {
    const saved = sessionStorage.getItem(draftKey(itemId));
    return saved ? { ...EMPTY, ...(JSON.parse(saved) as Partial<Draft>) } : EMPTY;
  } catch {
    return EMPTY;
  }
}

const optionStyle =
  "flex cursor-pointer items-center gap-2 rounded-lg border border-slate-200 px-3 py-2 text-sm has-[:checked]:border-accent has-[:checked]:bg-teal-50";
const sectionStyle = "space-y-4 rounded-xl border border-slate-200 bg-white p-6";

export default function ReturnForm({ orderId, itemId }: { orderId: string; itemId: string }) {
  const user = useUser();
  const router = useRouter();
  // undefined = loading, null = not found (or not this customer's).
  const [item, setItem] = useState<ItemEligibility | null | undefined>(undefined);
  const [policy, setPolicy] = useState<ReturnPolicyOverview | null>(null);
  const [photos, setPhotos] = useState<Evidence[]>([]);
  const [failed, setFailed] = useState(false);
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [step, setStep] = useState<"form" | "review">("form");
  const [problems, setProblems] = useState<string[]>([]);
  const [checked, setChecked] = useState<ItemEligibility | null>(null);
  const [busy, setBusy] = useState(false);
  // One key per review, so a double click can't submit two requests.
  const [submitKey, setSubmitKey] = useState("");

  const here = `/returns/new?order=${encodeURIComponent(orderId)}&item=${encodeURIComponent(itemId)}`;
  useEffect(() => {
    if (user === null) router.replace(`/login?next=${encodeURIComponent(here)}`);
  }, [user, router, here]);

  const load = useCallback(async () => {
    try {
      const [eligibility, overview, drafts] = await Promise.all([
        getReturnEligibility(orderId),
        getReturnPolicy(),
        getDraftEvidence(itemId),
      ]);
      setItem(eligibility.items.find((i) => i.order_item_id === itemId) ?? null);
      setPolicy(overview);
      setPhotos(drafts);
      setDraft(loadDraft(itemId));
      setFailed(false);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) return void refreshUser();
      if (error instanceof ApiError && [404, 422].includes(error.status)) return setItem(null);
      setFailed(true);
    }
  }, [orderId, itemId]);

  useEffect(() => {
    if (user) void (async () => load())();
  }, [user, load]);

  useEffect(() => {
    if (item) sessionStorage.setItem(draftKey(itemId), JSON.stringify(draft));
  }, [draft, item, itemId]);

  if (failed) return <ErrorMessage onRetry={load}>We couldn&apos;t load this return.</ErrorMessage>;
  if (!user || item === undefined || (item && !policy)) {
    return (
      <p role="status" className="text-slate-600">
        Loading…
      </p>
    );
  }
  if (item === null) {
    return (
      <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-8 text-center">
        <p className="text-slate-600">We couldn&apos;t find this item in your orders.</p>
        <Link href="/orders" className="inline-block text-accent hover:underline">
          Your orders
        </Link>
      </div>
    );
  }

  const header = (
    <section className={sectionStyle} aria-label="Item to return">
      <div className="text-sm">
        <p className="font-medium">{item.product_name}</p>
        <p className="text-slate-600">
          Order <span className="font-mono">{item.order_ref}</span> · {item.ordered_quantity} ×{" "}
          {formatPrice(item.unit_price)}
          {item.delivered_at && ` · Delivered on ${formatDate(item.delivered_at)}`}
        </p>
        <ReturnEligibilityNote item={item} />
        {item.return_policy && (
          <p className="mt-2 text-slate-600">
            <span className="font-medium text-slate-800">Return policy:</span> {item.return_policy}
          </p>
        )}
      </div>
    </section>
  );

  if (!item.eligible || !policy) {
    return (
      <div className="space-y-6">
        {header}
        <p className="text-sm text-slate-600">
          If you think this is wrong, please contact our support team with your order reference.
        </p>
        <Link href={`/orders/${item.order_id}`} className="text-accent hover:underline">
          Back to your order
        </Link>
      </div>
    );
  }

  const reasonInfo = policy.reasons.find((r) => r.code === draft.reason);
  const questions: ReturnQuestion[] = draft.reason ? policy.questions[draft.reason] : [];
  const photosNeeded = reasonInfo?.evidence_required ? 1 : 0;
  const update = (changes: Partial<Draft>) => {
    setDraft((current) => ({ ...current, ...changes }));
    setProblems([]);
  };
  const setAnswer = (id: string, value: string) => update({ answers: { ...draft.answers, [id]: value } });
  const estimatedRefund = item.unit_price * draft.quantity;

  async function review(event: React.FormEvent) {
    event.preventDefault();
    if (!item || !draft.reason || !draft.resolution) {
      return setProblems(["Please choose a reason and how you'd like it resolved."]);
    }
    setBusy(true);
    try {
      const result = await checkReturn({
        order_item_id: item.order_item_id,
        quantity: draft.quantity,
        reason: draft.reason,
        comments: draft.comments,
        answers: draft.answers,
        resolution: draft.resolution,
        evidence_count: photos.length,
      });
      if (!result.eligible) return setProblems(result.problems.map((p) => p.message));
      setChecked(result);
      setSubmitKey(crypto.randomUUID());
      setStep("review");
      window.scrollTo({ top: 0 });
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) return void refreshUser();
      setProblems(["We couldn't check your request. Please try again."]);
    } finally {
      setBusy(false);
    }
  }

  async function submit() {
    if (!item || !draft.reason || !draft.resolution) return;
    setBusy(true);
    setProblems([]);
    try {
      const created = await submitReturn({
        idempotency_key: submitKey,
        order_item_id: item.order_item_id,
        quantity: draft.quantity,
        reason: draft.reason,
        comments: draft.comments,
        answers: draft.answers,
        resolution: draft.resolution,
        evidence_ids: photos.map((p) => p.id),
      });
      sessionStorage.removeItem(draftKey(itemId));
      router.push(`/returns/${created.id}?submitted=1`);
    } catch (error) {
      setBusy(false);
      if (error instanceof ApiError && error.status === 401) return void refreshUser();
      setStep("form");
      setProblems([
        error instanceof ApiError && error.detail
          ? error.detail
          : "We couldn't submit your request. Please try again.",
      ]);
    }
  }

  const problemList = problems.length > 0 && (
    <div role="alert" className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-900">
      <ul className="list-inside list-disc space-y-1">
        {problems.map((p) => (
          <li key={p}>{p}</li>
        ))}
      </ul>
    </div>
  );

  if (step === "review" && checked) {
    const visibleAnswers = questions.filter((q) => draft.answers[q.id]);
    return (
      <div className="space-y-6">
        <section className={sectionStyle} aria-labelledby="review-heading">
          <h2 id="review-heading" className="text-lg font-semibold">
            Check your return request
          </h2>
          <p className="text-sm text-slate-600">Nothing is sent until you press Submit.</p>
          <dl className="grid gap-3 text-sm sm:grid-cols-[12rem_1fr]">
            <dt className="text-slate-600">Order</dt>
            <dd className="font-mono">{item.order_ref}</dd>
            <dt className="text-slate-600">Product</dt>
            <dd>{item.product_name}</dd>
            <dt className="text-slate-600">Quantity</dt>
            <dd>{draft.quantity}</dd>
            <dt className="text-slate-600">Reason</dt>
            <dd>{draft.reason && REASON_LABELS[draft.reason]}</dd>
            {visibleAnswers.map((q) => (
              <div key={q.id} className="contents">
                <dt className="text-slate-600">{q.text}</dt>
                <dd>{answerText(q, draft.answers[q.id])}</dd>
              </div>
            ))}
            <dt className="text-slate-600">Comments</dt>
            <dd className="whitespace-pre-line">{draft.comments.trim() || "None"}</dd>
            <dt className="text-slate-600">Photos</dt>
            <dd>
              {photos.length === 0 ? (
                "None"
              ) : (
                <ul className="flex flex-wrap gap-2">
                  {photos.map((photo, index) => (
                    <li key={photo.id}>
                      {photo.url ? (
                        // eslint-disable-next-line @next/next/no-img-element
                        <img src={photo.url} alt={`Photo ${index + 1}`} className="h-16 w-16 rounded object-cover" />
                      ) : (
                        `Photo ${index + 1}`
                      )}
                    </li>
                  ))}
                </ul>
              )}
            </dd>
            <dt className="text-slate-600">Resolution</dt>
            <dd>{draft.resolution && RESOLUTION_LABELS[draft.resolution]}</dd>
            {draft.resolution === "refund" && checked.refund_amount != null && (
              <>
                <dt className="text-slate-600">Estimated refund</dt>
                <dd className="font-medium">
                  {formatPrice(checked.refund_amount)}{" "}
                  <span className="font-normal text-slate-600">(item price only; delivery isn&apos;t refunded)</span>
                </dd>
              </>
            )}
          </dl>
        </section>
        {problemList}
        <div className="flex flex-wrap gap-3">
          <button
            type="button"
            onClick={() => void submit()}
            disabled={busy}
            className="rounded-lg bg-accent px-5 py-2.5 text-sm font-medium text-white hover:bg-accent-dark disabled:opacity-60"
          >
            {busy ? "Submitting…" : "Submit return request"}
          </button>
          <button
            type="button"
            onClick={() => setStep("form")}
            disabled={busy}
            className="rounded-lg border border-slate-300 bg-white px-5 py-2.5 text-sm font-medium hover:bg-slate-100"
          >
            Edit details
          </button>
        </div>
      </div>
    );
  }

  return (
    <form onSubmit={(event) => void review(event)} className="space-y-6" noValidate>
      {header}

      <section className={sectionStyle}>
        {item.returnable_quantity > 1 && (
          <label className="block max-w-40 space-y-1 text-sm">
            <span className="font-medium">How many are you returning?</span>
            <select
              value={draft.quantity}
              onChange={(event) => update({ quantity: Number(event.target.value) })}
              className={inputStyle}
            >
              {Array.from({ length: item.returnable_quantity }, (_, i) => i + 1).map((n) => (
                <option key={n} value={n}>
                  {n}
                </option>
              ))}
            </select>
          </label>
        )}

        <fieldset className="space-y-2">
          <legend className="mb-2 font-medium">Why are you returning it?</legend>
          {item.return_eligibility === "defects_only" && (
            <p className="text-sm text-slate-600">
              This product can only be returned if it is damaged, defective, the wrong item or missing parts.
            </p>
          )}
          <div className="grid gap-2 sm:grid-cols-2">
            {item.allowed_reasons.map((code) => (
              <label key={code} className={optionStyle}>
                <input
                  type="radio"
                  name="reason"
                  value={code}
                  checked={draft.reason === code}
                  onChange={() => update({ reason: code })}
                />
                {REASON_LABELS[code]}
              </label>
            ))}
          </div>
        </fieldset>
      </section>

      {draft.reason && (
        <section className={sectionStyle} aria-label="Details">
          {questions.map((q) => (
            <QuestionField key={q.id} question={q} value={draft.answers[q.id] ?? ""} onChange={setAnswer} />
          ))}
          <label className="block space-y-1 text-sm">
            <span className="font-medium">
              Anything else we should know?{" "}
              {reasonInfo?.comments_required ? (
                <span className="text-red-700">(required)</span>
              ) : (
                <span className="font-normal text-slate-600">(optional)</span>
              )}
            </span>
            <textarea
              value={draft.comments}
              onChange={(event) => update({ comments: event.target.value })}
              maxLength={2000}
              rows={3}
              className={inputStyle}
            />
          </label>
        </section>
      )}

      {draft.reason && (
        <section className={sectionStyle}>
          <EvidenceUploader
            orderItemId={item.order_item_id}
            photos={photos}
            onChange={(change) => {
              setPhotos(change);
              setProblems([]);
            }}
            maxImages={policy.max_images}
            maxMb={policy.max_image_mb}
            types={policy.image_types}
            required={photosNeeded}
          />
        </section>
      )}

      {draft.reason && (
        <section className={sectionStyle}>
          <fieldset className="space-y-2">
            <legend className="mb-2 font-medium">How would you like it resolved?</legend>
            {item.allowed_resolutions.length === 0 && (
              <p className="text-sm text-slate-600">No resolution is available for this item.</p>
            )}
            {item.allowed_resolutions.map((code) => (
              <label key={code} className={optionStyle}>
                <input
                  type="radio"
                  name="resolution"
                  value={code}
                  checked={draft.resolution === code}
                  onChange={() => update({ resolution: code })}
                />
                {code === "refund"
                  ? `Refund of ${formatPrice(estimatedRefund)} (simulated)`
                  : "Replacement of the same product"}
              </label>
            ))}
          </fieldset>
        </section>
      )}

      {problemList}
      <div className="flex flex-wrap items-center gap-4">
        <button
          type="submit"
          disabled={busy || !draft.reason}
          className="rounded-lg bg-accent px-5 py-2.5 text-sm font-medium text-white hover:bg-accent-dark disabled:opacity-60"
        >
          {busy ? "Checking…" : "Review request"}
        </button>
        <Link href={`/orders/${item.order_id}`} className="text-sm text-accent hover:underline">
          Cancel
        </Link>
      </div>
    </form>
  );
}

function answerText(question: ReturnQuestion, value: string) {
  if (question.kind !== "yes_no") return value;
  return value === "yes" ? "Yes" : "No";
}

function QuestionField({
  question,
  value,
  onChange,
}: {
  question: ReturnQuestion;
  value: string;
  onChange: (id: string, value: string) => void;
}) {
  if (question.kind === "text") {
    return (
      <label className="block space-y-1 text-sm">
        <span className="font-medium">{question.text}</span>
        <input
          value={value}
          onChange={(event) => onChange(question.id, event.target.value)}
          maxLength={500}
          className={inputStyle}
        />
      </label>
    );
  }
  const options = question.kind === "yes_no" ? ["yes", "no"] : question.options;
  return (
    <fieldset className="space-y-2 text-sm">
      <legend className="mb-2 font-medium">{question.text}</legend>
      <div className="flex flex-wrap gap-2">
        {options.map((option) => (
          <label key={option} className={optionStyle}>
            <input
              type="radio"
              name={question.id}
              value={option}
              checked={value === option}
              onChange={() => onChange(question.id, option)}
            />
            {answerText(question, option)}
          </label>
        ))}
      </div>
    </fieldset>
  );
}
