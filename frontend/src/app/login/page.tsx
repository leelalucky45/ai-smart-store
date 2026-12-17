import type { Metadata } from "next";
import { Suspense } from "react";
import LoginForm from "@/components/LoginForm";

export const metadata: Metadata = { title: "Sign in | AI Smart Store" };

export default function LoginPage() {
  return (
    <div className="mx-auto max-w-sm space-y-6 pb-16">
      <h1 className="text-3xl font-semibold tracking-tight">Sign in</h1>
      <div className="rounded-xl border border-slate-200 bg-white p-6">
        {/* The form reads ?next= from the address, which needs a Suspense boundary. */}
        <Suspense>
          <LoginForm />
        </Suspense>
      </div>
    </div>
  );
}
