"use client";

import { useCallback, useEffect, useState } from "react";

import { api } from "@/lib/api";

/** Small read hook: path null means "nothing to load yet". */
export function useApi<T>(path: string | null, token?: string) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    if (!path) return;
    let cancelled = false;
    api<T>(path, { token })
      .then((result) => {
        if (cancelled) return;
        setData(result);
        setError(null);
      })
      .catch((cause: unknown) => {
        if (cancelled) return;
        setError(cause instanceof Error ? cause.message : String(cause));
      });
    return () => {
      cancelled = true;
    };
  }, [path, token, nonce]);

  const reload = useCallback(() => setNonce((n) => n + 1), []);

  return { data, error, reload, setData };
}
