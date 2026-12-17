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
  StateBadge,
} from "@/components/ui";
import { api, download } from "@/lib/api";
import { parseNprToPaisa, paisaToSafeNumber } from "@/lib/money";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

type AgingRow = {
  order_id: number;
  buyer_tenant_id: number;
  external_invoice_no: string | null;
  outstanding_paisa: number;
  bucket: string;
};

type Settlement = {
  id: number;
  load_id: number;
  amount_paisa: number;
  rail: string;
  status: string;
  due_at: string;
  bank_ref: string | null;
  settled_at: string | null;
  created_at: string;
};

type MyLedger = {
  balance_paisa: number;
  lines: {
    id: number;
    entry_date: string;
    account_code: number;
    amount: number;
    memo: string;
    external_invoice_no: string | null;
    ref_type: string | null;
    ref_id: number | null;
  }[];
};

type Site = {
  id: number;
  name: string;
  contractor_name: string;
  contractor_phone: string;
  address: string;
  balance_paisa: number;
};

type SiteDetail = Site & {
  lines: { id: number; memo: string; amount_paisa: number; entry_date: string }[];
};

type Consent = {
  id: number;
  bank_name: string;
  expires_at: string;
  revoked_at: string | null;
  created_at: string;
};

type OrderBrief = {
  id: number;
  state: string;
  buyer_tenant_id: number;
  total_paisa: number;
};

type JournalRow = {
  id: number;
  entry_type: string;
  memo: string;
  external_invoice_no: string | null;
  ref_type: string | null;
  ref_id: number | null;
  entry_date: string;
  lines: {
    id: number;
    account_code: number;
    amount: number;
    memo: string;
  }[];
};

export default function UdharoPage() {
  const session = useSession();
  const token = session?.token;
  const kind = session?.tenant?.kind;

  if (!session) return <SignInPrompt />;
  if (kind === "supplier") return <SupplierUdharo token={token} />;
  if (kind === "wholesaler") return <WholesalerUdharo token={token} />;
  return <Note>Platform admins have no ledger tenant context.</Note>;
}

