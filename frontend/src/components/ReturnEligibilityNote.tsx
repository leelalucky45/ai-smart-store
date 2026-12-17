import { formatDate } from "@/lib/format";
import type { ItemEligibility } from "@/lib/types";

/** One order item's return status, as the backend's rules decided it. */
export default function ReturnEligibilityNote({ item }: { item: ItemEligibility }) {
  if (item.eligible && item.return_deadline) {
    const some = item.returnable_quantity < item.ordered_quantity;
    return (
      <p className="mt-1 rounded-md bg-green-50 px-2 py-1 text-xs text-green-900">
        <span className="font-medium">Return window open</span> until{" "}
        {formatDate(item.return_deadline)} ({item.days_left}{" "}
        {item.days_left === 1 ? "day" : "days"} left)
        {some && ` · ${item.returnable_quantity} of ${item.ordered_quantity} can still be returned`}
      </p>
    );
  }
  return (
    <p className="mt-1 rounded-md bg-slate-100 px-2 py-1 text-xs text-slate-700">
      <span className="font-medium">Return not available:</span> {item.summary}
    </p>
  );
}
