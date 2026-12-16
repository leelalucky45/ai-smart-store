import { Suspense } from "react";
import CategoryFilters from "@/components/CategoryFilters";
import ProductGrid, { ProductGridSkeleton } from "@/components/ProductGrid";
import SearchBar from "@/components/SearchBar";

type SearchParams = Promise<{ [key: string]: string | string[] | undefined }>;

export default function Home({ searchParams }: { searchParams: SearchParams }) {
  return (
    <div className="space-y-6">
      <h1 className="text-3xl font-semibold tracking-tight sm:text-4xl">
        Find the right product, faster
      </h1>
      <Suspense fallback={<ProductGridSkeleton />}>
        <Catalogue searchParams={searchParams} />
      </Suspense>
    </div>
  );
}

async function Catalogue({ searchParams }: { searchParams: SearchParams }) {
  const params = await searchParams;
  // A repeated parameter (?search=a&search=b) arrives as a list; use the first.
  const search = [params.search].flat()[0]?.trim() ?? "";
  const category = [params.category].flat()[0] ?? "";

  return (
    <>
      <SearchBar search={search} category={category} />
      <Suspense fallback={<div className="h-9" />}>
        <CategoryFilters search={search} category={category} />
      </Suspense>
      {/* A new key shows the loading skeleton again for each new search. */}
      <Suspense key={`${category}:${search}`} fallback={<ProductGridSkeleton />}>
        <ProductGrid search={search} category={category} />
      </Suspense>
    </>
  );
}
