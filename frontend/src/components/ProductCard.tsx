import Link from "next/link";
import { formatPrice } from "@/lib/format";
import type { Product } from "@/lib/types";
import AddToCartButton from "./AddToCartButton";
import ProductImage from "./ProductImage";
import StockLabel from "./StockLabel";

export default function ProductCard({ product }: { product: Product }) {
  return (
    <li className="relative flex flex-col rounded-xl border border-slate-200 bg-white p-3 transition-shadow hover:shadow-md sm:p-4">
      <ProductImage
        src={product.image_url}
        alt=""
        className="aspect-square w-full rounded-lg"
      />
      <p className="mt-3 text-xs text-slate-600">{product.category_name}</p>
      <h2 className="font-medium leading-snug">
        {/* after:inset-0 stretches the link so the whole card is clickable. */}
        <Link href={`/products/${product.id}`} className="after:absolute after:inset-0">
          {product.name}
        </Link>
      </h2>
      <div className="mt-auto flex flex-wrap items-baseline justify-between gap-x-2 pt-2 pb-3">
        <span className="text-lg font-semibold">{formatPrice(product.price)}</span>
        <StockLabel stock={product.stock} />
      </div>
      {/* relative keeps the button above the stretched link. */}
      <div className="relative">
        <AddToCartButton
          productId={product.id}
          productName={product.name}
          stock={product.stock}
        />
      </div>
    </li>
  );
}
