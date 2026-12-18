"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useSyncExternalStore, useState } from "react";

import { IconShield } from "@/components/Icons";
import { Button, ErrorNote, Field, Input, Note } from "@/components/ui";
import { api } from "@/lib/api";
import { normalizePhone } from "@/lib/phone";
import { saveSession, useSession, type Session } from "@/lib/session";

const DEMO_ACCOUNTS = [
  { label: "Seller (Supplier)", phone: "9801000001", hint: "Himalayan Hardware" },
  { label: "Buyer (Gold Tier)", phone: "9802000001", hint: "Teku Wholesaler" },
  { label: "Buyer (Std Tier)", phone: "9802000002", hint: "Kalanki Wholesaler" },
  { label: "Platform Admin", phone: "9800000001", hint: "KYC & Plans" },
] as const;

const emptySubscribe = () => () => {};

export default function LoginPage() {
  const session = useSession();
  const router = useRouter();
  const [mode, setMode] = useState<"otp" | "password">("otp");
  const [phone, setPhone] = useState("");
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [step, setStep] = useState<"phone" | "code">("phone");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const isLocal = useSyncExternalStore(
    emptySubscribe,
    () => window.location.hostname === "localhost" || window.location.hostname === "127.0.0.1",
    () => false,
  );
  const hydrated = useSyncExternalStore(
    emptySubscribe,
    () => true,
    () => false,
  );

  async function requestOtp(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const raw = phone.trim();
      if (raw.includes("@")) {
        await api("/auth/email/request", {
          method: "POST",
          body: { email: raw.toLowerCase(), purpose: "login" },
        });
      } else {
        await api("/auth/otp/request", {
          method: "POST",
          body: { phone: normalizePhone(raw) },
        });
      }
      setStep("code");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  }

  async function verify(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const raw = phone.trim();
      const out = raw.includes("@")
        ? await api<Session>("/auth/email/login", {
            method: "POST",
            body: { email: raw.toLowerCase(), code },
          })
        : await api<Session>("/auth/otp/verify", {
            method: "POST",
            body: { phone: normalizePhone(raw), code },
          });
      saveSession(out);
      setCode("");
      setStep("phone");
      router.push(out.user.role === "platform_admin" ? "/admin" : "/");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  }

  async function signInPassword(event: React.FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const raw = phone.trim();
      const body = raw.includes("@")
        ? { email: raw.toLowerCase(), password }
        : { phone: normalizePhone(raw), password };
      const out = await api<Session>("/auth/login/password", {
        method: "POST",
        body,
      });
      saveSession(out);
      setPassword("");
      router.push(out.user.role === "platform_admin" ? "/admin" : "/dashboard");
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  }

  if (session) {
    return (
      <div className="mx-auto max-w-md space-y-4">
        <div className="card card-body space-y-3">
          <h1>Already signed in</h1>
          <Note tone="ok">
            Signed in as <strong>{session.user.full_name || session.user.phone}</strong>
            {session.tenant ? ` (${session.tenant.name})` : ""}.
          </Note>
          <div className="row">
            <Link href="/" className="btn btn-primary no-underline">
              Continue to trade desk →
            </Link>
            <Link href="/catalogue" className="btn no-underline">
              {session.tenant?.kind === "wholesaler" ? "Buy stock" : "Catalogue"}
            </Link>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="mx-auto max-w-md space-y-5">
      <div className="space-y-1">
        <p className="kicker">Himagiri Trade Desk</p>
        <h1>Sign in to buy or sell</h1>
        <p className="text-sm text-ink/65">
          Sign in with verified Email or Phone (OTP or Password) for buyers, sellers, and platform ops.
        </p>
      </div>

      <div className="flex items-center gap-2 border-b border-rule pb-2">
        <button
          type="button"
          onClick={() => {
            setMode("otp");
            setError(null);
          }}
          className={`rounded-lg px-4 py-2 text-xs font-bold transition-colors cursor-pointer ${
            mode === "otp"
              ? "bg-sindoor text-white shadow-xs"
              : "border border-rule bg-white text-ink hover:bg-paper"
          }`}
        >
          Email / Phone OTP
        </button>
        <button
          type="button"
          onClick={() => {
            setMode("password");
            setError(null);
          }}
          className={`rounded-lg px-4 py-2 text-xs font-bold transition-colors cursor-pointer ${
            mode === "password"
              ? "bg-sindoor text-white shadow-xs"
              : "border border-rule bg-white text-ink hover:bg-paper"
          }`}
        >
          Email / Phone + Password
        </button>
      </div>

      <ErrorNote error={error} />

      {mode === "password" ? (
        <form onSubmit={signInPassword} className="card card-body space-y-4">
          <Field label="Email or Phone number">
            <Input
              inputMode="email"
              autoComplete="username"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              readOnly={!hydrated}
              placeholder="Email or Phone (e.g. 9802000099)"
              required
            />
          </Field>
          <Field label="Password">
            <Input
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Enter password"
              required
            />
          </Field>
          <Button type="submit" variant="primary" className="w-full" disabled={busy || !hydrated}>
            {busy ? "Signing in…" : "Sign in with password"}
          </Button>
          <div className="flex items-center justify-between text-xs pt-1">
            <Link href="/forgot-password" className="link">
              Forgot Password?
            </Link>
            <Link href="/signup" className="link font-medium">
              Create Business Account →
            </Link>
          </div>
        </form>
      ) : step === "phone" ? (
        <form onSubmit={requestOtp} className="card card-body space-y-4">
          <Field
            label="Email or Phone number"
            hint="Enter verified Mail ID or 9–10 digit phone (Devanagari digits ०–९ accepted)."
          >
            <Input
              inputMode="email"
              autoComplete="username"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              readOnly={!hydrated}
              placeholder="Email or Phone (e.g. 9800000002)"
              required
            />
          </Field>
          <Button type="submit" variant="primary" className="w-full" disabled={busy || !hydrated}>
            {busy ? "Sending…" : "Send OTP"}
          </Button>
          <div className="flex items-center justify-between text-xs pt-1">
            <Link href="/forgot-password" className="link">
              Forgot Password?
            </Link>
            <Link href="/signup" className="link font-medium">
              Create Business Account →
            </Link>
          </div>
        </form>
      ) : (
        <form onSubmit={verify} className="card card-body space-y-4">
          <Note>
            OTP issued for <strong>{phone}</strong> (if registered). Valid for 5 minutes.
          </Note>
          <Field label="6-digit code">
            <Input
              inputMode="numeric"
              autoComplete="one-time-code"
              value={code}
              onChange={(e) => setCode(e.target.value)}
              maxLength={6}
              placeholder="123456"
              required
            />
          </Field>
          <div className="row">
            <Button type="submit" variant="primary" className="flex-1" disabled={busy || !hydrated}>
              {busy ? "Verifying…" : "Verify & sign in"}
            </Button>
            <Button
              type="button"
              onClick={() => {
                setStep("phone");
                setCode("");
                setError(null);
              }}
            >
              Change email / phone
            </Button>
          </div>
        </form>
      )}

      {isLocal ? (
        <div className="card card-body space-y-3 bg-paper/70">
          <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-ink/60">
            <IconShield className="h-4 w-4 text-sindoor" />
            <span>Local Demo Quick-Fill</span>
          </div>
          <div className="grid grid-cols-2 gap-2">
            {DEMO_ACCOUNTS.map((acc) => (
              <button
                key={acc.phone}
                type="button"
                className="rounded-md border border-rule bg-white px-2.5 py-2 text-left text-xs transition-colors hover:border-ink/40"
                onClick={() => {
                  setPhone(acc.phone);
                  setStep("phone");
                  setError(null);
                }}
              >
                <div className="font-semibold text-ink">{acc.label}</div>
                <div className="font-mono text-[11px] text-sindoor">{acc.phone}</div>
                <div className="text-[11px] text-ink/50">{acc.hint}</div>
              </button>
            ))}
          </div>
          <p className="text-[11px] text-ink/60">
            After clicking <strong>Send OTP</strong>, read the 6-digit dev code from backend logs:{" "}
            <code className="rounded bg-white px-1 py-0.5 border border-rule">
              docker logs himagiri-backend-1 --tail 20
            </code>
          </p>
        </div>
      ) : (
        <p className="text-xs text-ink/50">
          Accounts are onboarded by the platform admin per Nepal ECA 2081 KYC guidelines.
        </p>
      )}
    </div>
  );
}
