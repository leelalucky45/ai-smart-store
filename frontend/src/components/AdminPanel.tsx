"use client";

import { useState, type FormEvent } from "react";
import { setAdminKey, useAdminKey } from "@/lib/adminKey";
import { ApiError, checkAdminKey } from "@/lib/api";
import ProductManager from "./ProductManager";

export default function AdminPanel() {
  const adminKey = useAdminKey();

  if (adminKey === null) {
    return (
      <p role="status" className="text-slate-600">
        Loading…
      </p>
    );
  }
  return adminKey ? <ProductManager adminKey={adminKey} /> : <SignIn />;
}

function SignIn() {
  const [error, setError] = useState("");
  const [isChecking, setIsChecking] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const key = String(new FormData(event.currentTarget).get("key")).trim();
    setIsChecking(true);
    setError("");
    try {
      await checkAdminKey(key);
      setAdminKey(key);
    } catch (error) {
      setError(
        error instanceof ApiError && error.status === 401
          ? "That admin key isn't correct."
          : "We couldn't sign you in. Please try again in a moment.",
      );
      setIsChecking(false);
    }
  }

  return (
    <form
      onSubmit={handleSubmit}
      className="max-w-md space-y-4 rounded-xl border border-slate-200 bg-white p-6"
    >
      <label className="block space-y-1">
        <span className="font-medium">Admin key</span>
        <input
          type="password"
          name="key"
          required
          autoComplete="current-password"
          className="w-full rounded-lg border border-slate-300 px-3 py-2"
        />
      </label>
      {error && (
        <p role="alert" className="text-sm text-red-700">
          {error}
        </p>
      )}
      <button
        type="submit"
        disabled={isChecking}
        className="rounded-lg bg-accent px-5 py-2.5 text-sm font-medium text-white hover:bg-accent-dark disabled:opacity-60"
      >
        {isChecking ? "Signing in…" : "Sign in"}
      </button>
    </form>
  );
}
