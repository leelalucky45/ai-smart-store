import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import ReturnForm from "@/components/ReturnForm";

export const metadata: Metadata = {
  title: "Return an item | AI Smart Store",
  robots: { index: false },
};

type Props = PageProps<"/returns/new">;

export default function NewReturnPage({ searchParams }: Props) {
  return (
    <div className="mx-auto max-w-3xl space-y-6 pb-16">
      <h1 className="text-3xl font-semibold tracking-tight">Return an item</h1>
      {/* The item is only known when the page is requested, so it is read here. */}
      <Suspense fallback={<p className="text-slate-600">Loading…</p>}>
        <Content searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

async function Content({ searchParams }: Pick<Props, "searchParams">) {
  const { order, item } = await searchParams;
  if (typeof order !== "string" || typeof item !== "string") {
    return (
      <p className="text-slate-600">
        Choose the item to return from{" "}
        <Link href="/orders" className="text-accent hover:underline">
          your orders
        </Link>
        .
      </p>
    );
  }
  return <ReturnForm orderId={order} itemId={item} />;
}
