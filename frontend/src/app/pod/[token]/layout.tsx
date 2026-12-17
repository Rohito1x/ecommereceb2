import { Suspense } from "react";

/** Dynamic params are runtime-only: the client page suspends reading them. */
export default function PodTokenLayout({ children }: { children: React.ReactNode }) {
  return <Suspense fallback={<p className="text-sm text-ink/50">Loading load…</p>}>{children}</Suspense>;
}
