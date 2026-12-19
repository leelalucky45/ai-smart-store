"use client";

import Link from "next/link";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, getReturnWorkflow, sendChat, sendReturnStep } from "@/lib/api";
import { endChatSession } from "@/lib/chatSession";
import { formatPrice } from "@/lib/format";
import { RETURN_STATUS_LABELS } from "@/lib/returns";
import { STATUS_LABELS } from "@/lib/orders";
import { refreshUser, useUser } from "@/lib/session";
import type { ChatMessage, ChatReply, WorkflowOption, WorkflowView } from "@/lib/types";
import ErrorMessage from "./ErrorMessage";
import ReturnWorkflowPanel from "./ReturnWorkflowPanel";

type Turn = ChatMessage &
  Partial<Pick<ChatReply, "products" | "orders" | "returns" | "login_required">> & {
    workflow?: WorkflowView | null;
  };

// The backend accepts at most 10 messages, so older ones are left out.
const MAX_HISTORY = 10;
// The conversation is kept in this tab, so a page refresh doesn't lose it. The
// return itself is saved on the server and is loaded again from there.
const STORAGE_KEY = "chat-turns";
const MAX_STORED_TURNS = 30;
const ACTIVE_STATES = new Set(["SELECT_ORDER", "SELECT_PRODUCT", "CHECK_ELIGIBILITY", "SELECT_REASON",
  "COLLECT_DETAILS", "UPLOAD_EVIDENCE", "SELECT_RESOLUTION", "CONFIRM_REQUEST"]);

function loadTurns(): Turn[] {
  try {
    return JSON.parse(sessionStorage.getItem(STORAGE_KEY) ?? "[]") as Turn[];
  } catch {
    return [];
  }
}

function workflowText(view: WorkflowView) {
  return view.notice ? `${view.notice} ${view.message}` : view.message;
}

