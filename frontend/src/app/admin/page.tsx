"use client";

import { useState } from "react";

import { Money } from "@/components/Money";
import {
  Button,
  Empty,
  ErrorNote,
  Field,
  Input,
  Note,
  Section,
  Select,
  SignInPrompt,
} from "@/components/ui";
import { api } from "@/lib/api";
import { formatPaisaToNpr, paisaToSafeNumber, parseNprToPaisa } from "@/lib/money";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

type TenantRow = {
  id: number;
  kind: string;
  name: string;
  kyc_status: string;
  pan: string | null;
};

type Subscription = {
  kind: string;
  plan: string;
  expires_at: string | null;
  expired: boolean;
  price_paisa: number;
  max_skus: number | null;
  max_users: number | null;
};

const PLANS = ["pilot", "starter", "growth", "multi_branch"] as const;
// Tenant creation only accepts the sellable tiers; every new supplier starts
// on the 90-day pilot and the admin assigns a paid plan in the section below.
const CREATE_TIERS = ["starter", "growth", "multi_branch"] as const;

export default function AdminPage() {
  const session = useSession();
  if (!session) return <SignInPrompt />;
  if (session.user.role !== "platform_admin") {
    return <Note tone="error">Platform admin only. This page manages tenants.</Note>;
  }
  return <AdminConsole token={session.token} />;
}

