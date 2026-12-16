"use client";

import { addToCart, useCart } from "@/lib/cart";

type Props = { productId: string; productName: string; stock: number };

export default function AddToCartButton({ productId, productName, stock }: Props) {
  const cart = useCart();
  const inCart = cart?.find((item) => item.productId === productId)?.quantity ?? 0;

  let label = "Add to cart";
  if (inCart > 0) label = `Add more (${inCart})`;
  if (inCart >= stock) label = "All in cart";
  if (stock === 0) label = "Sold out";

  return (
    <button
      type="button"
      onClick={() => addToCart(productId, stock)}
      disabled={cart === null || inCart >= stock}
      aria-label={`${label}: ${productName}`}
      className="w-full rounded-lg bg-accent px-4 py-2.5 text-sm font-medium text-white transition-colors enabled:hover:bg-accent-dark disabled:cursor-not-allowed disabled:bg-slate-200 disabled:text-slate-600"
    >
      {label}
    </button>
  );
}
