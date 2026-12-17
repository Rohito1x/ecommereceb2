"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { Money } from "@/components/Money";
import { Button, ErrorNote, Note, Section, Select } from "@/components/ui";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";

type SubState = {
  kind: string;
  plan: string;
  expires_at: string | null;
  expired: boolean;
  price_paisa: number;
  max_skus: number | null;
  max_users: number | null;
};

type GatewayInit = {
  gateway: "fonepay" | "esewa";
  transaction_uuid: string;
  amount_paisa: number;
  action_url: string;
  fields: Record<string, string>;
  sandbox_mode: boolean;
};

export default function SellerSubscriptionPage() {
  const session = useSession();
  const token = session?.token;
  const [sub, setSub] = useState<SubState | null>(null);
  const [plan, setPlan] = useState<"starter" | "growth" | "multi_branch">("growth");
  const [gwInit, setGwInit] = useState<GatewayInit | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [okMsg, setOkMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  useEffect(() => {
    if (!token) return;
    let active = true;
    api<SubState>("/tenants/me/subscription", { token })
      .then((s) => {
        if (active) setSub(s);
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : String(err));
      });
    return () => {
      active = false;
    };
  }, [token]);

  async function initiate(gateway: "fonepay" | "esewa") {
    if (!token) return;
    setBusy(gateway);
    setError(null);
    setOkMsg(null);
    try {
      const res = await api<GatewayInit>(`/payments/${gateway}/initiate`, {
        method: "POST",
        token,
        body: {
          purpose: "subscription",
          plan,
          return_url: `${window.location.origin}/seller/subscription`,
        },
      });
      setGwInit(res);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  }

  if (!session) {
    return (
      <div className="card card-body max-w-md mx-auto text-center space-y-3">
        <h1>Sign in as Seller</h1>
        <Link href="/login" className="btn btn-primary no-underline mx-auto">Sign in</Link>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex items-end justify-between">
        <div>
          <p className="kicker">SaaS Subscription &amp; PSP Renewal</p>
          <h1>Supplier Plan &amp; Billing</h1>
        </div>
        <Link href="/seller/listings" className="btn text-xs no-underline">← Listings CMS</Link>
      </div>

      <ErrorNote error={error} />
      {okMsg ? <Note tone="ok">{okMsg}</Note> : null}

      {sub ? (
        <Section title="Current Plan">
          <div className="grid gap-3 sm:grid-cols-3 text-sm">
            <div>
              <p className="kicker">Plan</p>
              <p className="font-semibold capitalize">{sub.plan.replace("_", " ")}</p>
            </div>
            <div>
              <p className="kicker">Monthly Rate</p>
              <p className="font-semibold tabular-nums"><Money paisa={sub.price_paisa} /></p>
            </div>
            <div>
              <p className="kicker">Expires</p>
              <p className="font-mono text-xs">{sub.expires_at ? sub.expires_at.slice(0, 10) : "Never (Buyer free)"}</p>
            </div>
          </div>
        </Section>
      ) : null}

      <Section title="Renew or Upgrade via Nepal PSP (Fonepay / eSewa v2)">
        <div className="space-y-4">
          <div className="max-w-xs">
            <Select value={plan} onChange={(e) => setPlan(e.target.value as "starter" | "growth" | "multi_branch")}>
              <option value="starter">Starter — NPR 2,500 / mo (500 SKUs, 3 users)</option>
              <option value="growth">Growth — NPR 5,000 / mo (2,000 SKUs, 10 users)</option>
              <option value="multi_branch">Multi-Branch — NPR 9,000 / mo (Unlimited SKUs, 25 users)</option>
            </Select>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button type="button" variant="primary" disabled={busy !== null} onClick={() => initiate("fonepay")}>
              {busy === "fonepay" ? "Preparing..." : "Pay via Fonepay (HMAC-SHA512)"}
            </Button>
            <Button type="button" variant="ledger" disabled={busy !== null} onClick={() => initiate("esewa")}>
              {busy === "esewa" ? "Preparing..." : "Pay via eSewa v2 (HMAC-SHA256)"}
            </Button>
          </div>
          <p className="text-xs text-ink/60">
            Zero self-custody (NRB 2079 Policy): payments settle directly into the merchant PSP account; ConnectIPS bank transfers are confirmed by Himagiri Ops.
          </p>

          {gwInit ? (
            <div className="rounded-md border border-rule bg-paper p-4 space-y-2 text-xs">
              <p className="font-semibold">
                Gateway Checkout Ready: {gwInit.gateway.toUpperCase()} · Ref <code className="font-mono">{gwInit.transaction_uuid}</code>
              </p>
              <p>Amount: <Money paisa={gwInit.amount_paisa} /> {gwInit.sandbox_mode ? "(Sandbox adapter ready for live keys)" : ""}</p>
              <form action={gwInit.action_url} method="POST" target="_blank" rel="noopener noreferrer">
                {Object.entries(gwInit.fields).map(([k, v]) => (
                  <input key={k} type="hidden" name={k} value={v} />
                ))}
                <Button type="submit" variant="primary" className="text-xs">
                  Proceed to {gwInit.gateway.toUpperCase()} Checkout →
                </Button>
              </form>
            </div>
          ) : null}
        </div>
      </Section>
    </div>
  );
}
