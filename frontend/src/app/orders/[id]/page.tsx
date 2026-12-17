import type { Metadata } from "next";
import { Suspense } from "react";
import OrderView from "@/components/OrderView";

export const metadata: Metadata = {
  title: "Your order | AI Smart Store",
  robots: { index: false },
};

type Props = PageProps<"/orders/[id]">;

export default function OrderPage({ params, searchParams }: Props) {
  return (
    <div className="mx-auto max-w-3xl space-y-6 pb-16">
      <h1 className="text-3xl font-semibold tracking-tight">Your order</h1>
      {/* The address is only known when the page is requested, so it is read here. */}
      <Suspense fallback={<p className="text-slate-600">Loading your order…</p>}>
        <Content params={params} searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

async function Content({ params, searchParams }: Props) {
  const { id } = await params;
  const { placed } = await searchParams;
  return <OrderView id={id} justPlaced={placed === "1"} />;
}
