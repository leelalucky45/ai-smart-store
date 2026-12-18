"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useRef, useState, type FormEvent } from "react";
import { ApiError, logout, updateProfile } from "@/lib/api";
import { refreshUser, setUser, useUser } from "@/lib/session";
import type { User } from "@/lib/types";
import { inputStyle } from "./LoginForm";

export default function AccountView() {
  const user = useUser();
  const router = useRouter();
  // Set when the customer signs out here, so they go home instead of to sign-in.
  const signingOut = useRef(false);

  useEffect(() => {
    if (user === null && !signingOut.current) router.replace("/login?next=/account");
  }, [user, router]);

  if (!user) {
    return (
      <p role="status" className="text-slate-600">
        Loading…
      </p>
    );
  }
  return (
    <Profile
      key={user.id}
      user={user}
      onSignOut={() => {
        signingOut.current = true;
      }}
    />
  );
}

function Profile({ user, onSignOut }: { user: User; onSignOut: () => void }) {
  const router = useRouter();
  const [isEditing, setIsEditing] = useState(false);
  const [isSaving, setIsSaving] = useState(false);
  const [isSigningOut, setIsSigningOut] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  async function handleSave(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    setIsSaving(true);
    setError("");
    try {
      setUser(
        await updateProfile({
          full_name: String(form.get("full_name")).trim(),
          phone: String(form.get("phone")).trim() || null,
        }),
      );
      setIsEditing(false);
      setMessage("Your details were saved.");
    } catch (error) {
      const status = error instanceof ApiError ? error.status : 0;
      if (status === 401) return void refreshUser(); // Signed out elsewhere.
      setError(
        status === 422
          ? "Enter your name and, if you add one, a 10-digit mobile number."
          : "We couldn't save your details. Please try again in a moment.",
      );
    } finally {
      setIsSaving(false);
    }
  }

  async function handleSignOut() {
    setIsSigningOut(true);
    try {
      await logout();
    } catch {
      // The cookies may already be gone; signing out locally is still right.
    }
    onSignOut();
    router.push("/");
    setUser(null);
  }

  return (
    <div className="space-y-6">
      <section
        aria-labelledby="details-heading"
        className="space-y-4 rounded-xl border border-slate-200 bg-white p-6"
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 id="details-heading" className="text-xl font-semibold">
            Your details
          </h2>
          {user.role === "admin" && (
            <span className="rounded-full bg-amber-100 px-3 py-1 text-xs font-semibold text-amber-900">
              Admin
            </span>
          )}
        </div>

        {isEditing ? (
          <form onSubmit={handleSave} className="max-w-md space-y-4">
            <label className="block space-y-1">
              <span className="text-sm font-medium">Full name</span>
              <input
                name="full_name"
                required
                maxLength={200}
                autoComplete="name"
                defaultValue={user.full_name}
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
                defaultValue={user.phone ?? ""}
                className={inputStyle}
              />
            </label>
            {error && (
              <p role="alert" className="text-sm text-red-700">
                {error}
              </p>
            )}
            <div className="flex gap-2">
              <button
                type="submit"
                disabled={isSaving}
                className="rounded-lg bg-accent px-5 py-2.5 text-sm font-medium text-white hover:bg-accent-dark disabled:opacity-60"
              >
                {isSaving ? "Saving…" : "Save"}
              </button>
              <button
                type="button"
                onClick={() => setIsEditing(false)}
                className="rounded-lg px-4 py-2.5 text-sm hover:bg-slate-100"
              >
                Cancel
              </button>
            </div>
          </form>
        ) : (
          <>
            <dl className="grid gap-3 sm:grid-cols-[10rem_1fr]">
              <dt className="text-sm text-slate-600">Name</dt>
              <dd>{user.full_name || "Not added yet"}</dd>
              <dt className="text-sm text-slate-600">Email</dt>
              <dd className="break-all">{user.email}</dd>
              <dt className="text-sm text-slate-600">Mobile</dt>
              <dd>{user.phone ? `+91 ${user.phone}` : "Not added yet"}</dd>
            </dl>
            {message && (
              <p role="status" className="text-sm text-green-800">
                {message}
              </p>
            )}
            <button
              type="button"
              onClick={() => {
                setMessage("");
                setIsEditing(true);
              }}
              className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium hover:bg-slate-100"
            >
              Edit details
            </button>
          </>
        )}
      </section>

      <div className="flex flex-wrap gap-3">
        <Link
          href="/orders"
          className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium hover:bg-slate-100"
        >
          Your orders
        </Link>
        <Link
          href="/returns"
          className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium hover:bg-slate-100"
        >
          Your returns
        </Link>
        {user.role === "admin" && (
          <Link
            href="/admin"
            className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium hover:bg-slate-100"
          >
            Admin
          </Link>
        )}
        <button
          type="button"
          onClick={handleSignOut}
          disabled={isSigningOut}
          className="rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium hover:bg-slate-100 disabled:opacity-60"
        >
          {isSigningOut ? "Signing out…" : "Sign out"}
        </button>
      </div>
    </div>
  );
}
