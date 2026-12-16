export default function Loading() {
  return (
    <div role="status" className="space-y-6">
      <p className="text-sm text-slate-600">Loading product…</p>
      <div className="h-96 animate-pulse rounded-xl border border-slate-200 bg-slate-100" />
    </div>
  );
}
