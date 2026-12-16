"use client";

import Link from "next/link";
import { useCart } from "@/lib/cart";

export default function CartLink() {
  const count = (useCart() ?? []).reduce((sum, item) => sum + item.quantity, 0);

  return (
    <Link
      href="/cart"
      aria-label={`Cart, ${count} ${count === 1 ? "item" : "items"}`}
      className="flex items-center gap-2 rounded-lg px-3 py-2 font-medium hover:bg-slate-100"
    >
      Cart
      {count > 0 && (
        <span className="min-w-6 rounded-full bg-accent px-2 py-0.5 text-center text-xs font-semibold text-white">
          {count}
        </span>
      )}
    </Link>
  );
}
