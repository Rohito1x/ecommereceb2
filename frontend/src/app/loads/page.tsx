"use client";

import Link from "next/link";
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
  Stamp,
  StateBadge,
} from "@/components/ui";
import { api, download } from "@/lib/api";
import { parseNprToPaisa, paisaToSafeNumber } from "@/lib/money";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

type Consignment = {
  id: number;
  order_id: number;
  tenant_id: number;
  buyer_tenant_id: number;
  zone_id: number;
  zone_name: string;
  delivery_address: string;
  declared_weight_g: number;
  freight_paisa: number;
  freight_status: string;
  payment_method: string | null;
  payment_ref: string | null;
  vcts_ack_number: string | null;
  load_id: number | null;
  created_at: string;
};

type LoadConsignment = {
  id: number;
  order_id: number;
  zone_name: string;
  freight_status: string;
  vcts_acked: boolean;
};

type Load = {
  id: number;
  state: string;
  carrier_name: string;
  carrier_phone: string;
  vehicle_no: string | null;
  carrier_cost_paisa: number;
  capacity_kg: number;
  mini_truck_split: boolean;
  insurance_number: string | null;
  insurance_declared_value_paisa: number | null;
  cutoff_at: string | null;
  cutoff_bs: string | null;
  sealed_at: string | null;
  departed_at: string | null;
  pod_submitted_at: string | null;
  created_at: string;
  consignments: LoadConsignment[];
};

type Cutoff = {
  zone_id: number;
  zone_name: string;
  adjacency_group: string;
  next_cutoff_utc: string;
  next_cutoff_bs: string;
};

type Checkpost = {
  id: number;
  name: string;
  note: string;
  pinged_at: string;
  pinged_at_bs: string;
};

type OrderBrief = {
  id: number;
  state: string;
  buyer_tenant_id: number;
  total_paisa: number;
};

type DocRow = {
  id: number;
  doc_type: string;
  consignment_id: number | null;
  mime_type: string;
  size_bytes: number;
  created_at: string;
};

export default function LoadsPage() {
  const session = useSession();
  const token = session?.token;
  if (!session) return <SignInPrompt />;
  if (session.tenant?.kind !== "supplier") {
    return <Note>Loads and pooling are supplier-only. A wholesaler tracks freight status under Orders.</Note>;
  }
  return <SupplierLoads token={token} />;
}

