import { getProducts } from "@/lib/api";
import ErrorMessage from "./ErrorMessage";
import ProductCard from "./ProductCard";

export const gridStyle = "grid grid-cols-2 gap-3 sm:gap-5 md:grid-cols-3 lg:grid-cols-4";

type Props = { search: string; category: string };

export default async function ProductGrid({ search, category }: Props) {
  let products;
  try {
    products = await getProducts({ search, category });
  } catch {
    return <ErrorMessage>We couldn&apos;t load the products.</ErrorMessage>;
  }

  if (products.length === 0) {
    return (
      <p className="rounded-xl border border-slate-200 bg-white p-8 text-center text-slate-600">
        {search ? `No products match “${search}”.` : "No products here yet."} Try a
        different search or category.
      </p>
    );
  }

  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-600">
        {products.length} {products.length === 1 ? "product" : "products"}
      </p>
      <ul className={gridStyle}>
        {products.map((product) => (
          <ProductCard key={product.id} product={product} />
        ))}
      </ul>
    </div>
  );
}

export function ProductGridSkeleton() {
  return (
    <div role="status" className="space-y-4">
      <p className="text-sm text-slate-600">Loading products…</p>
      <div className={gridStyle}>
        {Array.from({ length: 8 }, (_, index) => (
          <div
            key={index}
            className="h-80 animate-pulse rounded-xl border border-slate-200 bg-slate-100"
          />
        ))}
      </div>
    </div>
  );
}