function SupplierUdharo({ token }: { token?: string }) {
  const aging = useApi<AgingRow[]>(token ? "/ledger/udharo/aging" : null, token);
  const settlements = useApi<Settlement[]>(token ? "/settlements" : null, token);
  const orders = useApi<OrderBrief[]>(token ? "/orders" : null, token);
  const journals = useApi<JournalRow[]>(token ? "/ledger/journals" : null, token);

  const [invOrderId, setInvOrderId] = useState("");
  const [invNo, setInvNo] = useState("");
  const [invDate, setInvDate] = useState("");
  const [rcptOrderId, setRcptOrderId] = useState("");
  const [rcptMethod, setRcptMethod] = useState("bank_transfer");
  const [rcptRef, setRcptRef] = useState("");
  const [rcptAmount, setRcptAmount] = useState("");
  const [fromDate, setFromDate] = useState("");
  const [toDate, setToDate] = useState("");

  const [error, setError] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const confirmedOrders = (orders.data ?? []).filter((o) => o.state === "confirmed");
  const openAging = (aging.data ?? []).filter((a) => a.outstanding_paisa > 0);

  async function run(action: () => Promise<string>, reloadAfter = true) {
    setBusy(true);
    setError(null);
    setOk(null);
    try {
      setOk(await action());
      if (reloadAfter) {
        aging.reload();
        journals.reload();
        settlements.reload();
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  }

  async function exportCsv() {
    if (!token) return;
    await run(async () => {
      const qs = new URLSearchParams();
      if (fromDate) qs.set("from_date", fromDate);
      if (toDate) qs.set("to_date", toDate);
      const suffix = qs.toString() ? `?${qs.toString()}` : "";
      await download(`/ledger/export${suffix}`, token, "himagiri_ledger.csv");
      return "Exported Tally/BUSY CSV.";
    }, false);
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="kicker">Supplier</p>
          <h1>Udharo</h1>
        </div>
        <div className="row items-end">
          <Field label="From (AD)">
            <Input
              type="date"
              className="w-36"
              value={fromDate}
              onChange={(e) => setFromDate(e.target.value)}
            />
          </Field>
          <Field label="To (AD)">
            <Input
              type="date"
              className="w-36"
              value={toDate}
              onChange={(e) => setToDate(e.target.value)}
            />
          </Field>
          <Button variant="primary" disabled={busy} onClick={exportCsv}>
            {busy ? "Exporting…" : "Export Tally/BUSY CSV"}
          </Button>
        </div>
      </div>

      <ErrorNote error={error} />
      {ok ? <Note tone="ok">{ok}</Note> : null}

      <div className="grid gap-5 sm:grid-cols-2">
        <Section title="Link Tally/BUSY invoice">
          <div className="space-y-3">
            <Field label="Confirmed order">
              <Select value={invOrderId} onChange={(e) => setInvOrderId(e.target.value)}>
                <option value="">Choose order…</option>
                {confirmedOrders.map((o) => (
                  <option key={o.id} value={o.id}>
                    Order #{o.id} (buyer #{o.buyer_tenant_id})
                  </option>
                ))}
              </Select>
            </Field>
            <div className="row items-end">
              <Field label="External invoice no.">
                <Input
                  className="w-40"
                  value={invNo}
                  onChange={(e) => setInvNo(e.target.value)}
                  placeholder="TALLY-2083-001"
                />
              </Field>
              <Field label="Invoice date (AD, opt.)">
                <Input
                  type="date"
                  className="w-36"
                  value={invDate}
                  onChange={(e) => setInvDate(e.target.value)}
                />
              </Field>
            </div>
            <Button
              variant="primary"
              disabled={busy || !invOrderId || !invNo.trim()}
              onClick={() =>
                run(async () => {
                  await api("/ledger/udharo-invoice", {
                    method: "POST",
                    token,
                    body: {
                      order_id: Number(invOrderId),
                      external_invoice_no: invNo.trim(),
                      ...(invDate ? { invoice_date: invDate } : {}),
                    },
                  });
                  setInvOrderId("");
                  setInvNo("");
                  setInvDate("");
                  return "Udharo invoice linked to ledger.";
                })
              }
            >
              Link invoice
            </Button>
          </div>
        </Section>

        <Section title="Record buyer receipt">
          {openAging.length ? (
            <div className="space-y-3">
              <Field label="Open udharo invoice">
                <Select value={rcptOrderId} onChange={(e) => setRcptOrderId(e.target.value)}>
                  <option value="">Choose invoice…</option>
                  {openAging.map((a) => (
                    <option key={a.order_id} value={a.order_id}>
                      Order #{a.order_id} ({a.external_invoice_no ?? "no ref"}) · buyer #{a.buyer_tenant_id}
                    </option>
                  ))}
                </Select>
              </Field>
              <div className="row items-end">
                <Field label="Method">
                  <Select
                    className="w-36"
                    value={rcptMethod}
                    onChange={(e) => setRcptMethod(e.target.value)}
                  >
                    <option value="bank_transfer">bank transfer</option>
                    <option value="connectips">connectips</option>
                    <option value="fonepay">fonepay</option>
                    <option value="cheque">cheque</option>
                    <option value="cash">cash</option>
                  </Select>
                </Field>
                <Field label="Reference">
                  <Input
                    className="w-36"
                    value={rcptRef}
                    onChange={(e) => setRcptRef(e.target.value)}
                    placeholder="TXN-123"
                  />
                </Field>
                <Field label="Amount (NPR)">
                  <Input
                    className="w-32"
                    inputMode="decimal"
                    value={rcptAmount}
                    onChange={(e) => setRcptAmount(e.target.value)}
                    placeholder="5000.00"
                  />
                </Field>
              </div>
              <Button
                variant="primary"
                disabled={busy || !rcptOrderId || !rcptRef.trim() || !rcptAmount.trim()}
                onClick={() =>
                  run(async () => {
                    const target = openAging.find((a) => String(a.order_id) === rcptOrderId);
                    if (!target) throw new Error("select an open invoice");
                    const amountPaisa = paisaToSafeNumber(parseNprToPaisa(rcptAmount));
                    await api("/ledger/receipts", {
                      method: "POST",
                      token,
                      body: {
                        buyer_tenant_id: target.buyer_tenant_id,
                        amount_paisa: amountPaisa,
                        method: rcptMethod,
                        reference: rcptRef.trim(),
                        allocations: [{ order_id: target.order_id, amount_paisa: amountPaisa }],
                      },
                    });
                    setRcptOrderId("");
                    setRcptRef("");
                    setRcptAmount("");
                    return "Buyer receipt posted.";
                  })
                }
              >
                Post receipt
              </Button>
            </div>
          ) : (
            <Empty>No open udharo invoices awaiting payment.</Empty>
          )}
        </Section>
      </div>

      <Section title="Aging buckets">
        <ErrorNote error={aging.error} />
        {aging.data?.length ? (
          <div className="overflow-x-auto">
            <table className="table">
              <thead>
                <tr>
                  <th>Order</th>
                  <th>Buyer</th>
                  <th>Invoice</th>
                  <th>Outstanding</th>
                  <th>Bucket</th>
                </tr>
              </thead>
              <tbody>
                {aging.data.map((row) => (
                  <tr key={`${row.order_id}-${row.buyer_tenant_id}`}>
                    <td className="tabular-nums">#{row.order_id}</td>
                    <td className="tabular-nums">#{row.buyer_tenant_id}</td>
                    <td className="font-mono text-xs">{row.external_invoice_no ?? "—"}</td>
                    <td>
                      <Money paisa={row.outstanding_paisa} />
                    </td>
                    <td>
                      <span
                        className={`badge ${
                          row.bucket === "settled" ? "badge-confirmed" : "badge-draft"
                        }`}
                      >
                        {row.bucket}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty>No open udharo invoices.</Empty>
        )}
      </Section>

      <Section title="Carrier settlements">
        <ErrorNote error={settlements.error} />
        {settlements.data?.length ? (
          <ul className="divide-y divide-rule">
            {settlements.data.map((settlement) => (
              <SettlementRow
                key={settlement.id}
                settlement={settlement}
                token={token}
                onChanged={settlements.reload}
              />
            ))}
          </ul>
        ) : (
          <Empty>No settlement instructions yet.</Empty>
        )}
      </Section>

      <Section title="Journals (immutable, reverse on dispute)">
        <ErrorNote error={journals.error} />
        {journals.data?.length ? (
          <ul className="divide-y divide-rule">
            {journals.data.map((j) => (
              <li key={j.id} className="space-y-1 py-2 text-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span>
                    <span className="font-mono text-xs">J#{j.id}</span>{" "}
                    <span className="badge border-ink/20">{j.entry_type}</span>{" "}
                    <span className="text-ink/80">{j.memo}</span>
                    {j.external_invoice_no ? (
                      <span className="ml-2 font-mono text-xs text-ink/60">
                        {j.external_invoice_no}
                      </span>
                    ) : null}
                  </span>
                  <span className="row">
                    <span className="tabular-nums text-xs text-ink/50">
                      {j.entry_date.slice(0, 10)}
                    </span>
                    {j.entry_type !== "reversal" ? (
                      <Button
                        variant="danger"
                        className="px-2 py-1 text-xs"
                        disabled={busy}
                        onClick={() =>
                          run(async () => {
                            await api(`/ledger/journals/${j.id}/reverse`, {
                              method: "POST",
                              token,
                            });
                            return `Posted reversal for journal #${j.id}.`;
                          })
                        }
                      >
                        Reverse
                      </Button>
                    ) : null}
                  </span>
                </div>
                <div className="flex flex-wrap gap-3 text-xs text-ink/60">
                  {j.lines.map((l) => (
                    <span key={l.id}>
                      acct {l.account_code}: <Money paisa={l.amount} />
                    </span>
                  ))}
                </div>
              </li>
            ))}
          </ul>
        ) : (
          <Empty>No journal entries posted yet.</Empty>
        )}
      </Section>
    </div>
  );
}

function SettlementRow({
  settlement,
  token,
  onChanged,
}: {
  settlement: Settlement;
  token?: string;
  onChanged: () => void;
}) {
  const [bankRef, setBankRef] = useState("");
  const [rail, setRail] = useState(settlement.rail);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function confirm() {
    setBusy(true);
    setError(null);
    try {
      await api(`/settlements/${settlement.id}/confirm`, {
        method: "POST",
        token,
        body: { bank_ref: bankRef, rail },
      });
      onChanged();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="space-y-2 py-3">
      <div className="row text-sm">
        <span className="font-mono text-xs">S#{settlement.id}</span>
        <span className="text-ink/60">load #{settlement.load_id}</span>
        <Money paisa={settlement.amount_paisa} />
        <StateBadge state={settlement.status} />
        <span className="badge">{settlement.rail}</span>
        <span className="tabular-nums text-xs text-ink/50">due {settlement.due_at.slice(0, 16).replace("T", " ")}</span>
        {settlement.bank_ref ? <span className="text-xs text-ink/60">bank {settlement.bank_ref}</span> : null}
      </div>
      {settlement.status === "pending_bank_payout" ? (
        <div className="row items-end">
          <Field label="Bank reference">
            <Input className="w-44" value={bankRef} onChange={(e) => setBankRef(e.target.value)} />
          </Field>
          <Field label="Rail">
            <select className="input w-52" value={rail} onChange={(e) => setRail(e.target.value)}>
              <option value="principal">principal (pilot)</option>
              <option value="bank_tripartite_escrow">bank tripartite escrow</option>
              <option value="nrb_psp">NRB-licensed PSP</option>
            </select>
          </Field>
          <Button variant="primary" disabled={busy || !bankRef.trim()} onClick={confirm}>
            Confirm payout
          </Button>
        </div>
      ) : null}
      <ErrorNote error={error} />
    </li>
  );
}

function WholesalerUdharo({ token }: { token?: string }) {
  const ledger = useApi<MyLedger>(token ? "/ledger/my" : null, token);
  const sites = useApi<Site[]>(token ? "/sites" : null, token);
  const consents = useApi<Consent[]>(token ? "/credit/consents" : null, token);
  const orders = useApi<OrderBrief[]>(token ? "/orders" : null, token);
  const [siteId, setSiteId] = useState<number | null>(null);
  const site = useApi<SiteDetail>(siteId && token ? `/sites/${siteId}` : null, token);
  const [fileConsent, setFileConsent] = useState<number | null>(null);
  const creditFile = useApi<Record<string, unknown>>(
    fileConsent && token ? `/credit/file?consent_id=${fileConsent}` : null,
    token,
  );

  const [siteName, setSiteName] = useState("");
  const [contractor, setContractor] = useState("");
  const [contractorPhone, setContractorPhone] = useState("");
  const [entryMemo, setEntryMemo] = useState("");
  const [entryAmount, setEntryAmount] = useState("");
  const [quoteOrderId, setQuoteOrderId] = useState("");
  const [bankName, setBankName] = useState("");
  const [expires, setExpires] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function act(action: () => Promise<void>, after: () => void, successMsg?: string) {
    setBusy(true);
    setError(null);
    setOk(null);
    try {
      await action();
      if (successMsg) setOk(successMsg);
      after();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-5">
      <div>
        <p className="kicker">Wholesaler</p>
        <h1>Udharo</h1>
        <p className="mt-1 text-sm text-ink/60">
          Your ledger, your contractor site ledgers (invisible to suppliers), and
          bank credit consents.
        </p>
      </div>

      <ErrorNote error={error} />
      {ok ? <Note tone="ok">{ok}</Note> : null}

      <Section
        title="My ledger"
        action={ledger.data ? <Money paisa={ledger.data.balance_paisa} className="text-base font-semibold" /> : null}
      >
        <ErrorNote error={ledger.error} />
        {ledger.data?.lines.length ? (
          <div className="overflow-x-auto">
            <table className="table">
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Account</th>
                  <th>Amount</th>
                  <th>Memo</th>
                  <th>Invoice</th>
                </tr>
              </thead>
              <tbody>
                {ledger.data.lines.map((line) => (
                  <tr key={line.id}>
                    <td className="tabular-nums text-xs">{line.entry_date}</td>
                    <td className="tabular-nums">{line.account_code}</td>
                    <td>
                      <Money paisa={line.amount} />
                    </td>
                    <td className="text-xs">{line.memo}</td>
                    <td className="font-mono text-xs">{line.external_invoice_no ?? "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty>No ledger lines yet.</Empty>
        )}
      </Section>

      <Section title="Contractor site ledgers">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Site name">
            <Input value={siteName} onChange={(e) => setSiteName(e.target.value)} />
          </Field>
          <Field label="Contractor">
            <Input value={contractor} onChange={(e) => setContractor(e.target.value)} />
          </Field>
          <Field label="Contractor phone">
            <Input value={contractorPhone} onChange={(e) => setContractorPhone(e.target.value)} />
          </Field>
          <div className="flex items-end">
            <Button
              disabled={busy || !siteName.trim() || !contractor.trim() || !contractorPhone.trim()}
              onClick={() =>
                act(async () => {
                  await api("/sites", {
                    method: "POST",
                    token,
                    body: {
                      name: siteName,
                      contractor_name: contractor,
                      contractor_phone: contractorPhone,
                    },
                  });
                  setSiteName("");
                  setContractor("");
                  setContractorPhone("");
                }, sites.reload)
              }
            >
              Create site
            </Button>
          </div>
        </div>

        <ErrorNote error={sites.error} />
        {sites.data?.length ? (
          <ul className="mt-3 divide-y divide-rule">
            {sites.data.map((s) => (
              <li key={s.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
                <button
                  type="button"
                  className="text-left hover:underline"
                  onClick={() => setSiteId(s.id === siteId ? null : s.id)}
                >
                  <span className="font-medium">{s.name}</span>
                  <span className="ml-2 text-xs text-ink/50">
                    {s.contractor_name} · {s.contractor_phone}
                  </span>
                </button>
                <Money paisa={s.balance_paisa} />
              </li>
            ))}
          </ul>
        ) : (
          <Empty>No contractor sites yet.</Empty>
        )}

        {siteId ? (
          <div className="mt-3 border-t border-rule pt-3">
            <ErrorNote error={site.error} />
            <div className="row items-end">
              <Field label="Memo">
                <Input className="w-56" value={entryMemo} onChange={(e) => setEntryMemo(e.target.value)} />
              </Field>
              <Field label="Amount (NPR)" hint="Goods positive, payment negative.">
                <Input className="w-36" inputMode="decimal" value={entryAmount} onChange={(e) => setEntryAmount(e.target.value)} />
              </Field>
              <Button
                disabled={busy || !entryMemo.trim() || !entryAmount.trim()}
                onClick={() =>
                  act(async () => {
                    await api(`/sites/${siteId}/entries`, {
                      method: "POST",
                      token,
                      body: {
                        memo: entryMemo,
                        amount_paisa: paisaToSafeNumber(parseNprToPaisa(entryAmount)),
                      },
                    });
                    setEntryMemo("");
                    setEntryAmount("");
                  }, () => {
                    site.reload();
                    sites.reload();
                  })
                }
              >
                Add entry
              </Button>
            </div>
            {site.data?.lines.length ? (
              <ul className="mt-3 space-y-1 text-sm">
                {site.data.lines.map((line) => (
                  <li key={line.id} className="flex justify-between gap-3 border-b border-rule/60 py-1">
                    <span className="text-xs text-ink/50">{line.entry_date.slice(0, 10)}</span>
                    <span className="flex-1">{line.memo}</span>
                    <Money paisa={line.amount_paisa} />
                  </li>
                ))}
              </ul>
            ) : (
              <Empty>No entries for this site.</Empty>
            )}
            <div className="mt-3 flex flex-wrap items-end gap-3 border-t border-rule/60 pt-3">
              <Button
                disabled={busy}
                onClick={() =>
                  act(
                    async () => {
                      await api("/whatsapp/contractor-ledger", {
                        method: "POST",
                        token,
                        body: { site_ledger_id: siteId },
                      });
                    },
                    () => {},
                    "Read-only site ledger sent via WhatsApp.",
                  )
                }
              >
                Send balance (WhatsApp)
              </Button>
              <Field label="Quote order">
                <Select
                  className="w-40"
                  value={quoteOrderId}
                  onChange={(e) => setQuoteOrderId(e.target.value)}
                >
                  <option value="">Choose order…</option>
                  {(orders.data ?? []).map((o) => (
                    <option key={o.id} value={o.id}>
                      Order #{o.id}
                    </option>
                  ))}
                </Select>
              </Field>
              <Button
                disabled={busy || !quoteOrderId}
                onClick={() =>
                  act(
                    async () => {
                      await api("/whatsapp/contractor-quote", {
                        method: "POST",
                        token,
                        body: { order_id: Number(quoteOrderId), site_ledger_id: siteId },
                      });
                    },
                    () => {},
                    "Read-only quotation sent via WhatsApp.",
                  )
                }
              >
                Send quote (WhatsApp)
              </Button>
            </div>
          </div>
        ) : null}
      </Section>

      <Section title="Bank credit consents">
        <div className="grid gap-3 sm:grid-cols-3">
          <Field label="Bank name">
            <Input value={bankName} onChange={(e) => setBankName(e.target.value)} />
          </Field>
          <Field label="Expires at">
            <Input type="datetime-local" value={expires} onChange={(e) => setExpires(e.target.value)} />
          </Field>
          <div className="flex items-end">
            <Button
              disabled={busy || !bankName.trim() || !expires}
              onClick={() =>
                act(async () => {
                  await api("/credit/consents", {
                    method: "POST",
                    token,
                    body: {
                      bank_name: bankName,
                      expires_at: new Date(expires).toISOString(),
                    },
                  });
                  setBankName("");
                  setExpires("");
                }, consents.reload)
              }
            >
              Grant consent
            </Button>
          </div>
        </div>

        <ErrorNote error={consents.error} />
        {consents.data?.length ? (
          <ul className="mt-3 divide-y divide-rule">
            {consents.data.map((consent) => (
              <li key={consent.id} className="flex flex-wrap items-center justify-between gap-2 py-2 text-sm">
                <span>
                  <span className="font-medium">{consent.bank_name}</span>
                  <span className="ml-2 tabular-nums text-xs text-ink/50">
                    expires {consent.expires_at.slice(0, 16).replace("T", " ")}
                  </span>
                  {consent.revoked_at ? (
                    <span className="ml-2 badge badge-cancelled">revoked</span>
                  ) : (
                    <span className="ml-2 badge badge-confirmed">active</span>
                  )}
                </span>
                <span className="row">
                  <Button className="px-2 py-1 text-xs" onClick={() => setFileConsent(consent.id)}>
                    Preview facts file
                  </Button>
                  {!consent.revoked_at ? (
                    <Button
                      variant="danger"
                      className="px-2 py-1 text-xs"
                      disabled={busy}
                      onClick={() =>
                        act(async () => {
                          await api(`/credit/consents/${consent.id}/revoke`, { method: "POST", token });
                        }, consents.reload)
                      }
                    >
                      Revoke
                    </Button>
                  ) : null}
                </span>
              </li>
            ))}
          </ul>
        ) : (
          <Empty>No consents granted.</Empty>
        )}

        {fileConsent ? (
          <div className="mt-3 border-t border-rule pt-3">
            <p className="kicker mb-2">Credit file (facts only, generated on the fly)</p>
            <ErrorNote error={creditFile.error} />
            {creditFile.data ? (
              <pre className="max-h-80 overflow-auto border border-rule bg-paper p-3 text-xs">
                {JSON.stringify(creditFile.data, null, 2)}
              </pre>
            ) : null}
          </div>
        ) : null}
      </Section>
    </div>
  );
}
