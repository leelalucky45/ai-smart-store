export default function StockLabel({ stock }: { stock: number }) {
  if (stock === 0) return <span className="text-sm text-red-700">Sold out</span>;
  if (stock <= 5) {
    return <span className="text-sm text-amber-700">Only {stock} left</span>;
  }
  return <span className="text-sm text-slate-600">In stock</span>;
}
