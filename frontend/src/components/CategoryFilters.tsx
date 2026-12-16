import Link from "next/link";
import { getCategories } from "@/lib/api";

type Props = { search: string; category: string };

export default async function CategoryFilters({ search, category }: Props) {
  // If this fails, the product list below shows the error message.
  const categories = await getCategories().catch(() => []);
  if (categories.length === 0) return null;

  return (
    <nav aria-label="Categories" className="flex flex-wrap gap-2">
      {[{ id: "", name: "All" }, ...categories].map(({ id, name }) => {
        const query: Record<string, string> = {};
        if (search) query.search = search;
        if (id) query.category = id;
        const isActive = id === category;

        return (
          <Link
            key={id}
            href={{ pathname: "/", query }}
            scroll={false}
            aria-current={isActive ? "true" : undefined}
            className={`rounded-full border px-4 py-1.5 text-sm ${
              isActive
                ? "border-accent bg-accent text-white"
                : "border-slate-300 bg-white hover:border-slate-500"
            }`}
          >
            {name}
          </Link>
        );
      })}
    </nav>
  );
}
