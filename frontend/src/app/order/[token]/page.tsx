"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useMemo, useState } from "react";

import { IconCheck, IconTruck } from "@/components/Icons";
import { Money, Qty } from "@/components/Money";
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
import { paisaToSafeNumber, parseNprToPaisa } from "@/lib/money";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

type OrderLine = {
  id: number;
  product_id: number;
  unit: string;
  qty: string;
  price_paisa: number;
  line_total_paisa: number;
};

type Order = {
  id: number;
  state: string;
  supplier_tenant_id: number;
  buyer_tenant_id: number;
  total_paisa: number;
  created_at: string;
  lines: OrderLine[];
};

type Consignment = {
  id: number;
  order_id: number;
  zone_name: string;
  delivery_address: string;
  declared_weight_g: number;
  freight_paisa: number;
  freight_status: string;
  vcts_ack_number: string | null;
  load_id: number | null;
};

type DocRow = {
  id: number;
  doc_type: string;
  consignment_id: number | null;
  mime_type: string;
  size_bytes: number;
  created_at: string;
};

type Cutoff = {
  zone_id: number;
  zone_name: string;
  adjacency_group: string;
  next_cutoff_bs: string;
};

type Supplier = { id: number; name: string };
type ProductBrief = { id: number; sku: string; name: string };
type BuyerCatalogItem = { product_id: number; sku: string; name: string };

