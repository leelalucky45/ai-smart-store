"use client";

import { useRouter } from "next/navigation";
import { useTransition } from "react";

type Props = { children: React.ReactNode; onRetry?: () => void };

export default function ErrorMessage({ children, onRetry }: Props) {
  const router = useRouter();
  const [isPending, startTransition] = useTransition();

  return (
    <div role="alert" className="rounded-xl border border-red-200 bg-red-50 p-6 text-red-900">
      <p>{children} Please try again in a moment.</p>
      <button
        type="button"
        disabled={isPending}
        onClick={() => startTransition(onRetry ?? (() => router.refresh()))}
        className="mt-3 rounded-lg border border-red-300 bg-white px-4 py-2 text-sm font-medium hover:bg-red-100 disabled:opacity-60"
      >
        {isPending ? "Trying…" : "Try again"}
      </button>
    </div>
  );
}