function AdminConsole({ token }: { token: string }) {
  const tenants = useApi<TenantRow[]>(`/platform/tenants`, token);
  const [error, setError] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const [kind, setKind] = useState<"supplier" | "wholesaler">("supplier");
  const [name, setName] = useState("");
  const [ownerPhone, setOwnerPhone] = useState("");
  const [ownerName, setOwnerName] = useState("");
  const [pan, setPan] = useState("");
  const [vat, setVat] = useState(false);
  const [tier, setTier] = useState("starter");

  const [kycId, setKycId] = useState("");
  const [kycPan, setKycPan] = useState("");
  const [kycVat, setKycVat] = useState("");

  const [subId, setSubId] = useState("");
  const subscription = useApi<Subscription>(
    subId ? `/platform/tenants/${subId}/subscription` : null,
    token,
  );
  const [plan, setPlan] = useState<(typeof PLANS)[number]>("growth");
  const [method, setMethod] = useState<"fonepay" | "connectips">("fonepay");
  const [bankRef, setBankRef] = useState("");
  const [amountNpr, setAmountNpr] = useState("");

  async function run(key: string, action: () => Promise<string>) {
    setBusy(key);
    setError(null);
    setOk(null);
    try {
      setOk(await action());
      tenants.reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(null);
    }
  }

  function createTenant() {
    return run("create", async () => {
      const tenant = await api<{ id: number; name: string }>("/platform/tenants", {
        method: "POST",
        token,
        body: {
          kind,
          name,
          owner_phone: ownerPhone,
          owner_name: ownerName,
          ...(pan.trim() ? { pan: pan.trim() } : {}),
          vat_registered: kind === "supplier" ? vat : false,
          ...(kind === "supplier" ? { saas_tier: tier } : {}),
        },
      });
      setName("");
      setOwnerPhone("");
      setOwnerName("");
      setPan("");
      return `Tenant #${tenant.id} ${tenant.name} created. Its owner can sign in with the OTP sent to ${ownerPhone}.`;
    });
  }

  function verifyKyc() {
    return run("kyc", async () => {
      const body: Record<string, unknown> = {};
      if (kycPan.trim()) body.pan = kycPan.trim();
      if (kycVat === "yes") body.vat_registered = true;
      if (kycVat === "no") body.vat_registered = false;
      const tenant = await api<{ id: number; kyc_status: string }>(
        `/platform/tenants/${kycId}/kyc/verify`,
        { method: "POST", token, body },
      );
      return `Tenant #${tenant.id} KYC is now ${tenant.kyc_status}.`;
    });
  }

  function assignPlan() {
    return run("plan", async () => {
      const out = await api<{ plan: string; expires_at: string }>(
        `/platform/tenants/${subId}/subscription`,
        { method: "POST", token, body: { plan } },
      );
      subscription.reload();
      return `Tenant #${subId} moved to ${out.plan} until ${out.expires_at.slice(0, 10)}.`;
    });
  }

  function recordPayment() {
    return run("payment", async () => {
      const out = await api<{ bank_ref: string; period_end: string }>(
        `/platform/tenants/${subId}/subscription/payments`,
        {
          method: "POST",
          token,
          body: {
            method,
            bank_ref: bankRef.trim(),
            amount_paisa: paisaToSafeNumber(parseNprToPaisa(amountNpr)),
          },
        },
      );
      setBankRef("");
      setAmountNpr("");
      subscription.reload();
      return `Payment ${out.bank_ref} recorded; paid through ${out.period_end.slice(0, 10)}.`;
    });
  }

  const selected = tenants.data?.find((t) => String(t.id) === subId);

  return (
    <div className="space-y-5">
      <div>
        <p className="kicker">Platform</p>
        <h1>Admin</h1>
        <p className="mt-1 text-sm text-ink/60">
          Create tenants, verify PAN/VAT KYC, and manage supplier subscriptions.
        </p>
      </div>

      <ErrorNote error={error} />
      {ok ? <Note tone="ok">{ok}</Note> : null}

      <Section title="Tenants">
        <ErrorNote error={tenants.error} />
        {tenants.data?.length ? (
          <div className="overflow-x-auto">
            <table className="table">
              <thead>
                <tr>
                  <th>#</th>
                  <th>Kind</th>
                  <th>Name</th>
                  <th>PAN</th>
                  <th>KYC</th>
                </tr>
              </thead>
              <tbody>
                {tenants.data.map((tenant) => (
                  <tr key={tenant.id}>
                    <td className="tabular-nums">{tenant.id}</td>
                    <td className="text-xs uppercase tracking-wider text-ink/60">{tenant.kind}</td>
                    <td>{tenant.name}</td>
                    <td className="font-mono text-xs">{tenant.pan ?? "—"}</td>
                    <td>
                      <span
                        className={`badge ${
                          tenant.kyc_status === "verified" ? "badge-confirmed" : "badge-draft"
                        }`}
                      >
                        {tenant.kyc_status}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty>No tenants yet.</Empty>
        )}
      </Section>

      <Section title="Create tenant">
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Kind">
            <Select
              value={kind}
              onChange={(event) => setKind(event.target.value as "supplier" | "wholesaler")}
            >
              <option value="supplier">supplier</option>
              <option value="wholesaler">wholesaler</option>
            </Select>
          </Field>
          <Field label="Business name">
            <Input value={name} onChange={(event) => setName(event.target.value)} />
          </Field>
          <Field label="Owner phone" hint="The owner signs in with OTP on this phone.">
            <Input
              inputMode="tel"
              value={ownerPhone}
              onChange={(event) => setOwnerPhone(event.target.value)}
            />
          </Field>
          <Field label="Owner name">
            <Input value={ownerName} onChange={(event) => setOwnerName(event.target.value)} />
          </Field>
          <Field label="PAN (optional now)">
            <Input value={pan} onChange={(event) => setPan(event.target.value)} />
          </Field>
          {kind === "supplier" ? (
            <>
              <Field label="Price tier" hint="The supplier still starts on the 90-day pilot.">
                <Select value={tier} onChange={(event) => setTier(event.target.value)}>
                  {CREATE_TIERS.map((p) => (
                    <option key={p} value={p}>
                      {p}
                    </option>
                  ))}
                </Select>
              </Field>
              <label className="flex items-end gap-2 pb-2 text-sm">
                <input type="checkbox" checked={vat} onChange={(e) => setVat(e.target.checked)} />
                VAT registered
              </label>
            </>
          ) : null}
        </div>
        <div className="mt-3">
          <Button
            variant="primary"
            disabled={busy !== null || !name.trim() || !ownerPhone.trim()}
            onClick={createTenant}
          >
            {busy === "create" ? "Creating…" : "Create tenant"}
          </Button>
        </div>
      </Section>

      <Section title="Verify PAN/VAT KYC">
        <div className="grid gap-3 sm:grid-cols-4">
          <Field label="Tenant id">
            <Input
              inputMode="numeric"
              value={kycId}
              onChange={(event) => setKycId(event.target.value)}
            />
          </Field>
          <Field label="PAN" hint="9 digits; blank keeps the current value.">
            <Input value={kycPan} onChange={(event) => setKycPan(event.target.value)} />
          </Field>
          <Field label="VAT registered">
            <Select value={kycVat} onChange={(event) => setKycVat(event.target.value)}>
              <option value="">keep current</option>
              <option value="yes">yes</option>
              <option value="no">no</option>
            </Select>
          </Field>
          <div className="flex items-end">
            <Button
              variant="primary"
              disabled={busy !== null || !kycId.trim()}
              onClick={verifyKyc}
            >
              {busy === "kyc" ? "Verifying…" : "Verify KYC"}
            </Button>
          </div>
        </div>
      </Section>

      <Section title="Supplier subscription">
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Tenant id" hint="Suppliers only; wholesalers are free forever.">
            <Input
              inputMode="numeric"
              value={subId}
              onChange={(event) => setSubId(event.target.value)}
            />
          </Field>
          <div className="flex items-end">
            <Button disabled={!subId} onClick={() => subscription.reload()}>
              Load subscription
            </Button>
          </div>
        </div>

        <ErrorNote error={subscription.error} />
        {subscription.data ? (
          <div className="mt-3 space-y-2 border-t border-rule pt-3 text-sm">
            <p className="flex flex-wrap items-center gap-2">
              <span className="badge border-sindoor/40 text-sindoor">{subscription.data.plan}</span>
              <span className="text-ink/60">
                {subscription.data.expired ? "read-only grace mode" : "active"} · expires{" "}
                {subscription.data.expires_at?.slice(0, 10) ?? "never"} ·{" "}
                <Money paisa={subscription.data.price_paisa} />/mo ·{" "}
                {subscription.data.max_skus ?? "unlimited"} SKUs /{" "}
                {subscription.data.max_users ?? "unlimited"} users
              </span>
            </p>
          </div>
        ) : selected ? (
          <p className="mt-3 text-sm text-ink/60">
            {selected.name} (#{selected.id}) · {selected.kind}
          </p>
        ) : null}

        <div className="mt-4 grid gap-3 border-t border-rule pt-3 sm:grid-cols-3">
          <Field label="Assign / upgrade plan">
            <Select
              value={plan}
              onChange={(event) => setPlan(event.target.value as (typeof PLANS)[number])}
            >
              {PLANS.map((p) => (
                <option key={p} value={p}>
                  {p}
                </option>
              ))}
            </Select>
          </Field>
          <div className="flex items-end">
            <Button
              variant="primary"
              disabled={busy !== null || !subId}
              onClick={assignPlan}
            >
              {busy === "plan" ? "Assigning…" : "Assign plan"}
            </Button>
          </div>
        </div>

        <div className="mt-4 grid gap-3 border-t border-rule pt-3 sm:grid-cols-4">
          <Field label="Renewal method">
            <Select
              value={method}
              onChange={(event) => setMethod(event.target.value as "fonepay" | "connectips")}
            >
              <option value="fonepay">fonepay</option>
              <option value="connectips">connectips</option>
            </Select>
          </Field>
          <Field label="Bank reference" hint="Unique per tenant; never posted twice.">
            <Input value={bankRef} onChange={(event) => setBankRef(event.target.value)} />
          </Field>
          <Field
            label="Amount (NPR)"
            hint={
              subscription.data
                ? `Must equal the plan price: ${formatPaisaToNpr(String(subscription.data.price_paisa))}`
                : "Must equal the current plan price."
            }
          >
            <Input
              inputMode="decimal"
              value={amountNpr}
              onChange={(event) => setAmountNpr(event.target.value)}
            />
          </Field>
          <div className="flex items-end">
            <Button
              variant="primary"
              disabled={busy !== null || !subId || !bankRef.trim() || !amountNpr.trim()}
              onClick={recordPayment}
            >
              {busy === "payment" ? "Recording…" : "Record payment"}
            </Button>
          </div>
        </div>
      </Section>
    </div>
  );
}
