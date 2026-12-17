"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import { ApiError, login } from "@/lib/api";
import { safeNext, setUser } from "@/lib/session";

export const inputStyle =
  "w-full rounded-lg border border-slate-300 bg-white px-3 py-2 aria-[invalid=true]:border-red-600";
export const buttonStyle =
  "w-full rounded-lg bg-accent px-5 py-2.5 font-medium text-white hover:bg-accent-dark disabled:opacity-60";

function errorText(error: unknown) {
  const status = error instanceof ApiError ? error.status : 0;
  if (status === 401) return "Incorrect email or password.";
  if (status === 403) return "This account can't sign in on this site.";
  if (status === 429) return "Too many attempts. Please wait a few minutes and try again.";
  return "We couldn't sign you in. Please try again in a moment.";
}

export default function LoginForm() {
  const router = useRouter();
  const next = safeNext(useSearchParams().get("next"));
  const [error, setError] = useState("");
  const [isSending, setIsSending] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setIsSending(true);
    setError("");
    try {
      const user = await login(String(form.get("email")).trim(), String(form.get("password")));
      setUser(user);
      router.replace(next);
    } catch (error) {
      setError(errorText(error));
      setIsSending(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      <label className="block space-y-1">
        <span className="text-sm font-medium">Email</span>
        <input
          type="email"
          name="email"
          required
          autoComplete="email"
          maxLength={254}
          aria-invalid={Boolean(error)}
          className={inputStyle}
        />
      </label>
      <label className="block space-y-1">
        <span className="text-sm font-medium">Password</span>
        <input
          type="password"
          name="password"
          required
          autoComplete="current-password"
          maxLength={72}
          aria-invalid={Boolean(error)}
          className={inputStyle}
        />
      </label>
      {error && (
        <p role="alert" className="text-sm text-red-700">
          {error}
        </p>
      )}
      <button type="submit" disabled={isSending} className={buttonStyle}>
        {isSending ? "Signing in…" : "Sign in"}
      </button>
      <p className="text-center text-sm text-slate-600">
        New here?{" "}
        <Link
          href={{ pathname: "/register", query: next === "/account" ? {} : { next } }}
          className="font-medium text-accent hover:underline"
        >
          Create an account
        </Link>
      </p>
    </form>
  );
}
