"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import {
  useCallback,
  useEffect,
  useState,
  type FormEvent,
  type ReactNode,
} from "react";
import {
  ApiError,
  getCheckoutConfig,
  getQuote,
  getSavedAddress,
  placeOrder,
  type CartLine,
} from "@/lib/api";
import { clearCart, useCart, type CartItem } from "@/lib/cart";
import { formatPrice, returnSummary } from "@/lib/format";
import { refreshUser, useUser } from "@/lib/session";
import type {
  CheckoutConfig,
  Order,
  PaymentMethod,
  Quote,
  QuoteProblem,
  SavedAddress,
  User,
} from "@/lib/types";
import ErrorMessage from "./ErrorMessage";
import { inputStyle } from "./LoginForm";
import ProductImage from "./ProductImage";

const PAYMENT_OPTIONS: { value: PaymentMethod; label: string; hint: string }[] =
  [
    {
      value: "cod",
      label: "Cash on Delivery",
      hint: "Pay the courier when your order arrives.",
    },
    {
      value: "upi",
      label: "UPI (demo)",
      hint: "Simulated: no UPI app opens and no money moves.",
    },
    {
      value: "card",
      label: "Card (demo)",
      hint: "Simulated: no card details are asked for.",
    },
  ];

export default function CheckoutView() {
  const user = useUser();
  const cart = useCart();
  const router = useRouter();
  // Set once the order exists, so emptying the cart doesn't flash "cart is empty".
  const [placedId, setPlacedId] = useState<string | null>(null);

  useEffect(() => {
    if (user === null) router.replace("/login?next=/checkout");
  }, [user, router]);

  function handlePlaced(order: Order) {
    setPlacedId(order.id);
    clearCart();
    router.replace(`/orders/${order.id}?placed=1`);
  }

  if (placedId) {
    return (
      <p role="status" className="text-slate-600">
        Order placed. Opening your order…
      </p>
    );
  }
  if (!user || cart === null) {
    return (
      <p role="status" className="text-slate-600">
        Loading checkout…
      </p>
    );
  }
  if (cart.length === 0) {
    return (
      <div className="space-y-3 rounded-xl border border-slate-200 bg-white p-8 text-center">
        <p className="text-slate-600">
          Your cart is empty, so there is nothing to check out.
        </p>
        <Link href="/" className="inline-block text-accent hover:underline">
          Browse products
        </Link>
      </div>
    );
  }
  return <CheckoutForm user={user} cart={cart} onPlaced={handlePlaced} />;
}

type Loaded = {
  config: CheckoutConfig;
  quote: Quote;
  saved: SavedAddress | null;
};

