import Link from "next/link";

export default function NotFound() {
  return (
    <div className="space-y-4 py-16 text-center">
      <h1 className="text-2xl font-semibold">We couldn&apos;t find that page</h1>
      <p className="text-slate-600">The product or page may have been removed.</p>
      <Link href="/" className="inline-block text-accent hover:underline">
        See all products
      </Link>
    </div>
  );
}
