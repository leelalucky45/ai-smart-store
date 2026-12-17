"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { getProducts } from "@/lib/api";
import {
  limitCartToStock,
  removeFromCart,
  setQuantity,
  useCart,
  type CartItem,
} from "@/lib/cart";
import { formatPrice } from "@/lib/format";
import type { Product } from "@/lib/types";
import ErrorMessage from "./ErrorMessage";
import ProductImage from "./ProductImage";
import StockLabel from "./StockLabel";

export default function CartView() {
  const cart = useCart();
  const [products, setProducts] = useState<Product[] | null>(null);
  const [failed, setFailed] = useState(false);

  async function loadProducts() {
    try {
      const latest = await getProducts();
      limitCartToStock(latest);
      setProducts(latest);
      setFailed(false);
    } catch {
      setFailed(true);
    }
  }

  useEffect(() => {
    // Fetch on every visit so prices and stock are current.
    void (async () => loadProducts())();
  }, []);

  if (cart?.length === 0) {
    return (
      <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-8 text-center">
        <p className="text-slate-600">Your cart is empty.</p>
        <Link href="/" className="inline-block text-accent hover:underline">
          Browse products
        </Link>
      </div>
    );
  }
  if (failed) {
    return (
      <ErrorMessage onRetry={loadProducts}>We couldn&apos;t load your cart.</ErrorMessage>
    );
  }
  if (!cart || !products) {
    return (
      <p role="status" className="text-slate-600">
        Loading your cart…
      </p>
    );
  }

  const rows = cart.map((item) => ({
    item,
    product: products.find((product) => product.id === item.productId),
  }));
  const available = rows.filter((row) => row.product && row.product.stock > 0);
  const count = available.reduce((sum, { item }) => sum + item.quantity, 0);
  // Add up whole cents, because decimals like 19.99 aren't exact in JavaScript.
  const totalCents = available.reduce(
    (sum, { item, product }) => sum + Math.round(product!.price * 100) * item.quantity,
    0,
  );

  return (
    <div className="grid items-start gap-6 lg:grid-cols-[1fr_18rem]">
      <ul className="divide-y divide-slate-200 rounded-xl border border-slate-200 bg-white">
        {rows.map(({ item, product }) => (
          <CartRow key={item.productId} item={item} product={product} />
        ))}
      </ul>
      <section
        aria-label="Summary"
        className="space-y-2 rounded-xl border border-slate-200 bg-white p-5"
      >
        <p className="flex justify-between">
          <span>
            Total ({count} {count === 1 ? "item" : "items"})
          </span>
          <span className="font-semibold">{formatPrice(totalCents / 100)}</span>
        </p>
        <p className="text-sm text-slate-600">Delivery charges are shown at checkout.</p>
        {count > 0 && (
          <Link
            href="/checkout"
            className="block rounded-lg bg-accent px-5 py-2.5 text-center font-medium text-white hover:bg-accent-dark"
          >
            Proceed to checkout
          </Link>
        )}
      </section>
    </div>
  );
}

function CartRow({ item, product }: { item: CartItem; product?: Product }) {
  const name = product?.name ?? "This product is no longer available";
  const stepStyle =
    "h-9 w-9 rounded-lg border border-slate-300 text-lg leading-none hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-40";

  return (
    <li className="flex gap-4 p-4">
      <ProductImage
        src={product?.image_url ?? null}
        alt=""
        className="h-20 w-20 shrink-0 rounded-lg"
      />
      <div className="flex min-w-0 flex-1 flex-col gap-2">
        <div className="flex justify-between gap-4">
          {product ? (
            <Link href={`/products/${product.id}`} className="font-medium hover:underline">
              {name}
            </Link>
          ) : (
            <p className="text-slate-600">{name}</p>
          )}
          {product && product.stock > 0 && (
            <span className="font-semibold">
              {formatPrice((Math.round(product.price * 100) * item.quantity) / 100)}
            </span>
          )}
        </div>
        {product && (
          <p className="flex gap-3 text-sm text-slate-600">
            {formatPrice(product.price)} each <StockLabel stock={product.stock} />
          </p>
        )}
        <div className="flex items-center justify-between">
          {product && product.stock > 0 ? (
            <div className="flex items-center gap-2">
              <button
                type="button"
                className={stepStyle}
                aria-label={`Decrease quantity of ${name}`}
                disabled={item.quantity <= 1}
                onClick={() => setQuantity(item.productId, item.quantity - 1)}
              >
                −
              </button>
              <span aria-live="polite" className="w-8 text-center">
                {item.quantity}
              </span>
              <button
                type="button"
                className={stepStyle}
                aria-label={`Increase quantity of ${name}`}
                disabled={item.quantity >= product.stock}
                onClick={() => setQuantity(item.productId, item.quantity + 1)}
              >
                +
              </button>
            </div>
          ) : (
            <span />
          )}
          <button
            type="button"
            onClick={() => removeFromCart(item.productId)}
            aria-label={`Remove ${name}`}
            className="rounded-lg px-3 py-2 text-sm text-red-700 hover:bg-red-50"
          >
            Remove
          </button>
        </div>
      </div>
    </li>
  );
}
