import type { Metadata } from "next";
import OrderList from "@/components/OrderList";

export const metadata: Metadata = {
  title: "Your orders | AI Smart Store",
  robots: { index: false },
};

export default function OrdersPage() {
  return (
    <div className="mx-auto max-w-3xl space-y-6 pb-16">
      <h1 className="text-3xl font-semibold tracking-tight">Your orders</h1>
      <OrderList />
    </div>
  );
}
