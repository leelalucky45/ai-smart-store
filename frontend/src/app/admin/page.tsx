import type { Metadata } from "next";
import AdminPanel from "@/components/AdminPanel";

export const metadata: Metadata = {
  title: "Manage products | AI Smart Store",
  robots: { index: false },
};

export default function AdminPage() {
  return (
    // The bottom padding keeps the last row clear of the chat button.
    <div className="space-y-6 pb-16">
      <h1 className="text-3xl font-semibold tracking-tight">Manage products</h1>
      <AdminPanel />
    </div>
  );
}