function CheckoutForm({
  user,
  cart,
  onPlaced,
}: {
  user: User;
  cart: CartItem[];
  onPlaced: (order: Order) => void;
}) {
  const [data, setData] = useState<Loaded | null>(null);
  const [loadFailed, setLoadFailed] = useState(false);
  const [method, setMethod] = useState<PaymentMethod>("cod");
  // One key per checkout attempt: a double click or a retry after a network error
  // sends the same key, so the backend returns the same order instead of a second one.
  const [attemptKey, setAttemptKey] = useState(() => crypto.randomUUID());
  const [isPlacing, setIsPlacing] = useState(false);
  const [error, setError] = useState<ReactNode>("");

  const lines: CartLine[] = cart.map((item) => ({
    product_id: item.productId,
    quantity: item.quantity,
  }));
  const linesKey = JSON.stringify(lines);

  const load = useCallback(async () => {
    try {
      const items = JSON.parse(linesKey) as CartLine[];
      const [config, quote, saved] = await Promise.all([
        getCheckoutConfig(),
        getQuote(items),
        getSavedAddress(),
      ]);
      setData({ config, quote, saved });
      setLoadFailed(false);
    } catch (error) {
      if (error instanceof ApiError && error.status === 401)
        return void refreshUser();
      setLoadFailed(true);
    }
  }, [linesKey]);

  useEffect(() => {
    void (async () => load())();
  }, [load]);

  if (loadFailed) {
    return (
      <ErrorMessage onRetry={load}>
        We couldn&apos;t load checkout.
      </ErrorMessage>
    );
  }
  if (!data) {
    return (
      <p role="status" className="text-slate-600">
        Loading checkout…
      </p>
    );
  }
  const { config, quote, saved } = data;
  const isOnline = method !== "cod";

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (isPlacing) return;
    const form = new FormData(event.currentTarget);
    const text = (name: string) => String(form.get(name) ?? "").trim();
    setIsPlacing(true);
    setError("");
    try {
      const result = await placeOrder({
        idempotency_key: attemptKey,
        items: lines,
        delivery: {
          customer_name: text("customer_name"),
          email: text("email"),
          phone: text("phone"),
          address_line1: text("address_line1"),
          address_line2: text("address_line2"),
          city: text("city"),
          state: text("state"),
          postal_code: text("postal_code"),
        },
        payment: {
          method,
          simulate:
            isOnline && text("simulate") === "failure" ? "failure" : "success",
        },
        expected_total: quote.total,
        save_address: form.get("save_address") === "on",
      });
      if (result.kind === "placed") return onPlaced(result.order);
      setAttemptKey(crypto.randomUUID()); // A new attempt after a failed payment.
      setError(`${result.detail} Try again, or choose Cash on Delivery.`);
    } catch (error) {
      const status = error instanceof ApiError ? error.status : 0;
      if (status === 401) return void refreshUser();
      if (status === 409) {
        // Stock or prices changed: nothing was charged. Show the new figures.
        setAttemptKey(crypto.randomUUID());
        await load();
        setError(
          (error as ApiError).detail || "Your cart changed. Please review it.",
        );
      } else if (status === 422) {
        setError(
          "Check the delivery details: the mobile number needs 10 digits and the PIN code 6.",
        );
      } else if (status === 429) {
        setError("Too many attempts. Please wait a minute and try again.");
      } else {
        // The outcome is unknown, so keep the same key: retrying can't order twice.
        setError(
          "We couldn't confirm your order. Check your connection and try again; you won't be charged twice.",
        );
      }
    } finally {
      setIsPlacing(false);
    }
  }

  return (
    <form
      onSubmit={handleSubmit}
      className="grid items-start gap-6 lg:grid-cols-[1fr_22rem]"
    >
      <div className="space-y-6">
        <p className="rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
          <strong>Demo store:</strong> online payments are simulated. No money
          is taken, and we never ask for card numbers, CVVs or UPI PINs.
        </p>

        <fieldset className="rounded-xl border border-slate-200 bg-white p-6">
          {/* Floating the legend puts it inside the box instead of on its border. */}
          <legend className="float-left mb-4 w-full text-lg font-semibold">
            Delivery details
          </legend>
          <div className="clear-both space-y-4">
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Full name">
                <input
                  name="customer_name"
                  required
                  maxLength={200}
                  autoComplete="name"
                  defaultValue={saved?.full_name ?? user.full_name}
                  className={inputStyle}
                />
              </Field>
              <Field label="Mobile number">
                <input
                  type="tel"
                  name="phone"
                  required
                  maxLength={20}
                  autoComplete="tel-national"
                  pattern="[+0-9 \-]{10,20}"
                  title="A 10-digit Indian mobile number"
                  defaultValue={saved?.phone ?? user.phone ?? ""}
                  className={inputStyle}
                />
              </Field>
            </div>
            <Field label="Email">
              <input
                type="email"
                name="email"
                required
                maxLength={254}
                autoComplete="email"
                defaultValue={user.email}
                className={inputStyle}
              />
            </Field>
            <Field label="Address (house, building, street)">
              <input
                name="address_line1"
                required
                maxLength={300}
                autoComplete="address-line1"
                defaultValue={saved?.line1}
                className={inputStyle}
              />
            </Field>
            <Field label="Area or landmark (optional)">
              <input
                name="address_line2"
                maxLength={300}
                autoComplete="address-line2"
                defaultValue={saved?.line2}
                className={inputStyle}
              />
            </Field>
            <div className="grid gap-4 sm:grid-cols-3">
              <Field label="City">
                <input
                  name="city"
                  required
                  maxLength={100}
                  autoComplete="address-level2"
                  defaultValue={saved?.city}
                  className={inputStyle}
                />
              </Field>
              <Field label="State">
                <select
                  name="state"
                  required
                  defaultValue={saved?.state ?? ""}
                  autoComplete="address-level1"
                  className={inputStyle}
                >
                  <option value="" disabled>
                    Choose…
                  </option>
                  {config.states.map((state) => (
                    <option key={state}>{state}</option>
                  ))}
                </select>
              </Field>
              <Field label="PIN code">
                <input
                  name="postal_code"
                  required
                  inputMode="numeric"
                  maxLength={6}
                  pattern="[1-9][0-9]{5}"
                  title="A 6-digit PIN code"
                  autoComplete="postal-code"
                  defaultValue={saved?.postal_code}
                  className={inputStyle}
                />
              </Field>
            </div>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" name="save_address" defaultChecked />
              Save this address for next time
            </label>
          </div>
        </fieldset>

        <fieldset className="rounded-xl border border-slate-200 bg-white p-6">
          <legend className="float-left mb-4 w-full text-lg font-semibold">
            Payment
          </legend>
          <div className="clear-both space-y-3">
            {PAYMENT_OPTIONS.map((option) => (
              <label
                key={option.value}
                className="flex cursor-pointer gap-3 rounded-lg border border-slate-200 p-3 has-[:checked]:border-accent has-[:checked]:bg-teal-50"
              >
                <input
                  type="radio"
                  name="method"
                  value={option.value}
                  checked={method === option.value}
                  onChange={() => setMethod(option.value)}
                  className="mt-1"
                />
                <span>
                  <span className="block font-medium">{option.label}</span>
                  <span className="block text-sm text-slate-600">
                    {option.hint}
                  </span>
                </span>
              </label>
            ))}
            {isOnline && (
              <fieldset className="space-y-2 rounded-lg bg-slate-50 p-4">
                <legend className="text-sm font-medium">
                  Simulated payment result
                </legend>
                <label className="flex items-center gap-2 text-sm">
                  <input
                    type="radio"
                    name="simulate"
                    value="success"
                    defaultChecked
                  />
                  Payment succeeds
                </label>
                <label className="flex items-center gap-2 text-sm">
                  <input type="radio" name="simulate" value="failure" />
                  Payment fails (to test what customers see)
                </label>
              </fieldset>
            )}
          </div>
        </fieldset>
      </div>

      <Summary
        quote={quote}
        config={config}
        isOnline={isOnline}
        isPlacing={isPlacing}
        error={error}
      />
    </form>
  );
}

