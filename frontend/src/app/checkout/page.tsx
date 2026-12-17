import type { Metadata } from "next";
import CheckoutView from "@/components/CheckoutView";

export const metadata: Metadata = {
  title: "Checkout | AI Smart Store",
  robots: { index: false },
};

export default function CheckoutPage() {
  return (
    // The bottom padding keeps the last field clear of the chat button.
    <div className="space-y-6 pb-16">
      <h1 className="text-3xl font-semibold tracking-tight">Checkout</h1>
      <CheckoutView />
    </div>
  );
}
