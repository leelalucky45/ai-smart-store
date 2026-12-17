"use client";

import { useState, type KeyboardEvent } from "react";
import OrderManager from "./OrderManager";
import ProductManager from "./ProductManager";

const TABS = [
  { id: "products", label: "Products" },
  { id: "orders", label: "Orders" },
] as const;

type Tab = (typeof TABS)[number]["id"];

export default function AdminTabs({ adminKey }: { adminKey: string }) {
  const [tab, setTab] = useState<Tab>("products");

  // Arrow keys move between tabs, as screen reader users expect from a tab list.
  function handleKeyDown(event: KeyboardEvent) {
    if (event.key !== "ArrowRight" && event.key !== "ArrowLeft") return;
    const index = TABS.findIndex((t) => t.id === tab);
    const next = TABS[(index + (event.key === "ArrowRight" ? 1 : TABS.length - 1)) % TABS.length];
    setTab(next.id);
    document.getElementById(`tab-${next.id}`)?.focus();
  }

  return (
    <div className="space-y-6">
      <div role="tablist" aria-label="Admin sections" className="flex gap-1 border-b border-slate-200">
        {TABS.map((t) => (
          <button
            key={t.id}
            id={`tab-${t.id}`}
            type="button"
            role="tab"
            aria-selected={tab === t.id}
            aria-controls={`panel-${t.id}`}
            tabIndex={tab === t.id ? 0 : -1}
            onClick={() => setTab(t.id)}
            onKeyDown={handleKeyDown}
            className={`-mb-px border-b-2 px-4 py-2 text-sm font-medium ${
              tab === t.id
                ? "border-accent text-accent-dark"
                : "border-transparent text-slate-600 hover:text-slate-900"
            }`}
          >
            {t.label}
          </button>
        ))}
      </div>
      <div id={`panel-${tab}`} role="tabpanel" aria-labelledby={`tab-${tab}`}>
        {tab === "products" ? (
          <ProductManager adminKey={adminKey} />
        ) : (
          <OrderManager adminKey={adminKey} />
        )}
      </div>
    </div>
  );
}
