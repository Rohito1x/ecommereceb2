"use client";

export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export class ApiError extends Error {
  status: number;

  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
  }
}

/** Fresh Idempotency-Key per mutation (tenant-scoped server-side). */
export function idem(): string {
  return typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random()}`;
}

function errorDetail(parsed: unknown, status: number): string {
  const detail =
    parsed && typeof parsed === "object" && "detail" in parsed
      ? (parsed as { detail: unknown }).detail
      : parsed;
  if (typeof detail === "string") return detail;
  if (detail == null) return `HTTP ${status}`;
  return JSON.stringify(detail);
}

export async function api<T = unknown>(
  path: string,
  opts: {
    method?: string;
    body?: unknown;
    raw?: ArrayBuffer | string;
    formData?: FormData;
    contentType?: string;
    token?: string;
    extraHeaders?: Record<string, string>;
  } = {},
): Promise<T> {
  const headers: Record<string, string> = {};
  const method = opts.method ?? "GET";
  if (opts.token) headers.Authorization = `Bearer ${opts.token}`;
  if (opts.formData !== undefined) {
    // Let fetch attach multipart/form-data boundary automatically
  } else if (opts.raw !== undefined) {
    headers["Content-Type"] = opts.contentType ?? "application/octet-stream";
  } else if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
  }
  if (method !== "GET") headers["Idempotency-Key"] = idem();
  Object.assign(headers, opts.extraHeaders ?? {});

  const res = await fetch(`${API_BASE}${path}`, {
    method,
    headers,
    body:
      opts.formData !== undefined
        ? opts.formData
        : opts.raw !== undefined
          ? opts.raw
          : opts.body !== undefined
            ? JSON.stringify(opts.body)
            : undefined,
  });
  const text = await res.text();
  let parsed: unknown = null;
  try {
    parsed = text ? JSON.parse(text) : null;
  } catch {
    parsed = text;
  }
  if (!res.ok) throw new ApiError(res.status, errorDetail(parsed, res.status));
  return parsed as T;
}

/** One-click CSV/PDF download that keeps the bearer token out of the URL. */
export async function download(
  path: string,
  token: string,
  fallbackName: string,
): Promise<void> {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { Authorization: `Bearer ${token}` },
  });
  if (!res.ok) {
    let parsed: unknown = null;
    try {
      parsed = JSON.parse(await res.text());
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, errorDetail(parsed, res.status));
  }
  const disposition = res.headers.get("content-disposition") ?? "";
  const name = /filename="?([^";]+)"?/.exec(disposition)?.[1] ?? fallbackName;
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}