function SupplierLoads({ token }: { token?: string }) {
  const consignments = useApi<Consignment[]>(token ? "/consignments" : null, token);
  const loads = useApi<Load[]>(token ? "/loads" : null, token);
  const cutoffs = useApi<Cutoff[]>(token ? "/pooling/cutoffs" : null, token);
  const orders = useApi<OrderBrief[]>(token ? "/orders" : null, token);
  const docs = useApi<DocRow[]>(token ? "/documents" : null, token);

  const [orderId, setOrderId] = useState("");
  const [zoneId, setZoneId] = useState("");
  const [deliveryAddress, setDeliveryAddress] = useState("");
  const [weightKg, setWeightKg] = useState("");
  const [freightNpr, setFreightNpr] = useState("");
  const [consignError, setConsignError] = useState<string | null>(null);
  const [consignBusy, setConsignBusy] = useState(false);

  const [ids, setIds] = useState("");
  const [carrierName, setCarrierName] = useState("");
  const [carrierPhone, setCarrierPhone] = useState("");
  const [vehicleNo, setVehicleNo] = useState("");
  const [cost, setCost] = useState("");
  const [capacity, setCapacity] = useState("10000");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const consignedOrderIds = new Set((consignments.data ?? []).map((c) => c.order_id));
  const readyOrders = (orders.data ?? []).filter(
    (o) => o.state === "confirmed" && !consignedOrderIds.has(o.id),
  );

  function refresh() {
    consignments.reload();
    loads.reload();
    orders.reload();
    docs.reload();
  }

  async function createConsignment() {
    setConsignBusy(true);
    setConsignError(null);
    try {
      await api("/consignments", {
        method: "POST",
        token,
        body: {
          order_id: Number(orderId),
          zone_id: Number(zoneId),
          delivery_address: deliveryAddress,
          declared_weight_kg: weightKg.trim(),
          freight_paisa: paisaToSafeNumber(parseNprToPaisa(freightNpr)),
        },
      });
      setOrderId("");
      setDeliveryAddress("");
      setWeightKg("");
      setFreightNpr("");
      refresh();
    } catch (cause) {
      setConsignError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setConsignBusy(false);
    }
  }

  async function assemble() {
    setBusy(true);
    setError(null);
    try {
      const consignmentIds = ids
        .split(/[\s,]+/)
        .filter(Boolean)
        .map(Number);
      await api("/loads", {
        method: "POST",
        token,
        body: {
          consignment_ids: consignmentIds,
          carrier_name: carrierName,
          carrier_phone: carrierPhone,
          vehicle_no: vehicleNo,
          carrier_cost_paisa: paisaToSafeNumber(parseNprToPaisa(cost)),
          capacity_kg: Number(capacity),
        },
      });
      setIds("");
      setCost("");
      refresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-5">
      <div>
        <p className="kicker">Supplier</p>
        <h1>Loads</h1>
        <p className="mt-1 text-sm text-ink/60">
          Zone LTL pooling. Seal stays blocked until insurance (Civil Code 2074 s606),
          VCTS on every consignment and cleared prepaid freight are all in.
        </p>
      </div>

      <Section title="Weekly cutoffs">
        <ErrorNote error={cutoffs.error} />
        {cutoffs.data?.length ? (
          <div className="overflow-x-auto">
            <table className="table">
              <thead>
                <tr>
                  <th>Zone</th>
                  <th>Group</th>
                  <th>Next cutoff (BS)</th>
                  <th>UTC</th>
                </tr>
              </thead>
              <tbody>
                {cutoffs.data.map((cutoff) => (
                  <tr key={cutoff.zone_id}>
                    <td>{cutoff.zone_name}</td>
                    <td>{cutoff.adjacency_group}</td>
                    <td className="tabular-nums">{cutoff.next_cutoff_bs}</td>
                    <td className="tabular-nums text-xs text-ink/60">
                      {cutoff.next_cutoff_utc.slice(0, 16).replace("T", " ")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty>No zones configured.</Empty>
        )}
      </Section>

      <Section title="Create consignment">
        {readyOrders.length ? (
          <div className="space-y-3">
            <div className="grid gap-3 sm:grid-cols-3">
              <Field label="Confirmed order">
                <Select value={orderId} onChange={(e) => setOrderId(e.target.value)}>
                  <option value="">Choose order…</option>
                  {readyOrders.map((o) => (
                    <option key={o.id} value={o.id}>
                      Order #{o.id} (buyer #{o.buyer_tenant_id})
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Drop zone">
                <Select value={zoneId} onChange={(e) => setZoneId(e.target.value)}>
                  <option value="">Choose zone…</option>
                  {(cutoffs.data ?? []).map((z) => (
                    <option key={z.zone_id} value={z.zone_id}>
                      {z.zone_name} ({z.adjacency_group})
                    </option>
                  ))}
                </Select>
              </Field>
              <Field label="Delivery address">
                <Input
                  value={deliveryAddress}
                  onChange={(e) => setDeliveryAddress(e.target.value)}
                  placeholder="Teku Rd, Kathmandu"
                />
              </Field>
              <Field label="Declared weight (kg)" hint="Human-entered, e.g. 450 or 12.5">
                <Input
                  inputMode="decimal"
                  value={weightKg}
                  onChange={(e) => setWeightKg(e.target.value)}
                  placeholder="450"
                />
              </Field>
              <Field label="Freight quote (NPR)">
                <Input
                  inputMode="decimal"
                  value={freightNpr}
                  onChange={(e) => setFreightNpr(e.target.value)}
                  placeholder="3500.00"
                />
              </Field>
            </div>
            <ErrorNote error={consignError} />
            <Button
              variant="primary"
              disabled={
                consignBusy ||
                !orderId ||
                !zoneId ||
                !deliveryAddress.trim() ||
                !weightKg.trim() ||
                !freightNpr.trim()
              }
              onClick={createConsignment}
            >
              {consignBusy ? "Creating…" : "Create consignment"}
            </Button>
          </div>
        ) : (
          <Empty>No confirmed orders waiting to be consigned.</Empty>
        )}
      </Section>

      <Section title={`Consignments (${consignments.data?.length ?? 0})`}>
        <ErrorNote error={consignments.error} />
        {consignments.data?.length ? (
          <ul className="divide-y divide-rule">
            {consignments.data.map((c) => (
              <ConsignmentRow
                key={c.id}
                consignment={c}
                docs={(docs.data ?? []).filter((d) => d.consignment_id === c.id)}
                token={token}
                onChanged={refresh}
              />
            ))}
          </ul>
        ) : (
          <Empty>No consignments yet. Create one from a confirmed order above.</Empty>
        )}
      </Section>

      <Section title="Assemble a load">
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Consignment ids" hint="Comma separated, all yours and unassigned.">
            <Input value={ids} onChange={(e) => setIds(e.target.value)} placeholder="1,2,3" />
          </Field>
          <Field label="Carrier name">
            <Input value={carrierName} onChange={(e) => setCarrierName(e.target.value)} />
          </Field>
          <Field label="Carrier phone">
            <Input value={carrierPhone} onChange={(e) => setCarrierPhone(e.target.value)} />
          </Field>
          <Field label="Vehicle no">
            <Input value={vehicleNo} onChange={(e) => setVehicleNo(e.target.value)} placeholder="NA 1 Kha 1234" />
          </Field>
          <Field label="Carrier cost (NPR)" hint="Human-entered, exact to paisa.">
            <Input inputMode="decimal" value={cost} onChange={(e) => setCost(e.target.value)} placeholder="12000.50" />
          </Field>
          <Field label="Capacity (kg)">
            <Input inputMode="numeric" value={capacity} onChange={(e) => setCapacity(e.target.value)} />
          </Field>
        </div>
        <div className="mt-3">
          <ErrorNote error={error} />
          <Button variant="primary" disabled={busy || !ids.trim()} onClick={assemble}>
            {busy ? "Assembling…" : "Assemble load"}
          </Button>
        </div>
      </Section>

      <Section title={`Loads (${loads.data?.length ?? 0})`}>
        <ErrorNote error={loads.error} />
        {loads.data?.length ? (
          <div className="space-y-4">
            {loads.data.map((load) => (
              <LoadCard key={load.id} load={load} token={token} onChanged={loads.reload} />
            ))}
          </div>
        ) : (
          <Empty>No loads assembled yet.</Empty>
        )}
      </Section>
    </div>
  );
}

function ConsignmentRow({
  consignment: c,
  docs,
  token,
  onChanged,
}: {
  consignment: Consignment;
  docs: DocRow[];
  token?: string;
  onChanged: () => void;
}) {
  const [method, setMethod] = useState("connectips");
  const [reference, setReference] = useState("");
  const [ack, setAck] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const hasBilty = docs.some((d) => d.doc_type === "bilty");

  async function post(path: string, body: unknown = {}) {
    setBusy(true);
    setError(null);
    try {
      await api(path, { method: "POST", token, body });
      onChanged();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  }

  async function grab(path: string, fallbackName: string) {
    if (!token) return;
    setBusy(true);
    setError(null);
    try {
      await download(path, token, fallbackName);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <li className="space-y-2 py-3">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span className="font-mono text-xs">C#{c.id}</span>
        <span className="text-ink/60">order #{c.order_id}</span>
        <span>{c.zone_name}</span>
        <span className="tabular-nums text-ink/60">{c.declared_weight_g} g</span>
        <Money paisa={c.freight_paisa} />
        <Stamp ok={c.freight_status === "funds_cleared"} label={c.freight_status} />
        <Stamp ok={Boolean(c.vcts_ack_number)} label={c.vcts_ack_number ? `vcts ${c.vcts_ack_number}` : "vcts"} />
        {c.load_id ? <span className="badge badge-confirmed">load #{c.load_id}</span> : null}
      </div>
      <p className="text-xs text-ink/50">{c.delivery_address}</p>

      <div className="row">
        {!c.vcts_ack_number ? (
          <div className="row">
            <Input
              className="w-36"
              value={ack}
              onChange={(e) => setAck(e.target.value)}
              placeholder="VCTS ack no."
            />
            <Button
              className="px-2 py-1 text-xs"
              disabled={busy || !ack.trim()}
              onClick={() => post(`/consignments/${c.id}/vcts-ack`, { acknowledgement_number: ack })}
            >
              Ack VCTS
            </Button>
          </div>
        ) : null}

        {c.freight_status === "awaiting_payment" ? (
          <div className="row">
            <select className="input w-32" value={method} onChange={(e) => setMethod(e.target.value)}>
              <option value="connectips">connectips</option>
              <option value="fonepay">fonepay</option>
              <option value="bank_transfer">bank transfer</option>
              <option value="cheque">cheque</option>
            </select>
            <Input
              className="w-40"
              value={reference}
              onChange={(e) => setReference(e.target.value)}
              placeholder="bank/PSP ref"
            />
            <Button
              className="px-2 py-1 text-xs"
              disabled={busy || !reference.trim()}
              onClick={() =>
                post(`/consignments/${c.id}/freight/payment`, { method, reference })
              }
            >
              Record payment
            </Button>
          </div>
        ) : null}

        {c.freight_status === "cheque_received" ? (
          <Button
            className="px-2 py-1 text-xs"
            disabled={busy}
            onClick={() => post(`/consignments/${c.id}/freight/clear`, {})}
          >
            Cheque cleared
          </Button>
        ) : null}

        {c.load_id && !hasBilty ? (
          <Button
            className="px-2 py-1 text-xs"
            disabled={busy}
            onClick={() => post(`/consignments/${c.id}/bilty`, {})}
          >
            Generate Bilty PDF
          </Button>
        ) : null}

        {docs.map((d) => (
          <Button
            key={d.id}
            className="px-2 py-1 text-xs"
            disabled={busy}
            onClick={() =>
              grab(
                `/documents/${d.id}/content`,
                `${d.doc_type}_c${c.id}_${d.id}.${d.mime_type.split("/")[1] ?? "bin"}`,
              )
            }
          >
            Download {d.doc_type} (#{d.id})
          </Button>
        ))}
      </div>
      <ErrorNote error={error} />
    </li>
  );
}

function LoadCard({
  load,
  token,
  onChanged,
}: {
  load: Load;
  token?: string;
  onChanged: () => void;
}) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [insNo, setInsNo] = useState("");
  const [insValue, setInsValue] = useState("");
  const [receivedBy, setReceivedBy] = useState("");
  const [photoCount, setPhotoCount] = useState("1");
  const [podNotes, setPodNotes] = useState("");
  const [showCheckposts, setShowCheckposts] = useState(false);

  const vctsOk = load.consignments.every((c) => c.vcts_acked);
  const freightOk = load.consignments.every((c) => c.freight_status === "funds_cleared");
  const insuranceOk = Boolean(load.insurance_number);

  async function post(path: string, body: unknown = {}) {
    setBusy(true);
    setError(null);
    try {
      await api(path, { method: "POST", token, body });
      onChanged();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  }

  async function grabVcts(format: "json" | "csv") {
    if (!token) return;
    setBusy(true);
    setError(null);
    try {
      await download(`/loads/${load.id}/vcts-manifest?format=${format}`, token, `vcts_load_${load.id}.${format}`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <article className="border border-rule">
      <header className="flex flex-wrap items-center gap-2 border-b border-rule px-3 py-2">
        <span className="font-mono text-xs">L#{load.id}</span>
        <StateBadge state={load.state} />
        <span className="text-sm">{load.carrier_name}</span>
        <span className="text-xs text-ink/50">{load.carrier_phone}</span>
        {load.vehicle_no ? <span className="badge">{load.vehicle_no}</span> : null}
        {load.cutoff_bs ? <span className="text-xs text-ink/50">cutoff {load.cutoff_bs}</span> : null}
        {load.mini_truck_split ? <span className="badge badge-cancelled">mini-truck split</span> : null}
      </header>

      <div className="space-y-3 px-3 py-3">
        <div className="flex flex-wrap gap-2">
          <Stamp ok={insuranceOk} label={insuranceOk ? `insurance ${load.insurance_number}` : "insurance s606"} />
          <Stamp ok={vctsOk} label="VCTS all" />
          <Stamp ok={freightOk} label="freight cleared" />
        </div>

        {load.insurance_declared_value_paisa ? (
          <p className="text-xs text-ink/60">
            Declared value <Money paisa={load.insurance_declared_value_paisa} />
          </p>
        ) : null}

        <div className="overflow-x-auto">
          <table className="table">
            <thead>
              <tr>
                <th>Consignment</th>
                <th>Order</th>
                <th>Zone</th>
                <th>Freight</th>
                <th>VCTS</th>
              </tr>
            </thead>
            <tbody>
              {load.consignments.map((c) => (
                <tr key={c.id}>
                  <td className="tabular-nums">C#{c.id}</td>
                  <td className="tabular-nums">{c.order_id}</td>
                  <td>{c.zone_name}</td>
                  <td>{c.freight_status}</td>
                  <td>{c.vcts_acked ? "acked" : "missing"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        {load.state === "assembled" && !insuranceOk ? (
          <div className="row items-end">
            <Field label="Insurance certificate">
              <Input className="w-40" value={insNo} onChange={(e) => setInsNo(e.target.value)} />
            </Field>
            <Field label="Declared value (NPR)">
              <Input className="w-36" inputMode="decimal" value={insValue} onChange={(e) => setInsValue(e.target.value)} />
            </Field>
            <Button
              disabled={busy || !insNo.trim() || !insValue.trim()}
              onClick={() =>
                post(`/loads/${load.id}/insurance`, {
                  certificate_number: insNo,
                  declared_value_paisa: paisaToSafeNumber(parseNprToPaisa(insValue)),
                })
              }
            >
              Record insurance
            </Button>
          </div>
        ) : null}

        <div className="row">
          {load.state === "assembled" ? (
            <>
              <Button variant="primary" disabled={busy} onClick={() => post(`/loads/${load.id}/seal`)}>
                Seal load
              </Button>
              <Button variant="danger" disabled={busy} onClick={() => post(`/loads/${load.id}/cancel`)}>
                Cancel
              </Button>
            </>
          ) : null}
          {load.state === "sealed" ? (
            <Button variant="primary" disabled={busy} onClick={() => post(`/loads/${load.id}/depart`)}>
              Depart
            </Button>
          ) : null}
          {load.state === "in_transit" ? (
            <div className="row items-end">
              <Field label="Received by">
                <Input className="w-40" value={receivedBy} onChange={(e) => setReceivedBy(e.target.value)} />
              </Field>
              <Field label="Photo count">
                <Input className="w-20" inputMode="numeric" value={photoCount} onChange={(e) => setPhotoCount(e.target.value)} />
              </Field>
              <Field label="Notes">
                <Input className="w-48" value={podNotes} onChange={(e) => setPodNotes(e.target.value)} />
              </Field>
              <Button
                disabled={busy || !receivedBy.trim()}
                onClick={() =>
                  post(`/loads/${load.id}/pod`, {
                    received_by: receivedBy,
                    photo_count: Number(photoCount),
                    notes: podNotes,
                  })
                }
              >
                Submit POD
              </Button>
            </div>
          ) : null}
          {load.state === "delivered_pending_verification" ? (
            <Link href={`/pod/${load.id}`} className="link text-sm">
              Verify POD (photo + OTP) →
            </Link>
          ) : null}
          <Button onClick={() => setShowCheckposts((v) => !v)}>
            {showCheckposts ? "Hide check-posts" : "Check-posts"}
          </Button>
          <Button disabled={busy} onClick={() => grabVcts("csv")}>
            VCTS CSV
          </Button>
          <Button disabled={busy} onClick={() => grabVcts("json")}>
            VCTS JSON
          </Button>
        </div>

        {showCheckposts ? <Checkposts loadId={load.id} token={token} /> : null}
        <ErrorNote error={error} />
      </div>
    </article>
  );
}

function Checkposts({ loadId, token }: { loadId: number; token?: string }) {
  const posts = useApi<Checkpost[]>(`/loads/${loadId}/checkposts`, token);
  const [name, setName] = useState("");
  const [note, setNote] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function ping() {
    setBusy(true);
    setError(null);
    try {
      await api(`/loads/${loadId}/checkpost`, {
        method: "POST",
        token,
        body: { name, note },
      });
      setName("");
      setNote("");
      posts.reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="border-t border-rule pt-3">
      <div className="row items-end">
        <Field label="Check-post">
          <Input className="w-40" value={name} onChange={(e) => setName(e.target.value)} placeholder="Mugling" />
        </Field>
        <Field label="Note">
          <Input className="w-48" value={note} onChange={(e) => setNote(e.target.value)} />
        </Field>
        <Button disabled={busy || !name.trim()} onClick={ping}>
          Ping
        </Button>
      </div>
      <ErrorNote error={error ?? posts.error} />
      {posts.data?.length ? (
        <ul className="mt-2 space-y-1 text-xs text-ink/60">
          {posts.data.map((post) => (
            <li key={post.id} className="tabular-nums">
              {post.pinged_at_bs} · {post.name}
              {post.note ? ` · ${post.note}` : ""}
            </li>
          ))}
        </ul>
      ) : (
        <Empty>No check-post pings yet.</Empty>
      )}
    </div>
  );
}
