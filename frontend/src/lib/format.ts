import type { Product } from "./types";

const wholeRupees = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0,
});
const rupeesAndPaise = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR" });

// Indian grouping and the rupee sign: ₹12,999, ₹1,23,456 or ₹99.50
export function formatPrice(amount: number) {
  return (Number.isInteger(amount) ? wholeRupees : rupeesAndPaise).format(amount);
}

/** A one-line summary of a product's return rules, e.g. "Returnable within 7 days of delivery". */
export function returnSummary(product: Pick<Product, "return_eligibility" | "return_window_days">) {
  const days = `${product.return_window_days} ${product.return_window_days === 1 ? "day" : "days"}`;
  switch (product.return_eligibility) {
    case "returnable":
      return `Returnable within ${days} of delivery`;
    case "defects_only":
      return `Returns only for damaged, defective or wrong items, within ${days} of delivery`;
    case "non_returnable":
      return "Not returnable";
  }
}
