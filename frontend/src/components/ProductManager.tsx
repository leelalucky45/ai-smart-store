"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { setAdminKey } from "@/lib/adminKey";
import { refreshUser } from "@/lib/session";
import { ApiError, deleteProduct, getCategories, getProducts } from "@/lib/api";
import { formatPrice } from "@/lib/format";
import type { Category, Product } from "@/lib/types";
import ErrorMessage from "./ErrorMessage";
import ProductForm from "./ProductForm";
import ProductImage from "./ProductImage";

type Data = { products: Product[]; categories: Category[] };

export default function ProductManager({ adminKey }: { adminKey: string }) {
  const [data, setData] = useState<Data | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  // The product being edited, "new" while adding one, or null when the form is closed.
  const [editing, setEditing] = useState<Product | "new" | null>(null);
  const [deletingId, setDeletingId] = useState<string | null>(null);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  async function load() {
    try {
      const [products, categories] = await Promise.all([getProducts(), getCategories()]);
      setData({ products, categories });
      setLoadFailed(false);
    } catch {
      setLoadFailed(true);
    }
  }

  useEffect(() => {
    void (async () => load())();
  }, []);

  async function handleSaved(product: Product) {
    setEditing(null);
    setError("");
    setNotice(`Saved ${product.name}.`);
    await load();
  }

  async function handleDelete(product: Product) {
    if (!window.confirm(`Delete ${product.name}? This can't be undone.`)) return;
    setDeletingId(product.id);
    setNotice("");
    setError("");
    try {
      await deleteProduct(adminKey, product.id);
      setNotice(`Deleted ${product.name}.`);
    } catch (error) {
      const status = error instanceof ApiError ? error.status : 0;
      if (status === 401) return adminKey ? setAdminKey("") : void refreshUser();
      if (status === 403) return setError("Demo mode: changes aren't saved.");
      // 404 means it was already deleted, so reloading the list is enough.
      if (status !== 404) setError(`We couldn't delete ${product.name}. Please try again.`);
    } finally {
      setDeletingId(null);
    }
    await load();
  }

  if (loadFailed) {
    return <ErrorMessage onRetry={load}>We couldn&apos;t load the products.</ErrorMessage>;
  }
  if (!data) {
    return (
      <p role="status" className="text-slate-600">
        Loading products…
      </p>
    );
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={() => setEditing("new")}
          className="rounded-lg bg-accent px-5 py-2.5 text-sm font-medium text-white hover:bg-accent-dark"
        >
          Add product
        </button>
        <span className="text-sm text-slate-600">{data.products.length} products</span>
        <button
          type="button"
          onClick={() => setAdminKey("")}
          className="ml-auto rounded-lg px-3 py-2 text-sm hover:bg-slate-100"
        >
          Sign out
        </button>
      </div>

      <p role="status" className="text-sm text-accent-dark empty:hidden">
        {notice}
      </p>
      {error && (
        <p role="alert" className="text-sm text-red-700">
          {error}
        </p>
      )}

      <ul className="divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white">
        {data.products.map((product) => (
          <li key={product.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 p-3">
            <ProductImage
              src={product.image_url}
              alt=""
              className="h-14 w-14 shrink-0 rounded-lg"
            />
            <div className="min-w-0 flex-1 basis-48">
              <Link href={`/products/${product.id}`} className="font-medium hover:underline">
                {product.name}
              </Link>
              <p className="text-sm text-slate-600">{product.category_name}</p>
            </div>
            <span className="w-20 text-right font-medium">{formatPrice(product.price)}</span>
            <span
              className={`w-24 text-right text-sm ${product.stock === 0 ? "text-red-700" : "text-slate-600"}`}
            >
              {product.stock} in stock
            </span>
            <span className="ml-auto flex gap-1">
              <button
                type="button"
                aria-label={`Edit ${product.name}`}
                onClick={() => setEditing(product)}
                className="rounded-lg px-3 py-2 text-sm font-medium text-accent hover:bg-slate-100"
              >
                Edit
              </button>
              <button
                type="button"
                aria-label={`Delete ${product.name}`}
                disabled={deletingId === product.id}
                onClick={() => handleDelete(product)}
                className="rounded-lg px-3 py-2 text-sm text-red-700 hover:bg-red-50 disabled:opacity-50"
              >
                {deletingId === product.id ? "Deleting…" : "Delete"}
              </button>
            </span>
          </li>
        ))}
      </ul>

      {editing && (
        <ProductForm
          adminKey={adminKey}
          product={editing === "new" ? undefined : editing}
          categories={data.categories}
          onSaved={handleSaved}
          onClose={() => setEditing(null)}
        />
      )}
    </div>
  );
}
