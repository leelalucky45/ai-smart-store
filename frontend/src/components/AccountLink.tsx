"use client";

import Link from "next/link";
import { useUser } from "@/lib/session";

const linkStyle = "rounded-lg px-3 py-2 font-medium hover:bg-slate-100";

export default function AccountLink() {
  const user = useUser();

  // Keep the space while checking, so the navbar doesn't jump.
  if (user === undefined) return <span className="w-20" aria-hidden="true" />;
  if (!user) {
    return (
      <Link href="/login" className={linkStyle}>
        Sign in
      </Link>
    );
  }
  const firstName = user.full_name.split(" ")[0] || "Account";
  return (
    <>
      <Link href="/orders" className={`${linkStyle} hidden sm:inline-block`}>
        Orders
      </Link>
      <Link href="/account" className={`${linkStyle} max-w-40 truncate`} aria-label="Your account">
        {firstName}
      </Link>
    </>
  );
}