function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="block space-y-1">
      <span className="text-sm font-medium">{label}</span>
      {children}
    </label>
  );
}

function problemText(problem: QuoteProblem) {
  const name = problem.name ?? "A product in your cart";
  if (problem.reason === "unavailable") return `${name} is no longer sold.`;
  if (problem.reason === "out_of_stock") return `${name} is sold out.`;
  return `Only ${problem.available} of ${name} left.`;
}

function Summary({
  quote,
  config,
  isOnline,
  isPlacing,
  error,
}: {
  quote: Quote;
  config: CheckoutConfig;
  isOnline: boolean;
  isPlacing: boolean;
  error: ReactNode;
}) {
  const count = quote.lines.reduce((sum, line) => sum + line.quantity, 0);
  const blocked = quote.problems.length > 0 || quote.lines.length === 0;

  return (
    <section
      aria-labelledby="summary-heading"
      className="space-y-4 rounded-xl border border-slate-200 bg-white p-5 lg:sticky lg:top-20"
    >
      <h2 id="summary-heading" className="text-lg font-semibold">
        Order summary
      </h2>
      <ul className="divide-y divide-slate-100">
        {quote.lines.map((line) => (
          <li key={line.product_id} className="flex gap-3 py-3">
            <ProductImage
              src={line.image_url}
              alt=""
              className="h-14 w-14 shrink-0 rounded-md"
            />
            <div className="min-w-0 flex-1 text-sm">
              <p className="font-medium">{line.name}</p>
              <p className="text-slate-600">
                {line.quantity} × {formatPrice(line.unit_price)}
              </p>
              <p className="text-xs text-slate-500">{returnSummary(line)}</p>
            </div>
            <p className="text-sm font-medium">
              {formatPrice(line.line_total)}
            </p>
          </li>
        ))}
      </ul>

      {quote.problems.length > 0 && (
        <div
          role="alert"
          className="space-y-1 rounded-lg bg-red-50 p-3 text-sm text-red-900"
        >
          {quote.problems.map((problem) => (
            <p key={problem.product_id}>{problemText(problem)}</p>
          ))}
          <Link href="/cart" className="inline-block font-medium underline">
            Update your cart
          </Link>
        </div>
      )}

      <dl className="space-y-1 border-t border-slate-200 pt-3 text-sm">
        <div className="flex justify-between">
          <dt>
            Subtotal ({count} {count === 1 ? "item" : "items"})
          </dt>
          <dd>{formatPrice(quote.subtotal)}</dd>
        </div>
        <div className="flex justify-between">
          <dt>Delivery</dt>
          <dd>
            {quote.delivery_charge === 0
              ? "Free"
              : formatPrice(quote.delivery_charge)}
          </dd>
        </div>
        {quote.delivery_charge > 0 && (
          <p className="text-xs text-slate-500">
            Free delivery on orders from{" "}
            {formatPrice(config.free_delivery_from)}.
          </p>
        )}
        <div className="flex justify-between border-t border-slate-200 pt-2 text-base font-semibold">
          <dt>Total</dt>
          <dd>{formatPrice(quote.total)}</dd>
        </div>
      </dl>

      {error && (
        <p role="alert" className="text-sm text-red-700">
          {error}
        </p>
      )}
      <button
        type="submit"
        disabled={isPlacing || blocked}
        className="w-full rounded-lg bg-accent px-5 py-3 font-medium text-white hover:bg-accent-dark disabled:opacity-60"
      >
        {isPlacing
          ? "Placing your order…"
          : isOnline
            ? `Pay ${formatPrice(quote.total)} (simulated)`
            : `Place order · ${formatPrice(quote.total)}`}
      </button>
      <p className="text-xs text-slate-500">
        Return windows start on the delivery date. The policy shown is the one
        that will apply to this order.{" "}
        <Link href="/returns-policy" target="_blank" className="text-accent hover:underline">
          Read the return policy
        </Link>
      </p>
    </section>
  );
}
