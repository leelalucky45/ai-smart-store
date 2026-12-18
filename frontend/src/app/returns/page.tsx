import type { Metadata } from "next";
import ReturnList from "@/components/ReturnList";

export const metadata: Metadata = {
  title: "Your returns | AI Smart Store",
  robots: { index: false },
};

export default function ReturnsPage() {
  return (
    <div className="mx-auto max-w-3xl space-y-6 pb-16">
      <h1 className="text-3xl font-semibold tracking-tight">Your returns</h1>
      <ReturnList />
    </div>
  );
}
