"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { Money } from "@/components/Money";
import { notifyCartUpdated, TrustSealBadge } from "@/components/MarketplacePrimitives";
import { Button, ErrorNote, Field, Input, KpiTile, Note, Section, StateBadge } from "@/components/ui";
import { api } from "@/lib/api";
import type { BuyerAddress, DashboardData } from "@/lib/marketplace";
import { normalizePhone } from "@/lib/phone";
import { saveSession, type SessionUser, useSession } from "@/lib/session";

export default function CustomerDashboardPage() {
  const session = useSession();
  const token = session?.token;

  const [dash, setDash] = useState<DashboardData | null>(null);
  const [addresses, setAddresses] = useState<BuyerAddress[]>([]);
  const [nonce, setNonce] = useState(0);
  const [loadedToken, setLoadedToken] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [okMsg, setOkMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  // Email verification form (for legacy phone-only accounts)
  const [verifyEmailAddr, setVerifyEmailAddr] = useState("");
  const [emailOtpSent, setEmailOtpSent] = useState(false);
  const [emailOtpCode, setEmailOtpCode] = useState("");

  // Add address form
  const [label, setLabel] = useState("");
  const [district, setDistrict] = useState("Kathmandu");
  const [addressLine, setAddressLine] = useState("");
  const [contactPhone, setContactPhone] = useState("");

  const load = useCallback(async () => {
    setNonce((n) => n + 1);
  }, []);

  useEffect(() => {
    if (!token) return;
    let active = true;
    Promise.all([
      api<DashboardData>("/market/dashboard", { token }),
      api<BuyerAddress[]>("/market/addresses", { token }).catch(() => []),
    ])
      .then(([d, a]) => {
        if (!active) return;
        setDash(d);
        setAddresses(a);
        setError(null);
        setLoadedToken(`${token}|${nonce}`);
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : String(err));
        setLoadedToken(`${token}|${nonce}`);
      });
    return () => {
      active = false;
    };
  }, [token, nonce]);

  const loading = Boolean(token) && loadedToken !== `${token}|${nonce}`;

  async function addAddress(e: React.FormEvent) {
    e.preventDefault();
    if (!token) return;
    setBusy("addr");
    setError(null);
    try {
      await api("/market/addresses", {
        method: "POST",
        token,
        body: {
          label,
          district,
          address_line: addressLine,
          contact_phone: normalizePhone(contactPhone || session?.user.phone || ""),
          is_default: addresses.length === 0,
        },
      });
      setLabel("");
      setAddressLine("");
      setContactPhone("");
      setOkMsg("Delivery address saved.");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  }

  async function setDefaultAddr(id: number) {
    if (!token) return;
    await api(`/market/addresses/${id}/default`, { method: "PATCH", token });
    await load();
  }

  async function removeAddr(id: number) {
    if (!token) return;
    await api(`/market/addresses/${id}`, { method: "DELETE", token });
    await load();
  }

  async function quickReorder(item: DashboardData["quick_reorder"][number]) {
    if (!token) return;
    setBusy(`reorder-${item.product_id}`);
    setError(null);
    setOkMsg(null);
    try {
      await api("/market/cart/items", {
        method: "POST",
        token,
        body: { product_id: item.product_id, unit: item.unit, qty: item.qty },
      });
      notifyCartUpdated();
      setOkMsg(`Added ${item.qty} ${item.unit} of ${item.name} to cart.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  }

  async function exportPrivacyJson() {
    if (!token) return;
    setBusy("privacy");
    try {
      const data = await api<Record<string, unknown>>("/account/privacy/export", { token });
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: "application/json" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "himagiri_privacy_export.json";
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  }

  async function sendDashboardEmailOtp(e: React.FormEvent) {
    e.preventDefault();
    const norm = verifyEmailAddr.trim().toLowerCase();
    if (!norm || !norm.includes("@")) {
      setError("Enter a valid email address.");
      return;
    }
    setBusy("email-req");
    setError(null);
    setOkMsg(null);
    try {
      await api("/auth/email/request", {
        method: "POST",
        body: { email: norm, purpose: "verify_email" },
      });
      setEmailOtpSent(true);
      setOkMsg(`Verification code sent to ${norm}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  }

  async function confirmDashboardEmailOtp(e: React.FormEvent) {
    e.preventDefault();
    if (!token || !session) return;
    const norm = verifyEmailAddr.trim().toLowerCase();
    setBusy("email-verify");
    setError(null);
    setOkMsg(null);
    try {
      const updatedUser = await api<SessionUser>("/auth/email/verify", {
        method: "POST",
        token,
        body: { email: norm, code: emailOtpCode },
      });
      saveSession({ ...session, user: updatedUser });
      setEmailOtpSent(false);
      setEmailOtpCode("");
      setOkMsg(`Verified email ${updatedUser.email || norm}.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  }

  if (!session) {
    return (
      <div className="card card-body max-w-md mx-auto space-y-3 text-center">
        <h1>Sign in to open your B2B Dashboard</h1>
        <div className="flex justify-center gap-2">
          <Link href="/login" className="btn btn-primary no-underline">Sign in</Link>
          <Link href="/signup" className="btn no-underline">Create Account</Link>
        </div>
      </div>
    );
  }

  if (loading || !dash) {
    return <div className="h-64 animate-pulse rounded-lg bg-rule/40" />;
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="kicker">B2B Customer Hub</p>
          <div className="flex flex-wrap items-center gap-2">
            <h1>{dash.business_name}</h1>
            {dash.trust_seal ? <TrustSealBadge /> : null}
            <span className={`badge ${dash.kyc_status === "verified" ? "badge-confirmed" : "badge-draft"}`}>
              KYC: {dash.kyc_status}
            </span>
            {session.user.email && session.user.email_verified_at ? (
              <span className="badge border-ledger/40 bg-ledger/10 text-ledger">
                Verified Mail: {session.user.email}
              </span>
            ) : null}
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          <Link href="/cart" className="btn btn-primary text-xs no-underline">
            Bulk Cart ({dash.cart_count})
          </Link>
          <Link href="/rfq" className="btn text-xs no-underline">
            Post RFQ
          </Link>
          {dash.can_sell ? (
            <Link href="/seller/listings" className="btn text-xs no-underline">
              Seller Storefront CMS →
            </Link>
          ) : null}
        </div>
      </div>

      {dash.kyc_status !== "verified" ? (
        <Note tone="error">
          PAN KYC status is <strong>{dash.kyc_status}</strong>. Admin KYC verification unlocks exact wholesale slab rates and checkout.
        </Note>
      ) : null}
      {!session.user.email_verified_at ? (
        <div className="card card-body space-y-3 border-sindoor/30 bg-cream/40">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <p className="text-xs font-semibold text-ink">Verify Business Email (Brevo)</p>
              <p className="text-xs text-ink/65">
                Link and verify a business mail ID for order &amp; security notifications.
              </p>
            </div>
          </div>
          <form onSubmit={sendDashboardEmailOtp} className="flex flex-wrap items-center gap-2">
            <Input
              type="email"
              value={verifyEmailAddr}
              onChange={(e) => setVerifyEmailAddr(e.target.value)}
              placeholder="billing@company.com"
              className="max-w-xs"
              required
            />
            <Button type="submit" disabled={busy !== null}>
              {busy === "email-req" ? "Sending..." : emailOtpSent ? "Resend Code" : "Send Verification Mail"}
            </Button>
          </form>
          {emailOtpSent ? (
            <form onSubmit={confirmDashboardEmailOtp} className="flex flex-wrap items-center gap-2">
              <Input
                inputMode="numeric"
                maxLength={6}
                value={emailOtpCode}
                onChange={(e) => setEmailOtpCode(e.target.value)}
                placeholder="6-digit Email Code"
                className="max-w-[180px]"
                required
              />
              <Button type="submit" variant="primary" disabled={busy !== null}>
                {busy === "email-verify" ? "Verifying..." : "Verify Email"}
              </Button>
            </form>
          ) : null}
        </div>
      ) : null}
      <ErrorNote error={error} />
      {okMsg ? <Note tone="ok">{okMsg}</Note> : null}

      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <KpiTile label="Active Orders" value={String(dash.active_order_count)} />
        <KpiTile label="Bulk Cart Lines" value={String(dash.cart_count)} />
        <KpiTile label="Recent RFQs" value={String(dash.recent_rfqs.length)} />
        <KpiTile label="Saved Addresses" value={String(dash.address_count)} />
      </div>

      {/* Active Orders & Tracking */}
      <Section title="Recent Orders & Live Corridor Tracking" action={<Link href="/orders" className="link text-xs">All orders →</Link>}>
        {dash.recent_orders.length === 0 ? (
          <p className="text-sm text-ink/60">No wholesale orders placed yet.</p>
        ) : (
          <div className="divide-y divide-rule">
            {dash.recent_orders.map((o) => (
              <div key={o.order_id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
                <div>
                  <div className="flex items-center gap-2">
                    <strong className="font-mono">Order #{o.order_id}</strong>
                    <StateBadge state={o.state} />
                    {o.vcts_ack_number ? (
                      <span className="badge border-ledger/30 text-ledger">VCTS {o.vcts_ack_number}</span>
                    ) : null}
                  </div>
                  <p className="text-xs text-ink/60">
                    {o.supplier_name} · Channel: {o.channel} · Status: {o.load_state || "Awaiting dispatch"}
                  </p>
                </div>
                <div className="flex items-center gap-3">
                  <span className="font-semibold tabular-nums">
                    <Money paisa={o.total_paisa} />
                  </span>
                  <Link href={`/orders/${o.order_id}/track`} className="btn px-3 py-1 text-xs no-underline">
                    Track Live →
                  </Link>
                </div>
              </div>
            ))}
          </div>
        )}
      </Section>

      {/* Quick Reorder + RFQs */}
      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="Quick Reorder">
          {dash.quick_reorder.length === 0 ? (
            <p className="text-sm text-ink/60">Past items will appear here for 1-click reorder.</p>
          ) : (
            <div className="space-y-3">
              {dash.quick_reorder.map((item) => (
                <div key={item.product_id} className="flex items-center justify-between gap-3 border-b border-rule/70 pb-2 text-xs">
                  <div className="min-w-0">
                    <Link href={`/products/${item.slug}`} className="font-semibold text-ink hover:text-sindoor truncate block">
                      {item.name}
                    </Link>
                    <p className="text-ink/55">
                      {item.seller_name} · Last: {item.qty} {item.unit}
                    </p>
                  </div>
                  <Button
                    type="button"
                    disabled={busy === `reorder-${item.product_id}`}
                    onClick={() => quickReorder(item)}
                    className="px-2.5 py-1 text-xs shrink-0"
                  >
                    {busy === `reorder-${item.product_id}` ? "Adding..." : "+ Reorder"}
                  </Button>
                </div>
              ))}
            </div>
          )}
        </Section>

        <Section title="Recent RFQs & Quotes" action={<Link href="/rfq" className="link text-xs">New RFQ →</Link>}>
          {dash.recent_rfqs.length === 0 ? (
            <p className="text-sm text-ink/60">Post a bulk RFQ to collect up to 7 competitive seller quotes.</p>
          ) : (
            <div className="space-y-3">
              {dash.recent_rfqs.map((r) => (
                <div key={r.id} className="flex items-center justify-between gap-3 border-b border-rule/70 pb-2 text-xs">
                  <div>
                    <Link href={`/rfq/${r.id}`} className="font-semibold text-ink hover:text-sindoor">
                      {r.title}
                    </Link>
                    <p className="text-ink/55">
                      {r.qty} {r.unit} · {r.quote_count} quote(s)
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <StateBadge state={r.state} />
                    <Link href={`/rfq/${r.id}`} className="link">View</Link>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Section>
      </div>

      {/* Saved Delivery Addresses */}
      <Section title="Saved Delivery Addresses">
        <div className="grid gap-6 lg:grid-cols-2">
          <div className="space-y-2.5">
            {addresses.length === 0 ? (
              <p className="text-sm text-ink/60">No saved delivery addresses yet.</p>
            ) : (
              addresses.map((a) => (
                <div key={a.id} className="rounded-md border border-rule bg-paper p-3 text-xs flex items-start justify-between gap-2">
                  <div>
                    <p className="font-semibold text-ink">
                      {a.label} {a.is_default ? <span className="badge border-ledger/40 text-ledger ml-1">Default</span> : null}
                    </p>
                    <p className="text-ink/70">{a.address_line}, {a.district}</p>
                    <p className="text-ink/55 font-mono">{a.contact_phone}</p>
                  </div>
                  <div className="flex gap-1.5">
                    {!a.is_default ? (
                      <button type="button" onClick={() => setDefaultAddr(a.id)} className="btn px-2 py-1 text-[11px]">
                        Set Default
                      </button>
                    ) : null}
                    <button type="button" onClick={() => removeAddr(a.id)} className="btn btn-danger px-2 py-1 text-[11px]">
                      Remove
                    </button>
                  </div>
                </div>
              ))
            )}
          </div>

          <form onSubmit={addAddress} className="space-y-3 border-t border-rule pt-3 lg:border-t-0 lg:border-l lg:pl-5 lg:pt-0">
            <p className="kicker">Add Warehouse / Godown Address</p>
            <div className="grid grid-cols-2 gap-2">
              <Field label="Label">
                <Input value={label} onChange={(e) => setLabel(e.target.value)} placeholder="Main Godown" required />
              </Field>
              <Field label="District">
                <Input value={district} onChange={(e) => setDistrict(e.target.value)} placeholder="Kathmandu" required />
              </Field>
            </div>
            <Field label="Full Street / Market Address">
              <Input value={addressLine} onChange={(e) => setAddressLine(e.target.value)} placeholder="Kalanki Gate 2" required />
            </Field>
            <Field label="Receiver Phone">
              <Input value={contactPhone} onChange={(e) => setContactPhone(e.target.value)} placeholder={session.user.phone} />
            </Field>
            <Button type="submit" variant="primary" disabled={busy === "addr"}>
              {busy === "addr" ? "Saving..." : "Save Delivery Address"}
            </Button>
          </form>
        </div>
      </Section>

      {/* Privacy & Data Export (GDPR / Nepal Privacy Act 2075) */}
      <div className="card card-body flex flex-wrap items-center justify-between gap-3 text-xs">
        <div>
          <p className="font-semibold text-ink">Data Portability &amp; Statutory Retention</p>
          <p className="text-ink/60">
            Download your business profile, orders, cart, RFQs &amp; consents as JSON (immutable ledgers remain archived per tax &amp; ECA 2081 law).
          </p>
        </div>
        <Button type="button" onClick={exportPrivacyJson} disabled={busy === "privacy"}>
          {busy === "privacy" ? "Preparing..." : "Download Privacy Export (JSON)"}
        </Button>
      </div>
    </div>
  );
}