export default function OrderDetailPage() {
  const session = useSession();
  const token = session?.token;
  const isAdmin = session?.user.role === "platform_admin";
  const params = useParams<{ token: string }>();
  const order = useApi<Order>(session && !isAdmin ? `/orders/${params.token}` : null, token);
  const consignments = useApi<Consignment[]>(session && !isAdmin ? "/consignments" : null, token);
  const cutoffs = useApi<Cutoff[]>(
    session && session.tenant?.kind === "supplier" ? "/pooling/cutoffs" : null,
    token,
  );
  const suppliers = useApi<Supplier[]>(
    session && session.tenant?.kind === "wholesaler" ? "/suppliers" : null,
    token,
  );
  const sellerProducts = useApi<ProductBrief[]>(
    session && session.tenant?.kind === "supplier" ? "/catalog/products" : null,
    token,
  );

  const data = order.data;
  const isSupplier = data ? data.supplier_tenant_id === session?.tenant?.id : false;

  const buyerCatalog = useApi<BuyerCatalogItem[]>(
    session && !isSupplier && data
      ? `/catalog/buyer?supplier_tenant_id=${data.supplier_tenant_id}`
      : null,
    token,
  );

  const consignment = (consignments.data ?? []).find((c) => String(c.order_id) === params.token);
  const docs = useApi<DocRow[]>(
    session && consignment ? `/documents?consignment_id=${consignment.id}` : null,
    token,
  );

  const [zoneId, setZoneId] = useState("");
  const [deliveryAddress, setDeliveryAddress] = useState("");
  const [weightKg, setWeightKg] = useState("");
  const [freightNpr, setFreightNpr] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const productMap = useMemo(() => {
    const map = new Map<number, { sku: string; name: string }>();
    if (isSupplier) {
      for (const p of sellerProducts.data ?? []) {
        map.set(p.id, { sku: p.sku, name: p.name });
      }
    } else {
      for (const p of buyerCatalog.data ?? []) {
        if (!map.has(p.product_id)) {
          map.set(p.product_id, { sku: p.sku, name: p.name });
        }
      }
    }
    return map;
  }, [isSupplier, sellerProducts.data, buyerCatalog.data]);

  if (!session) return <SignInPrompt />;
  if (isAdmin) return <Note>Platform admins have no order tenant context.</Note>;

  const supplierLabel = data
    ? isSupplier
      ? session.tenant?.name ?? `Supplier #${data.supplier_tenant_id}`
      : (suppliers.data ?? []).find((s) => s.id === data.supplier_tenant_id)?.name ??
        `Supplier #${data.supplier_tenant_id}`
    : "";

  async function act(action: "confirm" | "cancel") {
    setBusy(true);
    setError(null);
    setOk(null);
    try {
      await api(`/orders/${params.token}/${action}`, { method: "POST", token });
      setOk(action === "confirm" ? "Order confirmed." : "Order cancelled.");
      order.reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  }

  async function createConsignment() {
    if (!data) return;
    setBusy(true);
    setError(null);
    setOk(null);
    try {
      await api("/consignments", {
        method: "POST",
        token,
        body: {
          order_id: data.id,
          zone_id: Number(zoneId),
          delivery_address: deliveryAddress,
          declared_weight_kg: weightKg.trim(),
          freight_paisa: paisaToSafeNumber(parseNprToPaisa(freightNpr)),
        },
      });
      setZoneId("");
      setDeliveryAddress("");
      setWeightKg("");
      setFreightNpr("");
      setOk("Consignment created — proceed to Loads to record freight/VCTS and pool.");
      consignments.reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  }

  const stepIndex = !data
    ? 0
    : data.state === "cancelled"
      ? 0
      : data.state === "draft"
        ? 1
        : !consignment
          ? 2
          : !consignment.load_id
            ? 3
            : 4;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="kicker">{isSupplier ? "Seller Order" : "Buyer Order"}</p>
          <h1 className="tabular-nums">Order #{params.token}</h1>
        </div>
        <div className="row">
          <Link href="/orders" className="btn px-3 py-1.5 text-xs no-underline">
            ← All orders
          </Link>
          {isSupplier && consignment ? (
            <Link href="/loads" className="btn btn-primary px-3 py-1.5 text-xs no-underline">
              <IconTruck className="h-4 w-4" />
              <span>Open Loads</span>
            </Link>
          ) : null}
        </div>
      </div>

      <ErrorNote error={order.error ?? error} />
      {ok ? <Note tone="ok">{ok}</Note> : null}

      {data ? (
        <>
          {data.state !== "cancelled" ? (
            <div className="card px-4 py-3">
              <div className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
                {[
                  ["1. Draft Placed", stepIndex >= 1],
                  ["2. Seller Confirmed", stepIndex >= 2],
                  ["3. Consigned", stepIndex >= 3],
                  ["4. Pooled on Load", stepIndex >= 4],
                ].map(([label, reached]) => (
                  <div
                    key={String(label)}
                    className={`rounded border px-2.5 py-2 font-medium ${
                      reached
                        ? "border-ledger/40 bg-ledger/5 text-ledger"
                        : "border-rule bg-paper text-ink/45"
                    }`}
                  >
                    {label}
                  </div>
                ))}
              </div>
            </div>
          ) : null}

          <Section
            title="Order summary"
            action={
              <div className="row">
                <StateBadge state={data.state} />
                {data.state === "draft" && isSupplier ? (
                  <Button variant="primary" disabled={busy} onClick={() => act("confirm")}>
                    <IconCheck className="h-4 w-4" />
                    <span>Confirm order</span>
                  </Button>
                ) : null}
                {data.state === "draft" ? (
                  <Button variant="danger" disabled={busy} onClick={() => act("cancel")}>
                    Cancel
                  </Button>
                ) : null}
              </div>
            }
          >
            <dl className="grid gap-4 text-sm sm:grid-cols-4">
              <div>
                <dt className="kicker">Supplier</dt>
                <dd className="font-medium text-ink">{supplierLabel}</dd>
              </div>
              <div>
                <dt className="kicker">Buyer</dt>
                <dd className="tabular-nums">Tenant #{data.buyer_tenant_id}</dd>
              </div>
              <div>
                <dt className="kicker">Created</dt>
                <dd className="tabular-nums">{data.created_at.slice(0, 16).replace("T", " ")}</dd>
              </div>
              <div>
                <dt className="kicker">Order total</dt>
                <dd>
                  <Money paisa={data.total_paisa} className="text-base font-semibold" />
                </dd>
              </div>
            </dl>
          </Section>

          <Section title={`Order lines (${data.lines.length})`}>
            {data.lines.length ? (
              <div className="overflow-x-auto">
                <table className="table">
                  <thead>
                    <tr>
                      <th>Product</th>
                      <th>Qty</th>
                      <th>Unit</th>
                      <th>Rate</th>
                      <th>Line total</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.lines.map((line) => {
                      const info = productMap.get(line.product_id);
                      return (
                        <tr key={line.id}>
                          <td>
                            {info ? (
                              <div>
                                <span className="font-mono text-xs text-ink/60">{info.sku}</span>{" "}
                                <span className="font-medium">{info.name}</span>
                              </div>
                            ) : (
                              <span className="tabular-nums">#{line.product_id}</span>
                            )}
                          </td>
                          <td>
                            <Qty qty={line.qty} />
                          </td>
                          <td>
                            <span className="badge border-rule bg-paper text-ink/75">
                              {line.unit}
                            </span>
                          </td>
                          <td>
                            <Money paisa={line.price_paisa} />
                          </td>
                          <td>
                            <Money paisa={line.line_total_paisa} className="font-semibold" />
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            ) : (
              <Empty>No lines.</Empty>
            )}
          </Section>

          {isSupplier && data.state === "confirmed" && !consignment ? (
            <Section title="Next step: Create consignment for LTL dispatch">
              <p className="mb-3 text-xs text-ink/60">
                Assign the Kathmandu drop zone, human-measured weight, and freight quote to move
                this confirmed sell order into the pooling queue.
              </p>
              <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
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
                <Field label="Declared weight (kg)">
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
              <div className="mt-3 row">
                <Button
                  variant="primary"
                  disabled={
                    busy ||
                    !zoneId ||
                    !deliveryAddress.trim() ||
                    !weightKg.trim() ||
                    !freightNpr.trim()
                  }
                  onClick={createConsignment}
                >
                  <IconTruck className="h-4 w-4" />
                  <span>{busy ? "Creating…" : "Create consignment"}</span>
                </Button>
                <Link href="/udharo" className="btn text-xs no-underline">
                  Link Udharo invoice →
                </Link>
              </div>
            </Section>
          ) : null}

          {consignment ? (
            <Section
              title={`Consignment C#${consignment.id}`}
              action={
                consignment.load_id ? (
                  <span className="badge badge-confirmed">Load #{consignment.load_id}</span>
                ) : (
                  <span className="badge badge-draft">Awaiting load assembly</span>
                )
              }
            >
              <div className="space-y-3 text-sm">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium">{consignment.zone_name}</span>
                  <span className="text-ink/60">· {consignment.delivery_address}</span>
                  <span className="tabular-nums text-xs text-ink/60">
                    ({consignment.declared_weight_g} g)
                  </span>
                  <Money paisa={consignment.freight_paisa} className="font-semibold" />
                  <Stamp
                    ok={consignment.freight_status === "funds_cleared"}
                    label={consignment.freight_status}
                  />
                  <Stamp
                    ok={Boolean(consignment.vcts_ack_number)}
                    label={
                      consignment.vcts_ack_number
                        ? `vcts ${consignment.vcts_ack_number}`
                        : "vcts"
                    }
                  />
                </div>
                {docs.data?.length ? (
                  <div className="flex flex-wrap gap-2">
                    {docs.data.map((d) => (
                      <Button
                        key={d.id}
                        className="px-2.5 py-1 text-xs"
                        disabled={busy}
                        onClick={async () => {
                          if (!token) return;
                          setBusy(true);
                          setError(null);
                          try {
                            await download(
                              `/documents/${d.id}/content`,
                              token,
                              `${d.doc_type}_c${consignment.id}_${d.id}.${
                                d.mime_type.split("/")[1] ?? "bin"
                              }`,
                            );
                          } catch (cause) {
                            setError(cause instanceof Error ? cause.message : String(cause));
                          } finally {
                            setBusy(false);
                          }
                        }}
                      >
                        Download {d.doc_type} (#{d.id})
                      </Button>
                    ))}
                  </div>
                ) : (
                  <Empty>No compliance documents stored for this consignment yet.</Empty>
                )}
              </div>
            </Section>
          ) : null}
        </>
      ) : null}
    </div>
  );
}
