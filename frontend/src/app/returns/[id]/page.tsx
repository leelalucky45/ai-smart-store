import type { Metadata } from "next";
import { Suspense } from "react";
import ReturnView from "@/components/ReturnView";

export const metadata: Metadata = {
  title: "Your return | AI Smart Store",
  robots: { index: false },
};

type Props = PageProps<"/returns/[id]">;

export default function ReturnPage({ params, searchParams }: Props) {
  return (
    <div className="mx-auto max-w-3xl space-y-6 pb-16">
      <h1 className="text-3xl font-semibold tracking-tight">Your return</h1>
      <Suspense fallback={<p className="text-slate-600">Loading your return…</p>}>
        <Content params={params} searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

async function Content({ params, searchParams }: Props) {
  const { id } = await params;
  const { submitted } = await searchParams;
  return <ReturnView id={id} justSubmitted={submitted === "1"} />;
}
