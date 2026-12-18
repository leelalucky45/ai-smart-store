"use client";

import { useSyncExternalStore } from "react";
import { getMe } from "./api";
import type { User } from "./types";

// Who is signed in, shared by every component. The session itself lives in
// httpOnly cookies; this only remembers the answer from /api/auth/me.
// undefined = still checking, null = signed out.
let current: User | null | undefined = undefined;
let checking: Promise<void> | null = null;
const listeners = new Set<() => void>();

export function setUser(user: User | null) {
  current = user;
  listeners.forEach((listener) => listener());
}

/** Ask the backend again, for example after the session may have expired. */
export function refreshUser() {
  checking ??= getMe()
    .then(setUser, () => setUser(null))
    .finally(() => {
      checking = null;
    });
  return checking;
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  if (current === undefined) void refreshUser();
  return () => void listeners.delete(listener);
}

/** The signed-in user, null when signed out, or undefined while checking. */
export function useUser(): User | null | undefined {
  return useSyncExternalStore(
    subscribe,
    () => current,
    () => undefined,
  );
}

/** Only allow redirects to pages on this site, never to another website. */
export function safeNext(next: string | null, fallback = "/account") {
  if (!next || !next.startsWith("/")) return fallback;
  // Read it the way the browser will. Browsers drop tabs and line breaks from URLs,
  // so "/<tab>/evil.example" becomes "//evil.example": another site. Only a path on
  // this site is allowed.
  const origin = "https://store.invalid";
  try {
    const url = new URL(next, origin);
    // "/.//evil.example" is on this site, but its cleaned-up path is "//evil.example",
    // which would be read as another site when used as a link.
    if (url.origin !== origin || url.pathname.startsWith("//")) return fallback;
    return url.pathname + url.search + url.hash;
  } catch {
    return fallback;
  }
}
