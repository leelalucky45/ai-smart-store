"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { sendChat } from "@/lib/api";
import { formatPrice } from "@/lib/format";
import type { ChatMessage, Product } from "@/lib/types";
import ErrorMessage from "./ErrorMessage";

type Turn = ChatMessage & { products?: Product[] };

// The backend accepts at most 10 messages, so older ones are left out.
const MAX_HISTORY = 10;

export default function ChatWidget() {
  const [isOpen, setIsOpen] = useState(false);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [draft, setDraft] = useState("");
  const [status, setStatus] = useState<"idle" | "sending" | "failed">("idle");
  const endRef = useRef<HTMLDivElement>(null);
  const toggleRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    // Keep the newest message in view.
    endRef.current?.scrollIntoView({ block: "nearest" });
  }, [turns, status, isOpen]);

  function close() {
    setIsOpen(false);
    toggleRef.current?.focus();
  }

  // The LLM has no memory, so every request includes the conversation so far.
  async function getReply(conversation: Turn[]) {
    setStatus("sending");
    try {
      const { reply, products } = await sendChat(
        conversation.slice(-MAX_HISTORY).map(({ role, content }) => ({ role, content })),
      );
      setTurns([...conversation, { role: "assistant", content: reply, products }]);
      setStatus("idle");
    } catch {
      setStatus("failed");
    }
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    const question = draft.trim();
    if (!question || status === "sending") return;
    const conversation: Turn[] = [...turns, { role: "user", content: question }];
    setTurns(conversation);
    setDraft("");
    void getReply(conversation);
  }

  return (
    <>
      {isOpen && (
        <section
          role="dialog"
          aria-label="Shopping assistant"
          onKeyDown={(event) => event.key === "Escape" && close()}
          className="fixed inset-x-4 bottom-24 z-30 flex h-[32rem] max-h-[calc(100dvh-7rem)] flex-col overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xl sm:left-auto sm:w-96"
        >
          <h2 className="border-b border-slate-200 px-4 py-3 font-semibold">
            Shopping assistant
          </h2>

          <div role="log" className="flex-1 space-y-3 overflow-y-auto p-4">
            <p className="text-sm text-slate-600">
              Ask about our products, prices or stock. Answers are written by AI, so check
              the product page before you decide.
            </p>
            {turns.map((turn, index) => (
              <ChatTurn key={index} turn={turn} />
            ))}
            {status === "sending" && (
              <p role="status" className="text-sm text-slate-600">
                Looking through the store…
              </p>
            )}
            {status === "failed" && (
              <ErrorMessage onRetry={() => getReply(turns)}>
                The assistant couldn&apos;t reply.
              </ErrorMessage>
            )}
            <div ref={endRef} />
          </div>

          <form onSubmit={handleSubmit} className="flex gap-2 border-t border-slate-200 p-3">
            <input
              autoFocus
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              maxLength={500}
              placeholder="Do you have running shoes?"
              aria-label="Your question"
              className="min-w-0 flex-1 rounded-lg border border-slate-300 px-3 py-2"
            />
            <button
              type="submit"
              disabled={!draft.trim() || status === "sending"}
              className="rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white enabled:hover:bg-accent-dark disabled:cursor-not-allowed disabled:bg-slate-200 disabled:text-slate-600"
            >
              Send
            </button>
          </form>
        </section>
      )}

      <button
        ref={toggleRef}
        type="button"
        aria-expanded={isOpen}
        onClick={() => (isOpen ? close() : setIsOpen(true))}
        className="fixed right-4 bottom-6 z-30 rounded-full bg-accent px-5 py-3.5 font-medium text-white shadow-lg hover:bg-accent-dark"
      >
        {isOpen ? "Close chat" : "Ask the assistant"}
      </button>
    </>
  );
}

function ChatTurn({ turn }: { turn: Turn }) {
  if (turn.role === "user") {
    return (
      <p className="ml-auto w-fit max-w-[85%] rounded-xl bg-slate-900 px-3 py-2 whitespace-pre-line wrap-anywhere text-white">
        {turn.content}
      </p>
    );
  }
  return (
    <div className="max-w-[85%] space-y-2">
      <p className="w-fit rounded-xl bg-slate-100 px-3 py-2 whitespace-pre-line wrap-anywhere">
        {turn.content}
      </p>
      {/* Prices here come straight from the database, not from the LLM. */}
      {turn.products?.map((product) => (
        <Link
          key={product.id}
          href={`/products/${product.id}`}
          className="flex justify-between gap-3 rounded-lg border border-slate-200 px-3 py-2 text-sm hover:bg-slate-50"
        >
          <span className="font-medium">{product.name}</span>
          <span>{formatPrice(product.price)}</span>
        </Link>
      ))}
    </div>
  );
}
