import Form from "next/form";

type Props = { search: string; category: string };

// Submitting puts the search in the URL (/?search=wok), so results can be
// bookmarked and the browser's back button works.
export default function SearchBar({ search, category }: Props) {
  return (
    <Form action="/" role="search" className="flex max-w-xl gap-2">
      {category && <input type="hidden" name="category" value={category} />}
      <input
        // A new key resets the text when the search in the URL changes.
        key={search}
        type="search"
        name="search"
        defaultValue={search}
        maxLength={200}
        placeholder="Search products"
        aria-label="Search products"
        className="min-w-0 flex-1 rounded-lg border border-slate-300 bg-white px-4 py-2.5"
      />
      <button
        type="submit"
        className="rounded-lg bg-slate-900 px-5 py-2.5 text-sm font-medium text-white hover:bg-slate-700"
      >
        Search
      </button>
    </Form>
  );
}
