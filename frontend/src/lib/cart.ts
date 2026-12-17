"use client";

import { useSyncExternalStore } from "react";
import type { Product } from "./types";

// The cart stores only ids and quantities. Names, prices and stock always come
// from the backend, so a saved cart can never show an outdated price.
export type CartItem = { productId: string; quantity: number };

const STORAGE_KEY = "smart-store-cart";
const listeners = new Set<() => void>();
let savedText: string | null = null;
let savedItems: CartItem[] = [];

function isCartItem(value: unknown): value is CartItem {
  const item = value as CartItem | null;
  return (
    typeof item?.productId === "string" &&
    Number.isInteger(item.quantity) &&
    item.quantity > 0
  );
}

function readCart(): CartItem[] {
  const text = localStorage.getItem(STORAGE_KEY);
  // React needs the same array back when nothing has changed.
  if (text === savedText) return savedItems;
  savedText = text;
  try {
    const parsed: unknown = JSON.parse(text ?? "[]");
    savedItems = Array.isArray(parsed) ? parsed.filter(isCartItem) : [];
  } catch {
    savedItems = [];
  }
  return savedItems;
}

function saveCart(items: CartItem[]) {
  localStorage.setItem(STORAGE_KEY, JSON.stringify(items));
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  // "storage" fires when another tab changes the cart.
  window.addEventListener("storage", listener);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", listener);
  };
}

/** The current cart, or null until the browser has loaded it. */
export function useCart(): CartItem[] | null {
  return useSyncExternalStore<CartItem[] | null>(subscribe, readCart, () => null);
}

export function setQuantity(productId: string, quantity: number) {
  const items = readCart();
  if (items.some((item) => item.productId === productId)) {
    saveCart(
      items.map((item) =>
        item.productId === productId ? { productId, quantity } : item,
      ),
    );
  } else {
    saveCart([...items, { productId, quantity }]);
  }
}

export function addToCart(productId: string, stock: number) {
  const current = readCart().find((item) => item.productId === productId);
  const quantity = (current?.quantity ?? 0) + 1;
  if (quantity <= stock) setQuantity(productId, quantity);
}

export function removeFromCart(productId: string) {
  saveCart(readCart().filter((item) => item.productId !== productId));
}

/** Lowers quantities that are now higher than the available stock. */
export function limitCartToStock(products: Product[]) {
  for (const item of readCart()) {
    const stock = products.find((product) => product.id === item.productId)?.stock;
    if (stock && item.quantity > stock) setQuantity(item.productId, stock);
  }
}

/** Empties the cart, after an order has been placed. */
export function clearCart() {
  saveCart([]);
}
