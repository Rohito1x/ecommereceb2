"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import { Button, ErrorNote, Field, Input, Note, Select } from "@/components/ui";
import { api } from "@/lib/api";
import type { TradeHub } from "@/lib/marketplace";
import { normalizePhone } from "@/lib/phone";
import { saveSession, type Session } from "@/lib/session";

export default function SignupPage() {
  const router = useRouter();
  const [step, setStep] = useState<1 | 2>(1);
  const [hubs, setHubs] = useState<TradeHub[]>([]);

  const [phone, setPhone] = useState("");
  const [otpSent, setOtpSent] = useState(false);
  const [code, setCode] = useState("");
  const [otpToken, setOtpToken] = useState("");
  const [password, setPassword] = useState("");

  const [role, setRole] = useState<"buyer" | "seller" | "both">("buyer");
  const [businessName, setBusinessName] = useState("");
  const [fullName, setFullName] = useState("");
  const [hubSlug, setHubSlug] = useState("kathmandu");
  const [pan, setPan] = useState("");
  const [vatRegistered, setVatRegistered] = useState(false);

  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<TradeHub[]>("/market/hubs")
      .then((list) => {
        setHubs(list);
        if (list.length > 0) setHubSlug(list[0].slug);
      })
      .catch(() => {});
  }, []);

  async function sendOtp(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api("/auth/otp/request", {
        method: "POST",
        body: { phone: normalizePhone(phone), purpose: "signup" },
      });
      setOtpSent(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function verifyStepOne(e: React.FormEvent) {
    e.preventDefault();
    if (password.length < 8) {
      setError("Password must be at least 8 characters.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      const res = await api<{ otp_verification_token: string }>("/auth/otp/verify-token", {
        method: "POST",
        body: { phone: normalizePhone(phone), code, purpose: "signup" },
      });
      setOtpToken(res.otp_verification_token);
      setStep(2);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function completeSignup(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const out = await api<Session>("/auth/signup", {
        method: "POST",
        body: {
          phone: normalizePhone(phone),
          otp_verification_token: otpToken,
          password,
          business_name: businessName,
          full_name: fullName,
          role,
          trade_hub_slug: hubSlug,
          pan: pan.trim() || null,
          vat_registered: vatRegistered,
        },
      });
      saveSession(out);
      router.push(role === "seller" ? "/seller/listings" : "/dashboard");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="mx-auto max-w-md space-y-5">
      <div className="space-y-1">
        <p className="kicker">B2B Registration</p>
        <h1>Create Business Account</h1>
        <p className="text-sm text-ink/65">
          Join Himagiri as a wholesale buyer, verified supplier, or both.
        </p>
      </div>

      <div className="flex items-center gap-2 text-xs">
        <span className={`badge ${step === 1 ? "border-sindoor bg-sindoor/10 text-sindoor" : "border-ledger/40 text-ledger"}`}>
          1. Account &amp; OTP
        </span>
        <span className="text-ink/30">→</span>
        <span className={`badge ${step === 2 ? "border-sindoor bg-sindoor/10 text-sindoor" : "border-rule text-ink/50"}`}>
          2. Business Profile
        </span>
      </div>

      <ErrorNote error={error} />

      {step === 1 ? (
        <div className="card card-body space-y-4">
          <form onSubmit={sendOtp} className="space-y-3">
            <Field label="Business Phone" hint="9–10 digits; Devanagari digits accepted.">
              <div className="flex gap-2">
                <Input
                  inputMode="tel"
                  value={phone}
                  onChange={(e) => setPhone(e.target.value)}
                  placeholder="9841000099"
                  required
                />
                <Button type="submit" disabled={busy} className="shrink-0 whitespace-nowrap">
                  {otpSent ? "Resend" : "Send OTP"}
                </Button>
              </div>
            </Field>
          </form>

          {otpSent ? (
            <form onSubmit={verifyStepOne} className="space-y-4 border-t border-rule pt-4">
              <Note>Enter the 6-digit OTP issued for {phone} and choose a password (min 8 chars).</Note>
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
              <Field label="Password">
                <Input
                  type="password"
                  minLength={8}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Minimum 8 characters"
                  required
                />
              </Field>
              <Button type="submit" variant="primary" className="w-full" disabled={busy}>
                {busy ? "Verifying..." : "Verify & Continue →"}
              </Button>
            </form>
          ) : null}
        </div>
      ) : (
        <form onSubmit={completeSignup} className="card card-body space-y-4">
          <Field label="Account Role">
            <Select value={role} onChange={(e) => setRole(e.target.value as "buyer" | "seller" | "both")}>
              <option value="buyer">Buyer (Wholesale Dealer / Contractor)</option>
              <option value="seller">Seller (Factory / Distributor / Wholesaler)</option>
              <option value="both">Both (Buy Wholesale &amp; Sell Catalog)</option>
            </Select>
          </Field>
          <Field label="Business / Shop Name">
            <Input
              value={businessName}
              onChange={(e) => setBusinessName(e.target.value)}
              placeholder="e.g. Kalanki Hardware & Builders"
              required
            />
          </Field>
          <Field label="Owner / Contact Name">
            <Input
              value={fullName}
              onChange={(e) => setFullName(e.target.value)}
              placeholder="Full name"
            />
          </Field>
          <Field label="Primary Trade Hub">
            <Select value={hubSlug} onChange={(e) => setHubSlug(e.target.value)}>
              {hubs.map((h) => (
                <option key={h.slug} value={h.slug}>
                  {h.name} ({h.district})
                </option>
              ))}
            </Select>
          </Field>
          <Field label="9-digit IRD PAN (optional)" hint="Required before placing wholesale orders or selling live.">
            <Input
              inputMode="numeric"
              maxLength={9}
              value={pan}
              onChange={(e) => setPan(e.target.value)}
              placeholder="601234567"
            />
          </Field>
          <label className="flex items-center gap-2 text-xs text-ink/80">
            <input
              type="checkbox"
              checked={vatRegistered}
              onChange={(e) => setVatRegistered(e.target.checked)}
            />
            <span>VAT registered business</span>
          </label>
          <Button type="submit" variant="primary" className="w-full" disabled={busy}>
            {busy ? "Creating Account..." : "Complete Registration"}
          </Button>
        </form>
      )}

      <p className="text-center text-xs text-ink/65">
        Already have an account?{" "}
        <Link href="/login" className="link font-medium">
          Sign in →
        </Link>
      </p>
    </div>
  );
}
