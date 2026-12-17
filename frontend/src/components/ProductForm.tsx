"use client";

import { useEffect, useRef, useState, type FormEvent } from "react";
import { setAdminKey } from "@/lib/adminKey";
import { ApiError, saveProduct } from "@/lib/api";
import type { Category, Product } from "@/lib/types";

type Props = {
  adminKey: string;
  product?: Product; // Left out when adding a new product.
  categories: Category[];
  onSaved: (product: Product) => void;
  onClose: () => void;
};

const inputStyle = "w-full rounded-lg border border-slate-300 bg-white px-3 py-2";

function errorText(error: unknown) {
  const status = error instanceof ApiError ? error.status : 0;
  if (status === 403) return "Demo mode: changes aren't saved.";
  if (status === 404) return "This product no longer exists. It may have been deleted.";
  if (status === 400 || status === 422) {
    return "Some values weren't accepted. Check each field and try again.";
  }
  return "We couldn't save the product. Please try again in a moment.";
}

export default function ProductForm({
  adminKey,
  product,
  categories,
  onSaved,
  onClose,
}: Props) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const [isSaving, setIsSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    // showModal keeps keyboard focus inside the form and lets Escape close it.
    dialogRef.current?.showModal();
  }, []);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const text = (name: string) => String(form.get(name)).trim();
    setIsSaving(true);
    setError("");
    try {
      const saved = await saveProduct(
        adminKey,
        {
          name: text("name"),
          description: text("description"),
          price: Number(text("price")),
          stock: Number(text("stock")),
          category_id: text("category_id"),
          image_url: text("image_url") || null,
        },
        product?.id,
      );
      onSaved(saved);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) return setAdminKey("");
      setError(errorText(error));
      setIsSaving(false);
    }
  }

  return (
    <dialog
      ref={dialogRef}
      onClose={onClose}
      aria-labelledby="product-form-title"
      className="m-auto w-[calc(100%-2rem)] max-w-lg rounded-xl p-6 shadow-xl backdrop:bg-slate-900/50"
    >
      <form onSubmit={handleSubmit} className="space-y-4">
        <h2 id="product-form-title" className="text-xl font-semibold">
          {product ? "Edit product" : "Add product"}
        </h2>

        <label className="block space-y-1">
          <span className="text-sm font-medium">Name</span>
          <input
            name="name"
            required
            maxLength={200}
            defaultValue={product?.name}
            className={inputStyle}
          />
        </label>

        <label className="block space-y-1">
          <span className="text-sm font-medium">Description</span>
          <textarea
            name="description"
            rows={4}
            maxLength={2000}
            defaultValue={product?.description}
            className={inputStyle}
          />
          <span className="block text-xs text-slate-600">
            Search and the assistant rely on this, so say what the product is for.
          </span>
        </label>

        <div className="grid grid-cols-2 gap-4">
          <label className="block space-y-1">
            <span className="text-sm font-medium">Price (₹ INR)</span>
            <input
              type="number"
              name="price"
              required
              min={0}
              max={99999999.99}
              step={0.01}
              defaultValue={product?.price}
              className={inputStyle}
            />
          </label>
          <label className="block space-y-1">
            <span className="text-sm font-medium">Stock</span>
            <input
              type="number"
              name="stock"
              required
              min={0}
              max={1000000}
              step={1}
              defaultValue={product?.stock ?? 0}
              className={inputStyle}
            />
          </label>
        </div>

        <label className="block space-y-1">
          <span className="text-sm font-medium">Category</span>
          <select
            name="category_id"
            required
            defaultValue={product?.category_id ?? ""}
            className={inputStyle}
          >
            <option value="" disabled>
              Choose a category
            </option>
            {categories.map((category) => (
              <option key={category.id} value={category.id}>
                {category.name}
              </option>
            ))}
          </select>
        </label>

        <label className="block space-y-1">
          <span className="text-sm font-medium">Image link (optional)</span>
          <input
            type="url"
            name="image_url"
            pattern="https?://.+"
            title="A web address that starts with http:// or https://"
            placeholder="https://"
            defaultValue={product?.image_url ?? ""}
            className={inputStyle}
          />
        </label>

        {error && (
          <p role="alert" className="text-sm text-red-700">
            {error}
          </p>
        )}

        <div className="flex justify-end gap-2">
          <button
            type="button"
            onClick={() => dialogRef.current?.close()}
            className="rounded-lg px-4 py-2.5 text-sm hover:bg-slate-100"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={isSaving}
            className="rounded-lg bg-accent px-5 py-2.5 text-sm font-medium text-white hover:bg-accent-dark disabled:opacity-60"
          >
            {isSaving ? "Saving…" : "Save product"}
          </button>
        </div>
      </form>
    </dialog>
  );
}
