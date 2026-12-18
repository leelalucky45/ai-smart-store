import type { Resolution, ReturnReason, ReturnStatus } from "./types";

export const RETURN_STATUS_LABELS: Record<ReturnStatus, string> = {
  pending_review: "Pending review",
  additional_info_required: "More information needed",
  approved: "Approved",
  rejected: "Rejected",
  pickup_scheduled: "Pickup scheduled",
  item_received: "Item received",
  refund_processing: "Refund processing",
  refunded: "Refunded",
  replacement_processing: "Replacement processing",
  replacement_shipped: "Replacement shipped",
  completed: "Completed",
};

export const RETURN_STATUS_STYLES: Record<ReturnStatus, string> = {
  pending_review: "bg-amber-50 text-amber-900",
  additional_info_required: "bg-orange-50 text-orange-900",
  approved: "bg-blue-50 text-blue-800",
  rejected: "bg-red-50 text-red-800",
  pickup_scheduled: "bg-indigo-50 text-indigo-800",
  item_received: "bg-indigo-50 text-indigo-800",
  refund_processing: "bg-blue-50 text-blue-800",
  refunded: "bg-green-50 text-green-800",
  replacement_processing: "bg-blue-50 text-blue-800",
  replacement_shipped: "bg-green-50 text-green-800",
  completed: "bg-green-50 text-green-800",
};

/** What happens next, in the customer's words. Never promises dates. */
export const RETURN_STATUS_HELP: Record<ReturnStatus, string> = {
  pending_review: "Our team will review your request and photos. You'll see the decision here.",
  additional_info_required: "We need more information before we can decide. Please answer below.",
  approved: "Your return is approved. A pickup will be arranged.",
  rejected: "Your return request was not approved.",
  pickup_scheduled: "A pickup has been scheduled for the item.",
  item_received: "We've received the returned item.",
  refund_processing: "Your refund is being processed (simulated: no real money moves).",
  refunded: "Your refund is complete (simulated).",
  replacement_processing: "Your replacement is being prepared.",
  replacement_shipped: "Your replacement is on its way.",
  completed: "This return is complete.",
};

export const REASON_LABELS: Record<ReturnReason, string> = {
  damaged: "Damaged product",
  defective: "Defective product",
  wrong_item: "Wrong product received",
  missing_parts: "Missing parts or accessories",
  size_fit: "Incorrect size or fit",
  not_as_described: "Product not as described",
  quality_issue: "Quality issue",
  changed_mind: "Changed my mind",
  other: "Other",
};

export const RESOLUTION_LABELS: Record<Resolution, string> = {
  refund: "Refund",
  replacement: "Replacement",
};
