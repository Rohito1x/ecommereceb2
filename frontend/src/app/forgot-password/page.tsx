"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { Button, ErrorNote, Field, Input, Note } from "@/components/ui";
import { api } from "@/lib/api";
import { normalizePhone } from "@/lib/phone";

export default function ForgotPasswordPage() {
  const router = useRouter();
  const [step, setStep] = useState<1 | 2 | 3>(1);
  const [phone, setPhone] = useState("");
  const [code, setCode] = useState("");
  const [token, setToken] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function sendOtp(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api("/auth/password/forgot", {
        method: "POST",
        body: { phone: normalizePhone(phone) },
      });
      setStep(2);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function verifyCode(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const res = await api<{ otp_verification_token: string }>("/auth/otp/verify-token", {
        method: "POST",
        body: { phone: normalizePhone(phone), code, purpose: "password_reset" },
      });
      setToken(res.otp_verification_token);
      setStep(3);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function submitReset(e: React.FormEvent) {
    e.preventDefault();
    if (newPassword.length < 8) {
      setError("New password must be at least 8 characters.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await api("/auth/password/reset", {
        method: "POST",
        body: {
          phone: normalizePhone(phone),
          otp_verification_token: token,
          new_password: newPassword,
        },
      });
      router.push("/login");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-md space-y-5">
      <div className="space-y-1">
        <p className="kicker">Account Recovery</p>
        <h1>Reset Password</h1>
        <p className="text-sm text-ink/65">
          Verify your registered phone via OTP. All prior active sessions are signed out automatically.
        </p>
      </div>

      <div className="flex items-center gap-2 text-xs">
        <span className={`badge ${step === 1 ? "border-sindoor bg-sindoor/10 text-sindoor" : "border-ledger/40 text-ledger"}`}>
          1. Phone
        </span>
        <span className="text-ink/30">→</span>
        <span className={`badge ${step === 2 ? "border-sindoor bg-sindoor/10 text-sindoor" : step > 2 ? "border-ledger/40 text-ledger" : "border-rule text-ink/50"}`}>
          2. OTP
        </span>
        <span className="text-ink/30">→</span>
        <span className={`badge ${step === 3 ? "border-sindoor bg-sindoor/10 text-sindoor" : "border-rule text-ink/50"}`}>
          3. New Password
        </span>
      </div>

      <ErrorNote error={error} />

      {step === 1 ? (
        <form onSubmit={sendOtp} className="card card-body space-y-4">
          <Field label="Registered phone">
            <Input
              inputMode="tel"
              value={phone}
              onChange={(e) => setPhone(e.target.value)}
              placeholder="9802000099"
              required
            />
          </Field>
          <Button type="submit" variant="primary" className="w-full" disabled={busy}>
            {busy ? "Sending..." : "Send Reset OTP"}
          </Button>
        </form>
      ) : step === 2 ? (
        <form onSubmit={verifyCode} className="card card-body space-y-4">
          <Note>Enter the 6-digit OTP issued for {phone}.</Note>
          <Field label="6-digit OTP">
            <Input
              inputMode="numeric"
              maxLength={6}
              value={code}
              onChange={(e) => setCode(e.target.value)}
              placeholder="123456"
              required
            />
          </Field>
          <Button type="submit" variant="primary" className="w-full" disabled={busy}>
            {busy ? "Verifying..." : "Verify Code →"}
          </Button>
        </form>
      ) : (
        <form onSubmit={submitReset} className="card card-body space-y-4">
          <Field label="New Password" hint="Minimum 8 characters">
            <Input
              type="password"
              minLength={8}
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              placeholder="Choose a strong password"
              required
            />
          </Field>
          <Button type="submit" variant="primary" className="w-full" disabled={busy}>
            {busy ? "Updating..." : "Save Password & Sign In"}
          </Button>
        </form>
      )}

      <p className="text-center text-xs">
        <Link href="/login" className="link">
          ← Back to sign in
        </Link>
      </p>
    </div>
  );
}
