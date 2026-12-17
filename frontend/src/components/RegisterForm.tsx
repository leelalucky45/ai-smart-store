"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState, type FormEvent } from "react";
import { ApiError, register } from "@/lib/api";
import { safeNext, setUser } from "@/lib/session";
import { buttonStyle, inputStyle } from "./LoginForm";

// Same rules as the backend: 8-72 characters with at least one letter and one number.
const PASSWORD_PATTERN = "(?=.*[A-Za-z])(?=.*\\d).{8,72}";

export default function RegisterForm() {
  const router = useRouter();
  const next = safeNext(useSearchParams().get("next"));
  const [error, setError] = useState<React.ReactNode>("");
  const [mismatch, setMismatch] = useState(false);
  const [isSending, setIsSending] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const text = (name: string) => String(form.get(name)).trim();
    const password = String(form.get("password"));
    setError("");
    if (password !== form.get("confirm")) return setMismatch(true);
    setMismatch(false);
    setIsSending(true);
    try {
      const user = await register({
        full_name: text("full_name"),
        email: text("email"),
        password,
        phone: text("phone") || null,
      });
      setUser(user);
      router.replace(next);
    } catch (error) {
      const status = error instanceof ApiError ? error.status : 0;
      if (status === 409) {
        setError(
          <>
            An account with this email already exists.{" "}
            <Link href="/login" className="font-medium underline">
              Sign in instead
            </Link>
            .
          </>,
        );
      } else if (status === 422) {
        setError("Check your details: the mobile number needs 10 digits and the password a letter and a number.");
      } else if (status === 429) {
        setError("Sign-up is busy right now. Please try again later.");
      } else {
        setError("We couldn't create your account. Please try again in a moment.");
      }
      setIsSending(false);
    }
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      <label className="block space-y-1">
        <span className="text-sm font-medium">Full name</span>
        <input name="full_name" required maxLength={200} autoComplete="name" className={inputStyle} />
      </label>
      <label className="block space-y-1">
        <span className="text-sm font-medium">Email</span>
        <input
          type="email"
          name="email"
          required
          maxLength={254}
          autoComplete="email"
          className={inputStyle}
        />
      </label>
      <label className="block space-y-1">
        <span className="text-sm font-medium">Mobile number (optional)</span>
        <input
          type="tel"
          name="phone"
          maxLength={20}
          autoComplete="tel-national"
          pattern="[+0-9 \-]{10,20}"
          title="A 10-digit Indian mobile number"
          placeholder="98765 43210"
          className={inputStyle}
        />
      </label>
      <div className="space-y-1">
        <label htmlFor="new-password" className="block text-sm font-medium">
          Password
        </label>
        <input
          id="new-password"
          type="password"
          name="password"
          required
          minLength={8}
          maxLength={72}
          pattern={PASSWORD_PATTERN}
          autoComplete="new-password"
          aria-describedby="password-hint"
          className={inputStyle}
        />
        <span id="password-hint" className="block text-xs text-slate-600">
          At least 8 characters, with a letter and a number.
        </span>
      </div>
      <label className="block space-y-1">
        <span className="text-sm font-medium">Confirm password</span>
        <input
          type="password"
          name="confirm"
          required
          maxLength={72}
          autoComplete="new-password"
          aria-invalid={mismatch}
          aria-describedby={mismatch ? "confirm-error" : undefined}
          className={inputStyle}
        />
        {mismatch && (
          <span id="confirm-error" className="block text-sm text-red-700">
            The passwords don&apos;t match.
          </span>
        )}
      </label>
      {error && (
        <p role="alert" className="text-sm text-red-700">
          {error}
        </p>
      )}
      <button type="submit" disabled={isSending} className={buttonStyle}>
        {isSending ? "Creating account…" : "Create account"}
      </button>
      <p className="text-center text-sm text-slate-600">
        Already registered?{" "}
        <Link href="/login" className="font-medium text-accent hover:underline">
          Sign in
        </Link>
      </p>
    </form>
  );
}
