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
