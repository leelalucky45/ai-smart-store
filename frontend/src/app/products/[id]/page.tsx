import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { Suspense } from "react";
import AddToCartButton from "@/components/AddToCartButton";
import ErrorMessage from "@/components/ErrorMessage";
import ProductImage from "@/components/ProductImage";
import Recommendations from "@/components/Recommendations";
import StockLabel from "@/components/StockLabel";
import { getProduct } from "@/lib/api";
import { formatPrice, returnSummary } from "@/lib/format";

type Props = { params: Promise<{ id: string }> };

export async function generateMetadata({ params }: Props): Promise<Metadata> {
  const { id } = await params;
  const product = await getProduct(id).catch(() => null);
  return { title: `${product?.name ?? "Product"} | AI Smart Store` };
}

export default async function ProductPage({ params }: Props) {
  const { id } = await params;
  let product;
  try {
    product = await getProduct(id);
  } catch {
    return <ErrorMessage>We couldn&apos;t load this product.</ErrorMessage>;
  }
  if (!product) notFound();

  return (
    <div className="space-y-6">
      <Link href="/" className="inline-block text-sm text-accent hover:underline">
        ← All products
      </Link>
      <article className="grid gap-8 rounded-xl border border-slate-200 bg-white p-6 md:grid-cols-2 md:p-10">
        <ProductImage
          src={product.image_url}
          alt={product.name}
          className="mx-auto aspect-square w-full max-w-sm rounded-lg"
        />
        <div className="flex flex-col gap-4">
          <div>
            <Link
              href={{ pathname: "/", query: { category: product.category_id } }}
              className="text-sm text-slate-600 hover:underline"
            >
              {product.category_name}
            </Link>
            <h1 className="text-3xl font-semibold tracking-tight">{product.name}</h1>
          </div>
          <p className="text-2xl font-semibold">{formatPrice(product.price)}</p>
          <p className="max-w-prose leading-relaxed text-slate-700">
            {product.description}
          </p>
          <StockLabel stock={product.stock} />
          <div className="max-w-xs">
            <AddToCartButton
              productId={product.id}
              productName={product.name}
              stock={product.stock}
            />
          </div>
          <section
            aria-labelledby="return-policy-heading"
            className="max-w-prose rounded-lg bg-slate-50 p-4 text-sm"
          >
            <h2 id="return-policy-heading" className="font-medium">
              Return policy
            </h2>
            <p className="mt-1 text-slate-700">{returnSummary(product)}</p>
            {product.return_policy && (
              <p className="mt-1 text-slate-600">{product.return_policy}</p>
            )}
            <Link href="/returns-policy" className="mt-2 inline-block text-accent hover:underline">
              How returns work
            </Link>
          </section>
        </div>
      </article>
      <Suspense>
        <Recommendations productId={product.id} />
      </Suspense>
    </div>
  );
}
