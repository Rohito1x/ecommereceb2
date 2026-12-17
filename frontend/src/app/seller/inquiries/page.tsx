"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { Money } from "@/components/Money";
import { Button, ErrorNote, Note, Section, StateBadge } from "@/components/ui";
import { api } from "@/lib/api";
import { parseNprToPaisa } from "@/lib/money";
import { useSession } from "@/lib/session";

type InquiryRow = {
  id: number;
  product_id: number;
  inquiry_code: string;
  buyer_tenant_id: number | null;
  wa_phone: string | null;
  unit: string;
  qty_text: string;
  price_ref_paisa: number | null;
  message_text: string;
  status: string;
  draft_order_id: number | null;
  created_at: string;
};

export default function SellerInquiriesPage() {
  const session = useSession();
  const token = session?.token;
  const [rows, setRows] = useState<InquiryRow[]>([]);
  const [buyerPhone, setBuyerPhone] = useState<Record<number, string>>({});
  const [priceNpr, setPriceNpr] = useState<Record<number, string>>({});
  const [nonce, setNonce] = useState(0);
  const [error, setError] = useState<string | null>(null);
  const [okMsg, setOkMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    setNonce((n) => n + 1);
  }, []);

  useEffect(() => {
    if (!token) return;
    let active = true;
    api<InquiryRow[]>("/market/sellers/inquiries", { token })
      .then((list) => {
        if (active) setRows(list);
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : String(err));
      });
    return () => {
      active = false;
    };
  }, [token, nonce]);

  async function convert(row: InquiryRow) {
    if (!token) return;
    setError(null);
    setOkMsg(null);
    try {
      const pNpr = priceNpr[row.id];
      const ord = await api<{ id: number }>(`/market/sellers/inquiries/${row.id}/convert`, {
        method: "POST",
        token,
        body: {
          buyer_phone: buyerPhone[row.id] || row.wa_phone || null,
          unit: row.unit,
          qty: row.qty_text,
          price_paisa: pNpr ? Number(parseNprToPaisa(pNpr)) : row.price_ref_paisa,
        },
      });
      setOkMsg(`Inquiry #${row.inquiry_code} converted into Draft Order #${ord.id}.`);
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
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
          <p className="kicker">WhatsApp Lead Capture</p>
          <h1>WhatsApp #HG Inquiries</h1>
        </div>
        <Link href="/seller/listings" className="btn text-xs no-underline">← Listings CMS</Link>
      </div>

      <ErrorNote error={error} />
      {okMsg ? <Note tone="ok">{okMsg}</Note> : null}

      <Section title={`Captured Inquiries (${rows.length})`}>
        {rows.length === 0 ? (
          <p className="text-sm text-ink/60">No WhatsApp inquiries recorded yet.</p>
        ) : (
          <div className="divide-y divide-rule">
            {rows.map((r) => (
              <div key={r.id} className="py-4 space-y-2 text-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <strong className="font-mono">#{r.inquiry_code}</strong>
                    <StateBadge state={r.status} />
                    {r.draft_order_id ? (
                      <Link href={`/orders/${r.draft_order_id}/track`} className="link text-xs">
                        Order #{r.draft_order_id} →
                      </Link>
                    ) : null}
                  </div>
                  <span className="text-xs text-ink/55">
                    {r.qty_text} {r.unit} {r.price_ref_paisa ? <Money paisa={r.price_ref_paisa} /> : null}
                  </span>
                </div>
                <p className="text-xs text-ink/70">{r.message_text}</p>
                {!r.draft_order_id ? (
                  <div className="flex flex-wrap items-center gap-2 pt-1">
                    {!r.buyer_tenant_id ? (
                      <input
                        type="text"
                        placeholder="Registered buyer phone"
                        value={buyerPhone[r.id] || ""}
                        onChange={(e) => setBuyerPhone((prev) => ({ ...prev, [r.id]: e.target.value }))}
                        className="input w-44 text-xs"
                      />
                    ) : null}
                    <input
                      type="text"
                      placeholder="Confirmed NPR / unit"
                      value={priceNpr[r.id] || ""}
                      onChange={(e) => setPriceNpr((prev) => ({ ...prev, [r.id]: e.target.value }))}
                      className="input w-36 text-xs"
                    />
                    <Button type="button" variant="primary" onClick={() => convert(r)} className="px-3 py-1 text-xs">
                      Convert to Draft Order
                    </Button>
                  </div>
                ) : null}
              </div>
            ))}
          </div>
        )}
      </Section>
    </div>
  );
}
