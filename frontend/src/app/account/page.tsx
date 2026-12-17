import type { Metadata } from "next";
import AccountView from "@/components/AccountView";

export const metadata: Metadata = {
  title: "Your account | AI Smart Store",
  robots: { index: false },
};

export default function AccountPage() {
  return (
    <div className="mx-auto max-w-2xl space-y-6 pb-16">
      <h1 className="text-3xl font-semibold tracking-tight">Your account</h1>
      <AccountView />
    </div>
  );
}
