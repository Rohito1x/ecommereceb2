import { Suspense } from "react";

/** Dynamic params are runtime-only: the client page suspends reading them. */
export default function OrderTokenLayout({ children }: { children: React.ReactNode }) {
  return <Suspense fallback={<p className="text-sm text-ink/50">Loading order…</p>}>{children}</Suspense>;
}
