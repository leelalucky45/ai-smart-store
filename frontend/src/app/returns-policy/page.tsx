import type { Metadata } from "next";
import Link from "next/link";
import { Suspense } from "react";
import ErrorMessage from "@/components/ErrorMessage";
import { getReturnPolicy } from "@/lib/api";
import { returnSummary } from "@/lib/format";
import type { ReturnPolicyOverview } from "@/lib/types";

export const metadata: Metadata = { title: "Return policy | AI Smart Store" };

export default function ReturnPolicyPage() {
  return (
    <div className="mx-auto max-w-3xl space-y-8 pb-16">
      <header className="space-y-2">
        <h1 className="text-3xl font-semibold tracking-tight">Return policy</h1>
        <p className="text-slate-600">
          These are sample rules for a demonstration store, not legal advice.
        </p>
      </header>
      {/* Built from the live catalogue, so each category shows its current rules. */}
      <Suspense fallback={<p role="status" className="text-slate-600">Loading the return policy…</p>}>
        <PolicyDetails />
      </Suspense>
      <Link href="/orders" className="inline-block text-accent hover:underline">
        Go to your orders
      </Link>
    </div>
  );
}

async function PolicyDetails() {
  let policy: ReturnPolicyOverview;
  try {
    policy = await getReturnPolicy();
  } catch {
    return <ErrorMessage>We couldn&apos;t load the return policy.</ErrorMessage>;
  }

  // Each category's most common rule comes first (the backend sorts by product count).
  const byCategory = new Map<string, ReturnPolicyOverview["categories"]>();
  for (const rule of policy.categories) {
    byCategory.set(rule.category, [...(byCategory.get(rule.category) ?? []), rule]);
  }

  return (
    <>
      <section aria-labelledby="basics-heading" className="space-y-2 rounded-xl border border-slate-200 bg-white p-6">
        <h2 id="basics-heading" className="text-lg font-semibold">
          How returns work
        </h2>
        <ul className="list-disc space-y-1 pl-5 text-sm text-slate-700">
          <li>
            The return window starts on the day your order is <strong>delivered</strong>, not the day you placed
            it.
          </li>
          <li>
            Each product&apos;s policy is saved with your order. If we change a policy later, your order keeps
            the rules it was bought with.
          </li>
          <li>
            Refunds are the price you paid for the returned items. Delivery charges aren&apos;t refunded.
          </li>
          <li>A replacement is offered only if the product allows it and is in stock.</li>
          <li>
            Each return is checked against these rules automatically and reviewed by our team. The AI assistant
            can help you through it, but it can&apos;t approve or reject a return.
          </li>
        </ul>
      </section>

      <section aria-labelledby="categories-heading" className="space-y-3 rounded-xl border border-slate-200 bg-white p-6">
        <h2 id="categories-heading" className="text-lg font-semibold">
          Return windows by category
        </h2>
        <p className="text-sm text-slate-600">
          Each product page shows its exact policy. Where a category has more than one rule, the most common is
          listed first.
        </p>
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="border-b border-slate-200 text-slate-600">
              <tr>
                <th scope="col" className="py-2 pr-4 font-medium">
                  Category
                </th>
                <th scope="col" className="py-2 font-medium">
                  Policy
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {[...byCategory].map(([category, rules]) => (
                <tr key={category}>
                  <th scope="row" className="py-2 pr-4 align-top font-medium">
                    {category}
                  </th>
                  <td className="py-2">
                    {rules.map((rule) => (
                      <p key={`${rule.return_eligibility}-${rule.return_window_days}`}>
                        {returnSummary(rule)}
                        {rules.length > 1 && (
                          <span className="text-slate-500">
                            {" "}
                            ({rule.products} {rule.products === 1 ? "product" : "products"})
                          </span>
                        )}
                      </p>
                    ))}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <section aria-labelledby="reasons-heading" className="space-y-3 rounded-xl border border-slate-200 bg-white p-6">
        <h2 id="reasons-heading" className="text-lg font-semibold">
          Reasons for a return
        </h2>
        <ul className="divide-y divide-slate-100 text-sm">
          {policy.reasons.map((reason) => (
            <li key={reason.code} className="flex flex-wrap justify-between gap-2 py-2">
              <span className="font-medium">{reason.label}</span>
              <span className="text-slate-600">
                {[
                  reason.evidence_required && "Photo needed",
                  reason.comments_required && "Description needed",
                  reason.defects_only_allowed ? "Accepted for all returnable items" : "Not for defects-only items",
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </span>
            </li>
          ))}
        </ul>
        <p className="text-sm text-slate-600">
          Some items, such as opened personal care products, can be returned only if they arrived damaged,
          defective, incomplete or were the wrong item.
        </p>
      </section>

      <section aria-labelledby="photos-heading" className="space-y-2 rounded-xl border border-slate-200 bg-white p-6">
        <h2 id="photos-heading" className="text-lg font-semibold">
          Photos
        </h2>
        <p className="text-sm text-slate-700">
          Claims about damaged, defective, wrong or incomplete items need at least one photo. You can upload up to{" "}
          {policy.max_images} images (JPEG, PNG or WebP, up to {policy.max_image_mb} MB each). Photos are stored
          privately and only our support team can see them.
        </p>
      </section>
    </>
  );
}
