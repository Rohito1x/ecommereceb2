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

  const [email, setEmail] = useState("");
  const [emailOtpSent, setEmailOtpSent] = useState(false);
  const [emailCode, setEmailCode] = useState("");
  const [emailToken, setEmailToken] = useState("");

  const [password, setPassword] = useState("");

  const [role, setRole] = useState<"buyer" | "seller" | "both">("buyer");
  const [businessName, setBusinessName] = useState("");
  const [fullName, setFullName] = useState("");
  const [hubSlug, setHubSlug] = useState("kathmandu");
  const [pan, setPan] = useState("");
  const [vatRegistered, setVatRegistered] = useState(false);

  const [busy, setBusy] = useState<string | null>(null);
  const [infoMsg, setInfoMsg] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<TradeHub[]>("/market/hubs")
      .then((list) => {
        setHubs(list);
        if (list.length > 0) setHubSlug(list[0].slug);
      })
      .catch(() => {});
  }, []);

  async function sendPhoneOtp(e: React.FormEvent) {
    e.preventDefault();
    setBusy("phone-otp");
    setError(null);
    setInfoMsg(null);
    try {
      await api("/auth/otp/request", {
        method: "POST",
        body: { phone: normalizePhone(phone), purpose: "signup" },
      });
      setOtpToken("");
      setOtpSent(true);
      setInfoMsg(`Phone OTP sent for ${normalizePhone(phone)}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  }

  async function sendEmailOtp(e: React.FormEvent) {
    e.preventDefault();
    const normEmail = email.trim().toLowerCase();
    if (!normEmail || !normEmail.includes("@")) {
      setError("Enter a valid business email address.");
      return;
    }
    setBusy("email-otp");
    setError(null);
    setInfoMsg(null);
    try {
      await api("/auth/email/request", {
        method: "POST",
        body: { email: normEmail, purpose: "signup" },
      });
      setEmailToken("");
      setEmailOtpSent(true);
      setInfoMsg(`Verification code sent to ${normEmail}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  }

  async function verifyStepOne(e: React.FormEvent) {
    e.preventDefault();
    const normPhone = normalizePhone(phone);
    const normEmail = email.trim().toLowerCase();
    if (!otpSent && !otpToken) {
      setError("Send and enter the 6-digit phone OTP first.");
      return;
    }
    if (!emailOtpSent && !emailToken) {
      setError("Send and enter the 6-digit email verification code first.");
      return;
    }
    if (password.length < 8) {
      setError("Password must be at least 8 characters.");
      return;
    }
    setBusy("verify");
    setError(null);
    setInfoMsg(null);
    try {
      let nextOtpTok = otpToken;
      if (!nextOtpTok) {
        const res = await api<{ otp_verification_token: string }>("/auth/otp/verify-token", {
          method: "POST",
          body: { phone: normPhone, code, purpose: "signup" },
        });
        nextOtpTok = res.otp_verification_token;
        setOtpToken(nextOtpTok);
      }
      let nextEmailTok = emailToken;
      if (!nextEmailTok) {
        const emailRes = await api<{ email_verification_token: string }>("/auth/email/verify-token", {
          method: "POST",
          body: { email: normEmail, code: emailCode, purpose: "signup" },
        });
        nextEmailTok = emailRes.email_verification_token;
        setEmailToken(nextEmailTok);
      }
      setStep(2);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  }

  async function completeSignup(e: React.FormEvent) {
    e.preventDefault();
    setBusy("signup");
    setError(null);
    try {
      const out = await api<Session>("/auth/signup", {
        method: "POST",
        body: {
          phone: normalizePhone(phone),
          otp_verification_token: otpToken,
          email: email.trim().toLowerCase(),
          email_verification_token: emailToken,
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
      setBusy(null);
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
          1. Phone, Email &amp; Password
        </span>
        <span className="text-ink/30">→</span>
        <span className={`badge ${step === 2 ? "border-sindoor bg-sindoor/10 text-sindoor" : "border-rule text-ink/50"}`}>
          2. Business Profile
        </span>
      </div>

      <ErrorNote error={error} />
      {infoMsg ? <Note tone="ok">{infoMsg}</Note> : null}

      {step === 1 ? (
        <div className="card card-body space-y-4">
          <form onSubmit={sendPhoneOtp} className="space-y-3">
            <Field label="Business Phone" hint="9–10 digits; Devanagari digits accepted.">
              <div className="flex gap-2">
                <Input
                  inputMode="tel"
                  value={phone}
                  onChange={(e) => {
                    setPhone(e.target.value);
                    setOtpToken("");
                  }}
                  placeholder="9841000099"
                  required
                />
                <Button type="submit" disabled={busy !== null} className="shrink-0 whitespace-nowrap">
                  {busy === "phone-otp" ? "Sending..." : otpSent ? "Resend OTP" : "Send OTP"}
                </Button>
              </div>
            </Field>
          </form>

          <form onSubmit={sendEmailOtp} className="space-y-3 border-t border-rule pt-3">
            <Field label="Business Email (Mail ID)" hint="Used for account verification & order alerts.">
              <div className="flex gap-2">
                <Input
                  type="email"
                  value={email}
                  onChange={(e) => {
                    setEmail(e.target.value);
                    setEmailToken("");
                  }}
                  placeholder="orders@company.com"
                  required
                />
                <Button type="submit" disabled={busy !== null} className="shrink-0 whitespace-nowrap">
                  {busy === "email-otp" ? "Sending..." : emailOtpSent ? "Resend Mail" : "Send Mail Code"}
                </Button>
              </div>
            </Field>
          </form>

          {otpSent || emailOtpSent ? (
            <form onSubmit={verifyStepOne} className="space-y-4 border-t border-rule pt-4">
              {otpSent ? (
                <Field label="6-digit Phone OTP" hint={otpToken ? "Phone verified." : undefined}>
                  <Input
                    inputMode="numeric"
                    maxLength={6}
                    value={code}
                    onChange={(e) => {
                      setCode(e.target.value);
                      setOtpToken("");
                    }}
                    placeholder="Phone OTP (6 digits)"
                    required
                  />
                </Field>
              ) : null}

              {emailOtpSent ? (
                <Field label="6-digit Email Code" hint={emailToken ? "Email verified." : undefined}>
                  <Input
                    inputMode="numeric"
                    maxLength={6}
                    value={emailCode}
                    onChange={(e) => {
                      setEmailCode(e.target.value);
                      setEmailToken("");
                    }}
                    placeholder="Email code (6 digits)"
                    required
                  />
                </Field>
              ) : null}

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
              <Button
                type="submit"
                variant="primary"
                className="w-full"
                disabled={busy !== null || !otpSent || !emailOtpSent}
              >
                {busy === "verify" ? "Verifying..." : "Verify & Continue →"}
              </Button>
            </form>
          ) : null}
        </div>
      ) : (
        <form onSubmit={completeSignup} className="card card-body space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 rounded-md border border-ledger/30 bg-ledger/5 px-3 py-2 text-xs text-ink/80">
            <span>
              Verified: <strong>{normalizePhone(phone)}</strong> · <strong>{email.trim().toLowerCase()}</strong>
            </span>
            <button
              type="button"
              onClick={() => setStep(1)}
              className="link text-xs font-medium"
            >
              Change
            </button>
          </div>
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
          <Button type="submit" variant="primary" className="w-full" disabled={busy !== null}>
            {busy === "signup" ? "Creating Account..." : "Complete Registration"}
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
