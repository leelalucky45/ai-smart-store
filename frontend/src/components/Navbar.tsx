import Link from "next/link";
import CartLink from "./CartLink";

export default function Navbar() {
  return (
    <header className="sticky top-0 z-20 border-b border-slate-200 bg-white">
      <nav className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4">
        <Link href="/" className="text-lg font-semibold">
          AI Smart Store
        </Link>
        <CartLink />
      </nav>
    </header>
  );
}
