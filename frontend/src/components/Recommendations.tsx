import { getRecommendations } from "@/lib/api";
import ProductCard from "./ProductCard";
import { gridStyle } from "./ProductGrid";

export default async function Recommendations({ productId }: { productId: string }) {
  // These are optional extras, so if loading fails the page simply leaves them out.
  const products = await getRecommendations(productId).catch(() => []);
  if (products.length === 0) return null;

  return (
    <section aria-labelledby="recommendations" className="space-y-4 pt-4">
      <h2 id="recommendations" className="text-xl font-semibold">
        You may also like
      </h2>
      <ul className={gridStyle}>
        {products.map((product) => (
          <ProductCard key={product.id} product={product} />
        ))}
      </ul>
    </section>
  );
}
