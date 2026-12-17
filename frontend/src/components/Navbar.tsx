import Link from "next/link";
import AccountLink from "./AccountLink";
import CartLink from "./CartLink";

export default function Navbar() {
  return (
    <header className="sticky top-0 z-20 border-b border-slate-200 bg-white">
      <nav className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4">
        <Link href="/" className="text-lg font-semibold">
          AI Smart Store
        </Link>
        <div className="flex items-center gap-1">
          <AccountLink />
          <CartLink />
        </div>
      </nav>
    </header>
  );
}