export default function ChatWidget() {
  const user = useUser();
  const [isOpen, setIsOpen] = useState(false);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [draft, setDraft] = useState("");
  const [status, setStatus] = useState<"idle" | "sending" | "failed">("idle");
  const [failure, setFailure] = useState("");
  const [restored, setRestored] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);
  const toggleRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    // Keep the newest message in view.
    endRef.current?.scrollIntoView({ block: "nearest" });
  }, [turns, status, isOpen]);

  useEffect(() => {
    if (restored) sessionStorage.setItem(STORAGE_KEY, JSON.stringify(turns.slice(-MAX_STORED_TURNS)));
  }, [turns, restored]);

  // When the chat opens, bring back this tab's conversation and any return in progress.
  useEffect(() => {
    if (!isOpen || restored || user === undefined) return;
    void (async () => {
      const saved = loadTurns();
      let view: WorkflowView | null = null;
      if (user) {
        try {
          view = await getReturnWorkflow();
        } catch {
          view = null; // Not essential: the chat still works.
        }
      }
      const last = saved.at(-1);
      if (view && ACTIVE_STATES.has(view.state) && last?.workflow?.state !== view.state) {
        saved.push({ role: "assistant", content: `You have a return in progress. ${view.message}`, workflow: view });
      }
      // A finished or cancelled return shouldn't offer its old buttons again.
      if (!view || !ACTIVE_STATES.has(view.state)) {
        saved.forEach((turn) => {
          if (turn.workflow && ACTIVE_STATES.has(turn.workflow.state)) turn.workflow = null;
        });
      }
      setTurns(saved);
      setRestored(true);
    })();
  }, [isOpen, restored, user]);

  function close() {
    setIsOpen(false);
    toggleRef.current?.focus();
  }

  function fail(error: unknown) {
    if (error instanceof ApiError && error.status === 401) void refreshUser();
    setFailure(error instanceof ApiError && error.status === 429 && error.detail ? error.detail : "");
    setStatus("failed");
  }

  // The LLM has no memory, so every request includes the conversation so far.
  async function getReply(conversation: Turn[]) {
    setStatus("sending");
    try {
      const reply = await sendChat(
        conversation.slice(-MAX_HISTORY).map(({ role, content }) => ({ role, content })),
      );
      setTurns([
        ...conversation,
        {
          role: "assistant",
          content: reply.reply,
          products: reply.products,
          orders: reply.orders,
          returns: reply.returns,
          workflow: reply.workflow,
          login_required: reply.login_required,
        },
      ]);
      setStatus("idle");
    } catch (error) {
      fail(error);
    }
  }

  // Buttons in a return go straight to the backend's workflow: no LLM is involved.
  async function takeStep(option: WorkflowOption) {
    if (status === "sending") return;
    const conversation: Turn[] = [...turns, { role: "user", content: option.label }];
    setTurns(conversation);
    setStatus("sending");
    try {
      const view = await sendReturnStep(option.action, option.value);
      setTurns([...conversation, { role: "assistant", content: workflowText(view), workflow: view }]);
      setStatus("idle");
    } catch (error) {
      setTurns(turns);
      fail(error);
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

  const lastWorkflowIndex = turns.findLastIndex((turn) => turn.workflow);
  const current = turns[lastWorkflowIndex]?.workflow;
  const typing = current?.expects_text && lastWorkflowIndex === turns.length - 1;

  return (
    <>
      {isOpen && (
        <section
          role="dialog"
          aria-label="Shopping assistant"
          onKeyDown={(event) => event.key === "Escape" && close()}
          className="fixed inset-x-4 bottom-24 z-30 flex h-[36rem] max-h-[calc(100dvh-7rem)] flex-col overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xl sm:left-auto sm:w-[26rem]"
        >
          <div className="flex items-center justify-between border-b border-slate-200 px-4 py-3">
            <h2 className="font-semibold">Shopping assistant</h2>
            {turns.length > 0 && (
              <button
                type="button"
                onClick={() => {
                  setTurns([]);
                  endChatSession();
                }}
                disabled={status === "sending"}
                className="text-xs text-slate-600 underline hover:text-slate-900"
              >
                Clear chat
              </button>
            )}
          </div>

          <div role="log" className="flex-1 space-y-3 overflow-y-auto p-4">
            <p className="text-sm text-slate-600">
              Ask about products, your orders, returns or refunds. Answers are written by AI; return
              decisions are made by our store rules and support team.
            </p>
            {turns.map((turn, index) => (
              <ChatTurn
                key={index}
                turn={turn}
                active={index === turns.length - 1 && index === lastWorkflowIndex}
                busy={status === "sending"}
                onStep={(option) => void takeStep(option)}
              />
            ))}
            {status === "sending" && (
              <p role="status" className="text-sm text-slate-600">
                Working on it…
              </p>
            )}
            {status === "failed" &&
              (failure ? (
                <p role="alert" className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900">
                  {failure}
                </p>
              ) : (
                <ErrorMessage onRetry={() => (turns.at(-1)?.role === "user" ? getReply(turns) : setStatus("idle"))}>
                  The assistant couldn&apos;t reply.
                </ErrorMessage>
              ))}
            <div ref={endRef} />
          </div>

          <form onSubmit={handleSubmit} className="flex gap-2 border-t border-slate-200 p-3">
            <input
              autoFocus
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              maxLength={1000}
              placeholder={typing ? "Type your answer…" : "Ask about products, orders or returns"}
              aria-label={typing ? "Your answer" : "Your question"}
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

type TurnProps = {
  turn: Turn;
  active: boolean;
  busy: boolean;
  onStep: (option: WorkflowOption) => void;
};

function ChatTurn({ turn, active, busy, onStep }: TurnProps) {
  if (turn.role === "user") {
    return (
      <p className="ml-auto w-fit max-w-[85%] rounded-xl bg-slate-900 px-3 py-2 whitespace-pre-line wrap-anywhere text-white">
        {turn.content}
      </p>
    );
  }
  const workflow = turn.workflow;
  // After a side question, remind the customer which step the return is at.
  const reminder = workflow && !turn.content.includes(workflow.message) ? workflow.message : "";
  return (
    <div className="max-w-[92%] space-y-2">
      <p className="w-fit rounded-xl bg-slate-100 px-3 py-2 whitespace-pre-line wrap-anywhere">
        {turn.content}
      </p>
      {reminder && active && <p className="text-xs text-slate-600">Your return: {reminder}</p>}
      {workflow && <ReturnWorkflowPanel view={workflow} active={active} busy={busy} onStep={onStep} />}
      {turn.login_required && (
        <Link
          // Turns only exist in the browser, after the customer has chatted.
          href={`/login?next=${encodeURIComponent(window.location.pathname)}`}
          className="inline-block rounded-lg bg-accent px-3 py-1.5 text-sm font-medium text-white hover:bg-accent-dark"
        >
          Sign in
        </Link>
      )}
      {/* Prices, statuses and references here come straight from the database, not from the LLM. */}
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
      {turn.orders?.map((order) => (
        <Link
          key={order.id}
          href={`/orders/${order.id}`}
          className="flex justify-between gap-3 rounded-lg border border-slate-200 px-3 py-2 text-sm hover:bg-slate-50"
        >
          <span className="font-mono">{order.order_ref}</span>
          <span>
            {STATUS_LABELS[order.status]} · {formatPrice(order.total)}
          </span>
        </Link>
      ))}
      {turn.returns?.map((ret) => (
        <Link
          key={ret.id}
          href={`/returns/${ret.id}`}
          className="flex justify-between gap-3 rounded-lg border border-slate-200 px-3 py-2 text-sm hover:bg-slate-50"
        >
          <span className="min-w-0 truncate">
            <span className="font-mono">{ret.return_ref}</span> · {ret.product_name}
          </span>
          <span className="shrink-0">{RETURN_STATUS_LABELS[ret.status]}</span>
        </Link>
      ))}
    </div>
  );
}
