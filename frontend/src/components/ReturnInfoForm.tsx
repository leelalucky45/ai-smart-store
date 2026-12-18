"use client";

import { useEffect, useState, type FormEvent } from "react";
import { ApiError, getDraftEvidence, getReturnPolicy, respondToReturn } from "@/lib/api";
import type { Evidence, ReturnDetail, ReturnPolicyOverview } from "@/lib/types";
import EvidenceUploader from "./EvidenceUploader";
import { inputStyle } from "./LoginForm";

/** The customer's answer when the store asks for more information about a return. */
export default function ReturnInfoForm({ ret, onAnswered }: { ret: ReturnDetail; onAnswered: (r: ReturnDetail) => void }) {
  const item = ret.items[0];
  const [policy, setPolicy] = useState<ReturnPolicyOverview | null>(null);
  const [comments, setComments] = useState("");
  const [photos, setPhotos] = useState<Evidence[]>([]);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");

  // The store's request is the note on the latest step.
  const request = [...ret.history].reverse().find((h) => h.to_status === "additional_info_required")?.note;

  useEffect(() => {
    void (async () => {
      try {
        setPolicy(await getReturnPolicy());
        // Photos uploaded earlier on this page that weren't sent yet.
        if (item) setPhotos(await getDraftEvidence(item.order_item_id));
      } catch {
        // Without the policy the form still takes a message.
      }
    })();
  }, [item]);

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setError("");
    if (!comments.trim() && photos.length === 0) return setError("Please add a message or a photo.");
    setSending(true);
    try {
      onAnswered(await respondToReturn(ret.id, { comments: comments.trim(), evidence_ids: photos.map((p) => p.id) }));
    } catch (error) {
      setError(
        error instanceof ApiError && error.detail ? error.detail : "We couldn't send your answer. Please try again.",
      );
    } finally {
      setSending(false);
    }
  }

  return (
    <form
      onSubmit={handleSubmit}
      aria-labelledby="info-heading"
      className="space-y-4 rounded-xl border border-amber-300 bg-amber-50 p-6"
    >
      <h2 id="info-heading" className="text-lg font-semibold">
        Our team needs more information
      </h2>
      {request && <p className="whitespace-pre-line rounded-md bg-white p-3 text-sm">{request}</p>}
      <label className="block space-y-1">
        <span className="text-sm font-medium">Your answer</span>
        <textarea
          value={comments}
          onChange={(event) => setComments(event.target.value)}
          maxLength={2000}
          rows={3}
          className={`${inputStyle} w-full`}
        />
      </label>
      {item && policy && (
        <EvidenceUploader
          orderItemId={item.order_item_id}
          photos={photos}
          onChange={setPhotos}
          maxImages={policy.max_images}
          maxMb={policy.max_image_mb}
          types={policy.image_types}
          required={0}
        />
      )}
      {error && (
        <p role="alert" className="text-sm text-red-700">
          {error}
        </p>
      )}
      <button
        type="submit"
        disabled={sending}
        className="rounded-lg bg-accent px-5 py-2 text-sm font-medium text-white hover:bg-accent-dark disabled:opacity-60"
      >
        {sending ? "Sending…" : "Send to our team"}
      </button>
    </form>
  );
}
