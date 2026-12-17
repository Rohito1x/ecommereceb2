"use client";

import { useState } from "react";

import {
  Button,
  Empty,
  ErrorNote,
  Field,
  Input,
  Note,
  Section,
  Select,
} from "@/components/ui";
import { api, download } from "@/lib/api";
import { normalizePhone } from "@/lib/phone";
import { useApi } from "@/lib/useApi";

type DealerTier = { id: number; name: string };
type TierAssignment = { id: number; dealer_phone: string; tier_id: number };
type TenantUser = { id: number; phone: string; full_name: string; role: string };
type DocRow = {
  id: number;
  doc_type: string;
  consignment_id: number | null;
  mime_type: string;
  size_bytes: number;
  created_at: string;
};

export function SupplierSettings({
  token,
  activeSeller,
}: {
  token?: string;
  activeSeller: boolean;
}) {
  const tiers = useApi<DealerTier[]>(token ? "/tenants/me/dealer-tiers" : null, token);
  const assignments = useApi<TierAssignment[]>(
    token ? "/tenants/me/dealer-tier-assignments" : null,
    token,
  );
  const users = useApi<TenantUser[]>(token ? "/tenants/me/users" : null, token);
  const docs = useApi<DocRow[]>(token ? "/documents" : null, token);

  const [tierName, setTierName] = useState("");
  const [dealerPhone, setDealerPhone] = useState("");
  const [tierId, setTierId] = useState("");
  const [staffPhone, setStaffPhone] = useState("");
  const [staffName, setStaffName] = useState("");
  const [contractFile, setContractFile] = useState<File | null>(null);

  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);

  const contractDoc = docs.data?.find((d) => d.doc_type === "seller_contract");
  const tierMap = new Map((tiers.data ?? []).map((t) => [t.id, t.name]));

  async function run(key: string, action: () => Promise<string>, after?: () => void) {
    setBusy(key);
    setError(null);
    setOk(null);
    try {
      setOk(await action());
      after?.();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-5">
      <ErrorNote error={error} />
      {ok ? <Note tone="ok">{ok}</Note> : null}

      <Section title="Dealer tiers & buyer access">
        <p className="mb-3 text-xs text-ink/60">
          Wholesalers only see prices for the tier assigned to their owner phone.
        </p>

        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-3">
            <div className="row items-end">
              <Field label="New tier name" hint="e.g. Gold, Standard">
                <Input
                  className="w-40"
                  value={tierName}
                  onChange={(e) => setTierName(e.target.value)}
                />
              </Field>
              <Button
                variant="primary"
                disabled={busy !== null || !activeSeller || !tierName.trim()}
                onClick={() =>
                  run(
                    "tier",
                    async () => {
                      const created = await api<DealerTier>("/tenants/me/dealer-tiers", {
                        method: "POST",
                        token,
                        body: { name: tierName.trim() },
                      });
                      setTierName("");
                      return `Tier "${created.name}" created.`;
                    },
                    tiers.reload,
                  )
                }
              >
                Add tier
              </Button>
            </div>
            <ErrorNote error={tiers.error} />
            {tiers.data?.length ? (
              <div className="flex flex-wrap gap-1.5">
                {tiers.data.map((t) => (
                  <span key={t.id} className="badge border-ink/20">
                    #{t.id} {t.name}
                  </span>
                ))}
              </div>
            ) : (
              <Empty>No dealer tiers yet.</Empty>
            )}
          </div>

          <div className="space-y-3">
            <div className="row items-end">
              <Field label="Wholesaler phone">
                <Input
                  className="w-36"
                  inputMode="tel"
                  value={dealerPhone}
                  onChange={(e) => setDealerPhone(e.target.value)}
                  placeholder="9802000001"
                />
              </Field>
              <Field label="Tier">
                <Select
                  className="w-36"
                  value={tierId}
                  onChange={(e) => setTierId(e.target.value)}
                >
                  <option value="">Choose…</option>
                  {(tiers.data ?? []).map((t) => (
                    <option key={t.id} value={t.id}>
                      {t.name}
                    </option>
                  ))}
                </Select>
              </Field>
              <Button
                variant="primary"
                disabled={busy !== null || !activeSeller || !dealerPhone.trim() || !tierId}
                onClick={() =>
                  run(
                    "assign",
                    async () => {
                      const out = await api<TierAssignment>("/tenants/me/dealer-tier-assignments", {
                        method: "POST",
                        token,
                        body: {
                          dealer_phone: normalizePhone(dealerPhone),
                          tier_id: Number(tierId),
                        },
                      });
                      setDealerPhone("");
                      return `Assigned ${out.dealer_phone} to ${tierMap.get(out.tier_id) ?? `tier #${out.tier_id}`}.`;
                    },
                    assignments.reload,
                  )
                }
              >
                Assign dealer
              </Button>
            </div>
            <ErrorNote error={assignments.error} />
            {assignments.data?.length ? (
              <ul className="divide-y divide-rule text-xs">
                {assignments.data.map((a) => (
                  <li key={a.id} className="flex justify-between py-1">
                    <span className="font-mono">{a.dealer_phone}</span>
                    <span className="text-ink/70">{tierMap.get(a.tier_id) ?? `#${a.tier_id}`}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <Empty>No dealers assigned yet.</Empty>
            )}
          </div>
        </div>
      </Section>

      <div className="grid gap-5 sm:grid-cols-2">
        <Section title="Signed contract PDF (ECA 2081)">
          <ErrorNote error={docs.error} />
          {contractDoc ? (
            <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
              <span className="text-ink/70">
                Stored on document chain (#{contractDoc.id}, {contractDoc.size_bytes} bytes)
              </span>
              <Button
                disabled={busy !== null}
                onClick={() =>
                  run("dl-contract", async () => {
                    if (!token) throw new Error("missing session");
                    await download(
                      `/documents/${contractDoc.id}/content`,
                      token,
                      `seller_contract_${contractDoc.id}.pdf`,
                    );
                    return "Downloaded signed contract PDF.";
                  })
                }
              >
                Download PDF
              </Button>
            </div>
          ) : (
            <div className="space-y-3">
              <Field label="Contract PDF" hint="Max 10 MB; immutable once stored.">
                <input
                  type="file"
                  accept="application/pdf,.pdf"
                  className="input"
                  onChange={(e) => setContractFile(e.target.files?.[0] ?? null)}
                />
              </Field>
              <Button
                variant="primary"
                disabled={busy !== null || !activeSeller || !contractFile}
                onClick={() =>
                  run(
                    "upload-contract",
                    async () => {
                      if (!contractFile) throw new Error("choose a PDF first");
                      if (contractFile.size > 10 * 1024 * 1024) {
                        throw new Error("PDF exceeds the 10 MB cap");
                      }
                      await api("/tenants/me/contract/document", {
                        method: "POST",
                        raw: await contractFile.arrayBuffer(),
                        contentType: "application/pdf",
                        token,
                      });
                      setContractFile(null);
                      return "Signed contract PDF stored on the immutable document chain.";
                    },
                    docs.reload,
                  )
                }
              >
                Upload contract PDF
              </Button>
            </div>
          )}
        </Section>

        <Section title="Team users">
          <div className="row items-end">
            <Field label="Staff phone">
              <Input
                className="w-36"
                inputMode="tel"
                value={staffPhone}
                onChange={(e) => setStaffPhone(e.target.value)}
                placeholder="9801000002"
              />
            </Field>
            <Field label="Full name">
              <Input
                className="w-40"
                value={staffName}
                onChange={(e) => setStaffName(e.target.value)}
              />
            </Field>
            <Button
              disabled={busy !== null || !staffPhone.trim()}
              onClick={() =>
                run(
                  "staff",
                  async () => {
                    const user = await api<TenantUser>("/tenants/me/users", {
                      method: "POST",
                      token,
                      body: {
                        phone: normalizePhone(staffPhone),
                        full_name: staffName.trim(),
                      },
                    });
                    setStaffPhone("");
                    setStaffName("");
                    return `Added staff user ${user.phone}.`;
                  },
                  users.reload,
                )
              }
            >
              Add staff
            </Button>
          </div>
          <ErrorNote error={users.error} />
          {users.data?.length ? (
            <ul className="mt-3 divide-y divide-rule text-xs">
              {users.data.map((u) => (
                <li key={u.id} className="flex justify-between py-1">
                  <span>
                    <span className="font-mono">{u.phone}</span>
                    {u.full_name ? <span className="ml-2 text-ink/70">{u.full_name}</span> : null}
                  </span>
                  <span className="badge border-ink/20">{u.role}</span>
                </li>
              ))}
            </ul>
          ) : (
            <Empty>No users found.</Empty>
          )}
        </Section>
      </div>
    </div>
  );
}
