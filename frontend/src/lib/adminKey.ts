"use client";

import { useSyncExternalStore } from "react";

// sessionStorage belongs to one browser tab and is cleared when the tab closes.
const STORAGE_KEY = "smart-store-admin-key";
const listeners = new Set<() => void>();

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

/** The signed-in admin's key, "" when signed out, or null while the page loads. */
export function useAdminKey(): string | null {
  return useSyncExternalStore<string | null>(
    subscribe,
    () => sessionStorage.getItem(STORAGE_KEY) ?? "",
    () => null,
  );
}

/** Saves the key. An empty key signs the admin out. */
export function setAdminKey(key: string) {
  if (key) sessionStorage.setItem(STORAGE_KEY, key);
  else sessionStorage.removeItem(STORAGE_KEY);
  listeners.forEach((listener) => listener());
}
