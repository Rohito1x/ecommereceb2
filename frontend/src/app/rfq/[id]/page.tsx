"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";

import { Money } from "@/components/Money";
import { Button, ErrorNote, Field, Input, Section, StateBadge } from "@/components/ui";
import { api } from "@/lib/api";
import { parseNprToPaisa } from "@/lib/money";
import { useSession } from "@/lib/session";

type RfqDetail = {
  id: number;
  viewer_role: "buyer" | "seller";
  product_id: number | null;
  category?: string;
  title?: string;
  unit: string;
  qty: string;
  target_price_paisa?: number | null;
  hub_name?: string;
  notes?: string;
  state: string;
  quote_count: number;
  quotes: {
    id: number;
    supplier_tenant_id: number;
    supplier_name?: string;
    unit: string;
    qty: string;
    unit_price_paisa: number;
    total_paisa: number;
    delivery_days: number;
    notes: string;
    state: string;
  }[];
};

function RfqDetailInner() {
  const params = useParams<{ id: string }>();
  const rfqId = String(params?.id || "");
  const session = useSession();
  const token = session?.token;
  const router = useRouter();

  const [rfq, setRfq] = useState<RfqDetail | null>(null);
  const [unitPriceNpr, setUnitPriceNpr] = useState("");
  const [deliveryDays, setDeliveryDays] = useState("2");
  const [notes, setNotes] = useState("");
  const [nonce, setNonce] = useState(0);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setNonce((n) => n + 1);
  }, []);

  useEffect(() => {
    if (!token || !rfqId) return;
    let active = true;
    api<RfqDetail>(`/market/rfqs/${encodeURIComponent(rfqId)}`, { token })
      .then((res) => {
        if (active) setRfq(res);
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : "Could not load RFQ");
      });
    return () => {
      active = false;
    };
  }, [rfqId, token, nonce]);

  async function submitQuote(e: React.FormEvent) {
    e.preventDefault();
    if (!token || !rfq) return;
    setBusy("quote");
    setError(null);
    try {
      const unitPricePaisa = Number(parseNprToPaisa(unitPriceNpr.trim()));
      await api(`/market/rfqs/${rfq.id}/quotes`, {
        method: "POST",
        token,
        body: {
          unit: rfq.unit,
          qty: rfq.qty,
          unit_price_paisa: unitPricePaisa,
          delivery_days: Number(deliveryDays),
          notes,
        },
      });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  }

  async function acceptQuote(quoteId: number) {
    if (!token || !rfq) return;
    setBusy(`acc-${quoteId}`);
    setError(null);
    try {
      const ord = await api<{ id: number }>(`/market/rfqs/${rfq.id}/quotes/${quoteId}/accept`, {
        method: "POST",
        token,
      });
      router.push(`/orders/${ord.id}/track`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  }

  if (!session) {
    return (
      <div className="card card-body max-w-md mx-auto text-center space-y-3">
        <h1>Sign in to view RFQ details</h1>
        <Link href="/login" className="btn btn-primary no-underline mx-auto">Sign in</Link>
      </div>
    );
  }

  if (!rfq) return <ErrorNote error={error} />;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <p className="kicker">RFQ #{rfq.id}</p>
          <div className="flex items-center gap-2">
            <h1>{rfq.title || `${rfq.qty} ${rfq.unit}`}</h1>
            <StateBadge state={rfq.state} />
          </div>
          <p className="text-xs text-ink/60">
            Quantity: {rfq.qty} {rfq.unit} · Quotes: {rfq.quote_count}/7
          </p>
        </div>
        <Link href="/rfq" className="btn text-xs no-underline">← Back to RFQs</Link>
      </div>

      <ErrorNote error={error} />

      {rfq.viewer_role === "seller" && rfq.quotes.length === 0 ? (
        <Section title="Submit Competitive Wholesale Quote">
          <form onSubmit={submitQuote} className="grid gap-3 sm:grid-cols-3">
            <Field label={`Unit Price NPR / ${rfq.unit}`}>
              <Input value={unitPriceNpr} onChange={(e) => setUnitPriceNpr(e.target.value)} placeholder="2450" required />
            </Field>
            <Field label="Dispatch Days">
              <Input type="number" min="0" value={deliveryDays} onChange={(e) => setDeliveryDays(e.target.value)} required />
            </Field>
            <Field label="Notes">
              <Input value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Ready in Birgunj warehouse" />
            </Field>
            <div className="sm:col-span-3">
              <Button type="submit" variant="primary" disabled={busy === "quote"}>
                {busy === "quote" ? "Submitting..." : "Submit Binding Quote"}
              </Button>
            </div>
          </form>
        </Section>
      ) : null}

      <Section title={`Quotes (${rfq.quotes.length})`}>
        {rfq.quotes.length === 0 ? (
          <p className="text-sm text-ink/60">No supplier quotes received yet.</p>
        ) : (
          <div className="divide-y divide-rule">
            {rfq.quotes.map((q) => (
              <div key={q.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
                <div>
                  <p className="font-semibold text-ink">{q.supplier_name || `Your Quote #${q.id}`}</p>
                  <p className="text-xs text-ink/60">
                    <Money paisa={q.unit_price_paisa} /> / {q.unit} × {q.qty} · {q.delivery_days} day(s) · {q.notes}
                  </p>
                </div>
                <div className="flex items-center gap-3">
                  <strong className="tabular-nums"><Money paisa={q.total_paisa} /></strong>
                  <StateBadge state={q.state} />
                  {rfq.viewer_role === "buyer" && q.state === "submitted" && rfq.state !== "awarded" ? (
                    <Button
                      type="button"
                      variant="primary"
                      disabled={busy !== null}
                      onClick={() => acceptQuote(q.id)}
                      className="px-3 py-1 text-xs"
                    >
                      {busy === `acc-${q.id}` ? "Awarding..." : "Accept Quote"}
                    </Button>
                  ) : null}
                </div>
              </div>
            ))}
          </div>
        )}
      </Section>
    </div>
  );
}

export default function RfqDetailPage() {
  return (
    <Suspense fallback={<div className="h-48 animate-pulse rounded-lg bg-rule/40" />}>
      <RfqDetailInner />
    </Suspense>
  );
}
