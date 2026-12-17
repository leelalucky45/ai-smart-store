import type { Metadata } from "next";
import { Suspense } from "react";
import RegisterForm from "@/components/RegisterForm";

export const metadata: Metadata = { title: "Create an account | AI Smart Store" };

export default function RegisterPage() {
  return (
    <div className="mx-auto max-w-sm space-y-6 pb-16">
      <h1 className="text-3xl font-semibold tracking-tight">Create an account</h1>
      <div className="rounded-xl border border-slate-200 bg-white p-6">
        <Suspense>
          <RegisterForm />
        </Suspense>
      </div>
    </div>
  );
}
