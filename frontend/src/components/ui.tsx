import type {
  ButtonHTMLAttributes,
  InputHTMLAttributes,
  ReactNode,
  SelectHTMLAttributes,
  TextareaHTMLAttributes,
} from "react";
import Link from "next/link";

export function Button({
  variant = "ghost",
  className = "",
  ...props
}: ButtonHTMLAttributes<HTMLButtonElement> & {
  variant?: "primary" | "ledger" | "ghost" | "danger";
}) {
  const tone =
    variant === "primary"
      ? "btn-primary"
      : variant === "ledger"
        ? "btn-ledger"
        : variant === "danger"
          ? "btn-danger"
          : "";
  return <button className={`btn ${tone} ${className}`} {...props} />;
}

export function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: ReactNode;
}) {
  return (
    <label className="field">
      <span className="field-label">{label}</span>
      {children}
      {hint ? <span className="field-hint">{hint}</span> : null}
    </label>
  );
}

export function Input({ className = "", ...props }: InputHTMLAttributes<HTMLInputElement>) {
  return <input className={`input ${className}`} {...props} />;
}

export function Select({ className = "", ...props }: SelectHTMLAttributes<HTMLSelectElement>) {
  return <select className={`input ${className}`} {...props} />;
}

export function Textarea({
  className = "",
  ...props
}: TextareaHTMLAttributes<HTMLTextAreaElement>) {
  return <textarea className={`input font-mono text-xs ${className}`} {...props} />;
}

export function Section({
  title,
  action,
  children,
}: {
  title: string;
  action?: ReactNode;
  children: ReactNode;
}) {
  return (
    <section className="card">
      <header className="card-head">
        <h2 className="card-title">{title}</h2>
        {action}
      </header>
      <div className="card-body">{children}</div>
    </section>
  );
}

export function Note({
  tone = "info",
  children,
}: {
  tone?: "info" | "error" | "ok";
  children: ReactNode;
}) {
  return <p className={`note note-${tone}`}>{children}</p>;
}

export function ErrorNote({ error }: { error: string | null }) {
  if (!error) return null;
  return (
    <p className="note note-error" role="alert">
      {error}
    </p>
  );
}

export function Empty({ children }: { children: ReactNode }) {
  return <p className="py-3 text-sm text-ink/50">{children}</p>;
}

export function Stamp({ ok, label }: { ok: boolean; label: string }) {
  return (
    <span className={`stamp ${ok ? "stamp-ok" : "stamp-missing"}`}>
      {ok ? "✓" : "✗"} {label}
    </span>
  );
}

export function StateBadge({ state }: { state: string }) {
  const tone =
    state === "confirmed" ||
    state === "delivered" ||
    state === "settled" ||
    state === "funds_cleared"
      ? "badge-confirmed"
      : state === "cancelled"
        ? "badge-cancelled"
        : "badge-draft";
  return <span className={`badge ${tone}`}>{state.replace(/_/g, " ")}</span>;
}

export function KpiTile({
  label,
  value,
  hint,
  tone = "default",
}: {
  label: string;
  value: ReactNode;
  hint?: string;
  tone?: "default" | "sindoor" | "ledger";
}) {
  const accent =
    tone === "sindoor"
      ? "border-l-4 border-l-sindoor"
      : tone === "ledger"
        ? "border-l-4 border-l-ledger"
        : "";
  return (
    <div className={`card px-4 py-3 ${accent}`}>
      <p className="kicker">{label}</p>
      <div className="mt-1 text-xl font-semibold tabular-nums text-ink">{value}</div>
      {hint ? <p className="mt-0.5 text-xs text-ink/55">{hint}</p> : null}
    </div>
  );
}

export function SignInPrompt() {
  return (
    <div className="card card-body space-y-2">
      <p className="text-sm text-ink/70">
        Sign in with your registered phone number to continue.
      </p>
      <Link href="/login" className="link">
        Go to sign in →
      </Link>
    </div>
  );
}
