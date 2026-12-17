"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { Money } from "@/components/Money";
import { Button, ErrorNote, Field, Input, Section, Select, StateBadge } from "@/components/ui";
import { api } from "@/lib/api";
import { canBuySession, canSellSession, type TradeHub } from "@/lib/marketplace";
import { parseNprToPaisa } from "@/lib/money";
import { useSession } from "@/lib/session";

type RfqRow = {
  id: number;
  category: string;
  title: string;
  unit: string;
  qty: string;
  target_price_paisa: number | null;
  hub_slug: string;
  hub_name: string;
  state: string;
  quote_count: number;
  created_at: string;
};

export default function RfqHubPage() {
  const session = useSession();
  const token = session?.token;
  const isBuyer = canBuySession(session);
  const isSeller = canSellSession(session);

  const [hubs, setHubs] = useState<TradeHub[]>([]);
  const [mine, setMine] = useState<RfqRow[]>([]);
  const [openRfqs, setOpenRfqs] = useState<RfqRow[]>([]);
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState("wires");
  const [unit, setUnit] = useState("coil");
  const [qty, setQty] = useState("50");
  const [targetNpr, setTargetNpr] = useState("");
  const [hubSlug, setHubSlug] = useState("kathmandu");
  const [notes, setNotes] = useState("");
  const [nonce, setNonce] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setNonce((n) => n + 1);
  }, []);

  useEffect(() => {
    api<TradeHub[]>("/market/hubs").then(setHubs).catch(() => {});
    if (!token) return;
    if (isBuyer) {
      api<RfqRow[]>("/market/rfqs?scope=mine", { token }).then(setMine).catch(() => {});
    }
    if (isSeller) {
      api<RfqRow[]>("/market/rfqs?scope=open", { token }).then(setOpenRfqs).catch(() => {});
    }
  }, [token, isBuyer, isSeller, nonce]);

  async function submitRfq(e: React.FormEvent) {
    e.preventDefault();
    if (!token) return;
    setBusy(true);
    setError(null);
    try {
      const targetPaisa = targetNpr.trim() ? Number(parseNprToPaisa(targetNpr.trim())) : null;
      await api("/market/rfqs", {
        method: "POST",
        token,
        body: {
          category,
          title,
          unit,
          qty,
          target_price_paisa: targetPaisa,
          trade_hub_slug: hubSlug,
          notes,
        },
      });
      setTitle("");
      setNotes("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <p className="kicker">Reverse Wholesale Marketplace</p>
        <h1>Bulk RFQs &amp; Quotes</h1>
        <p className="text-sm text-ink/65">
          Post a bulk requirement and compare up to 7 verified seller quotes before converting into an order.
        </p>
      </div>

      {!session ? (
        <div className="card card-body max-w-md space-y-3">
          <p className="text-sm text-ink/70">Sign in to post RFQs or quote incoming buyer requests.</p>
          <Link href="/login" className="btn btn-primary no-underline w-fit">Sign in →</Link>
        </div>
      ) : (
        <>
          <ErrorNote error={error} />

          {isBuyer ? (
            <Section title="Post New Bulk RFQ">
              <form onSubmit={submitRfq} className="grid gap-3 sm:grid-cols-3">
                <div className="sm:col-span-2">
                  <Field label="Requirement Title">
                    <Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. 200 coils 2.5 sqmm FR copper wire" required />
                  </Field>
                </div>
                <Field label="Category">
                  <Select value={category} onChange={(e) => setCategory(e.target.value)}>
                    <option value="wires">Wires &amp; Cables</option>
                    <option value="pipes">Pipes &amp; Fittings</option>
                    <option value="steel">TMT Steel &amp; Hardware</option>
                    <option value="switchgear">Switchgear</option>
                    <option value="fasteners">Fasteners</option>
                    <option value="electricals">Electricals</option>
                  </Select>
                </Field>
                <Field label="Quantity">
                  <Input value={qty} onChange={(e) => setQty(e.target.value)} required />
                </Field>
                <Field label="Unit">
                  <Select value={unit} onChange={(e) => setUnit(e.target.value)}>
                    {["coil", "piece", "kg", "bundle", "bora", "carton", "foot"].map((u) => (
                      <option key={u} value={u}>{u}</option>
                    ))}
                  </Select>
                </Field>
                <Field label="Delivery Hub">
                  <Select value={hubSlug} onChange={(e) => setHubSlug(e.target.value)}>
                    {hubs.map((h) => (
                      <option key={h.slug} value={h.slug}>{h.name}</option>
                    ))}
                  </Select>
                </Field>
                <Field label="Target NPR/unit (optional)">
                  <Input value={targetNpr} onChange={(e) => setTargetNpr(e.target.value)} placeholder="2450" />
                </Field>
                <div className="sm:col-span-2">
                  <Field label="Specs / Delivery Notes">
                    <Input value={notes} onChange={(e) => setNotes(e.target.value)} placeholder="Brand preference, delivery timeline" />
                  </Field>
                </div>
                <div className="sm:col-span-3">
                  <Button type="submit" variant="primary" disabled={busy}>
                    {busy ? "Publishing RFQ..." : "Publish RFQ to Verified Sellers"}
                  </Button>
                </div>
              </form>
            </Section>
          ) : null}

          {isBuyer ? (
            <Section title="My Posted RFQs">
              {mine.length === 0 ? (
                <p className="text-sm text-ink/60">No RFQs posted yet.</p>
              ) : (
                <div className="divide-y divide-rule">
                  {mine.map((r) => (
                    <div key={r.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
                      <div>
                        <Link href={`/rfq/${r.id}`} className="font-semibold text-ink hover:text-sindoor">
                          {r.title}
                        </Link>
                        <p className="text-xs text-ink/60">
                          {r.qty} {r.unit} · {r.hub_name} · {r.quote_count} quote(s)
                        </p>
                      </div>
                      <div className="flex items-center gap-2">
                        {r.target_price_paisa ? <Money paisa={r.target_price_paisa} /> : null}
                        <StateBadge state={r.state} />
                        <Link href={`/rfq/${r.id}`} className="btn px-3 py-1 text-xs no-underline">
                          Compare Quotes →
                        </Link>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </Section>
          ) : null}

          {isSeller ? (
            <Section title="Open Marketplace RFQs to Quote">
              {openRfqs.length === 0 ? (
                <p className="text-sm text-ink/60">No open RFQs available right now.</p>
              ) : (
                <div className="divide-y divide-rule">
                  {openRfqs.map((r) => (
                    <div key={r.id} className="flex flex-wrap items-center justify-between gap-3 py-3 text-sm">
                      <div>
                        <Link href={`/rfq/${r.id}`} className="font-semibold text-ink hover:text-sindoor">
                          {r.title}
                        </Link>
                        <p className="text-xs text-ink/60">
                          {r.qty} {r.unit} · Hub: {r.hub_name} · {r.quote_count}/7 quotes submitted
                        </p>
                      </div>
                      <Link href={`/rfq/${r.id}`} className="btn btn-primary px-3 py-1 text-xs no-underline">
                        Submit Quote →
                      </Link>
                    </div>
                  ))}
                </div>
              )}
            </Section>
          ) : null}
        </>
      )}
    </div>
  );
}
