"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { setAdminKey, useAdminKey } from "@/lib/adminKey";
import { ApiError, checkAdminKey } from "@/lib/api";
import { useUser } from "@/lib/session";
import ProductManager from "./ProductManager";

export default function AdminPanel() {
  const adminKey = useAdminKey();
  const user = useUser();

  if (adminKey === null || user === undefined) {
    return (
      <p role="status" className="text-slate-600">
        Loading…
      </p>
    );
  }
  if (adminKey) return <ProductManager adminKey={adminKey} />;
  // An empty key: requests use the signed-in admin's session instead.
  if (user?.role === "admin") return <ProductManager adminKey="" />;
  return (
    <div className="max-w-md space-y-4">
      {user ? (
        <p className="rounded-lg bg-amber-50 p-4 text-sm text-amber-900">
          You&apos;re signed in as {user.email}, which isn&apos;t an admin account.
        </p>
      ) : (
        <p className="text-slate-700">
          <Link
            href="/login?next=/admin"
            className="font-medium text-accent hover:underline"
          >
            Sign in with an admin account
          </Link>
          , or use an admin key.
        </p>
      )}
      <SignIn />
    </div>
  );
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
      className="space-y-4 rounded-xl border border-slate-200 bg-white p-6"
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
