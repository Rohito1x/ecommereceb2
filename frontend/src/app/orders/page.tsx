"use client";

import Link from "next/link";
import { useMemo, useState } from "react";

import { IconCart, IconCheck, IconSearch, IconTruck } from "@/components/Icons";
import { Money } from "@/components/Money";
import {
  Button,
  Empty,
  ErrorNote,
  Input,
  Note,
  Section,
  SignInPrompt,
  StateBadge,
} from "@/components/ui";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

type Order = {
  id: number;
  state: string;
  supplier_tenant_id: number;
  buyer_tenant_id: number;
  total_paisa: number;
  created_at: string;
  lines: { id: number }[];
};

type Draft = {
  id: number;
  status: string;
  caption: string | null;
  photo_key: string | null;
  created_at: string;
};

type Supplier = { id: number; name: string };
type ConsignmentBrief = { id: number; order_id: number; load_id: number | null };

const STATE_FILTERS = ["all", "draft", "confirmed", "cancelled"] as const;

export default function OrdersPage() {
  const session = useSession();
  const token = session?.token;
  const kind = session?.tenant?.kind;
  const isSupplier = kind === "supplier";
  const isWholesaler = kind === "wholesaler";
  const isAdmin = session?.user.role === "platform_admin";

  const orders = useApi<Order[]>(token && !isAdmin ? "/orders" : null, token);
  const drafts = useApi<Draft[]>(token && isWholesaler ? "/drafts" : null, token);
  const suppliers = useApi<Supplier[]>(token && isWholesaler ? "/suppliers" : null, token);
  const consignments = useApi<ConsignmentBrief[]>(token && !isAdmin ? "/consignments" : null, token);

  const [stateFilter, setStateFilter] = useState<(typeof STATE_FILTERS)[number]>("all");
  const [query, setQuery] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [ok, setOk] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);

  const supplierNames = useMemo(
    () => new Map((suppliers.data ?? []).map((s) => [s.id, s.name])),
    [suppliers.data],
  );

  const consignmentByOrder = useMemo(
    () => new Map((consignments.data ?? []).map((c) => [c.order_id, c])),
    [consignments.data],
  );

  const counts = useMemo(() => {
    const all = orders.data ?? [];
    return {
      all: all.length,
      draft: all.filter((o) => o.state === "draft").length,
      confirmed: all.filter((o) => o.state === "confirmed").length,
      cancelled: all.filter((o) => o.state === "cancelled").length,
    };
  }, [orders.data]);

  const filteredOrders = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (orders.data ?? []).filter((o) => {
      if (stateFilter !== "all" && o.state !== stateFilter) return false;
      if (!q) return true;
      const supName = (supplierNames.get(o.supplier_tenant_id) ?? "").toLowerCase();
      return (
        String(o.id).includes(q) ||
        String(o.buyer_tenant_id).includes(q) ||
        String(o.supplier_tenant_id).includes(q) ||
        supName.includes(q)
      );
    });
  }, [orders.data, stateFilter, query, supplierNames]);

  if (!session) return <SignInPrompt />;
  if (isAdmin) return <Note>Platform admins have no order tenant context.</Note>;

  async function act(key: string, path: string, successMsg: string, after: () => void) {
    setBusy(key);
    setError(null);
    setOk(null);
    try {
      await api(path, { method: "POST", token });
      setOk(successMsg);
      after();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="kicker">{isSupplier ? "Seller · Incoming Orders" : "Buyer · My Orders"}</p>
          <h1>Orders</h1>
          <p className="mt-1 text-sm text-ink/60">
            {isSupplier
              ? "Confirm incoming wholesale orders and move them to consignment & LTL pooling."
              : "Track your wholesale buy orders, inspect consignment status, and review WhatsApp drafts."}
          </p>
        </div>
        <div className="row">
          {isWholesaler ? (
            <Link href="/catalogue" className="btn btn-primary no-underline">
              <IconCart className="h-4 w-4" />
              <span>New Buy Order</span>
            </Link>
          ) : isSupplier ? (
            <Link href="/loads" className="btn btn-primary no-underline">
              <IconTruck className="h-4 w-4" />
              <span>Pool &amp; Dispatch Loads</span>
            </Link>
          ) : null}
        </div>
      </div>

      <ErrorNote error={error} />
      {ok ? <Note tone="ok">{ok}</Note> : null}

      <Section title={`Orders (${filteredOrders.length})`}>
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div className="flex flex-wrap gap-1.5">
            {STATE_FILTERS.map((st) => (
              <button
                key={st}
                type="button"
                className={`pill ${stateFilter === st ? "pill-active" : ""}`}
                onClick={() => setStateFilter(st)}
              >
                <span className="capitalize">{st}</span>
                <span className="tabular-nums opacity-75">({counts[st]})</span>
              </button>
            ))}
          </div>
          <div className="relative w-full sm:w-64">
            <IconSearch className="pointer-events-none absolute top-2.5 left-2.5 h-4 w-4 text-ink/40" />
            <Input
              className="pl-8"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search order # or counterparty…"
            />
          </div>
        </div>

        <ErrorNote error={orders.error} />
        {filteredOrders.length ? (
          <div className="overflow-x-auto">
            <table className="table">
              <thead>
                <tr>
                  <th>#</th>
                  <th>State</th>
                  <th>{isSupplier ? "Buyer" : "Supplier"}</th>
                  <th>Lines</th>
                  <th>Total</th>
                  <th>Dispatch</th>
                  <th>Created</th>
                  <th />
                </tr>
              </thead>
              <tbody>
                {filteredOrders.map((order) => {
                  const mine =
                    session.tenant?.id === order.supplier_tenant_id ? "supplier" : "buyer";
                  const cons = consignmentByOrder.get(order.id);
                  return (
                    <tr key={order.id}>
                      <td className="font-mono tabular-nums font-semibold">#{order.id}</td>
                      <td>
                        <StateBadge state={order.state} />
                      </td>
                      <td className="text-xs text-ink/75">
                        {mine === "supplier"
                          ? `Buyer #${order.buyer_tenant_id}`
                          : supplierNames.get(order.supplier_tenant_id) ??
                            `Supplier #${order.supplier_tenant_id}`}
                      </td>
                      <td className="tabular-nums text-xs text-ink/60">
                        {order.lines?.length ?? 0}
                      </td>
                      <td>
                        <Money paisa={order.total_paisa} className="font-semibold" />
                      </td>
                      <td className="text-xs">
                        {cons ? (
                          <span className="badge badge-confirmed">
                            C#{cons.id}
                            {cons.load_id ? ` · L#${cons.load_id}` : ""}
                          </span>
                        ) : order.state === "confirmed" ? (
                          <span className="badge badge-draft">Awaiting consignment</span>
                        ) : (
                          <span className="text-ink/40">—</span>
                        )}
                      </td>
                      <td className="tabular-nums text-xs text-ink/60">
                        {order.created_at.slice(0, 16).replace("T", " ")}
                      </td>
                      <td>
                        <div className="row justify-end">
                          {order.state === "draft" && mine === "supplier" ? (
                            <Button
                              variant="primary"
                              className="px-2.5 py-1 text-xs"
                              disabled={busy !== null}
                              onClick={() =>
                                act(
                                  `c${order.id}`,
                                  `/orders/${order.id}/confirm`,
                                  `Order #${order.id} confirmed.`,
                                  orders.reload,
                                )
                              }
                            >
                              <IconCheck className="h-3.5 w-3.5" />
                              <span>Confirm</span>
                            </Button>
                          ) : null}
                          {order.state === "draft" ? (
                            <Button
                              variant="danger"
                              className="px-2 py-1 text-xs"
                              disabled={busy !== null}
                              onClick={() =>
                                act(
                                  `x${order.id}`,
                                  `/orders/${order.id}/cancel`,
                                  `Order #${order.id} cancelled.`,
                                  orders.reload,
                                )
                              }
                            >
                              Cancel
                            </Button>
                          ) : null}
                          <Link href={`/order/${order.id}`} className="btn px-2.5 py-1 text-xs no-underline">
                            {mine === "supplier" && order.state === "confirmed" && !cons
                              ? "Consign →"
                              : "Open →"}
                          </Link>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty>
            {orders.data?.length
              ? "No orders match your filter."
              : "No orders visible to your tenant yet."}
          </Empty>
        )}
      </Section>

      {isWholesaler ? (
        <Section
          title={`WhatsApp photo drafts (${drafts.data?.length ?? 0})`}
          action={
            <Link href="/catalogue" className="link text-xs">
              Enter real order in Buy Stock →
            </Link>
          }
        >
          <p className="mb-3 text-xs text-ink/60">
            Intake only. A human confirms or discards; the real order is typed in the catalogue.
          </p>
          <ErrorNote error={drafts.error} />
          {drafts.data?.length ? (
            <ul className="divide-y divide-rule">
              {drafts.data.map((draft) => (
                <li key={draft.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                  <div className="min-w-0">
                    <p className="text-sm font-medium">
                      #{draft.id} · {draft.caption || "(no caption)"}
                    </p>
                    <p className="truncate text-xs text-ink/50">
                      {draft.created_at.slice(0, 16).replace("T", " ")} · {draft.photo_key ?? "no photo"}
                    </p>
                  </div>
                  <div className="row">
                    <Button
                      variant="primary"
                      className="px-2.5 py-1 text-xs"
                      disabled={busy !== null}
                      onClick={() =>
                        act(
                          `dc${draft.id}`,
                          `/drafts/${draft.id}/confirm`,
                          `WhatsApp draft #${draft.id} confirmed.`,
                          drafts.reload,
                        )
                      }
                    >
                      Confirm
                    </Button>
                    <Button
                      variant="danger"
                      className="px-2 py-1 text-xs"
                      disabled={busy !== null}
                      onClick={() =>
                        act(
                          `dd${draft.id}`,
                          `/drafts/${draft.id}/discard`,
                          `WhatsApp draft #${draft.id} discarded.`,
                          drafts.reload,
                        )
                      }
                    >
                      Discard
                    </Button>
                  </div>
                </li>
              ))}
            </ul>
          ) : (
            <Empty>No pending WhatsApp drafts.</Empty>
          )}
        </Section>
      ) : null}
    </div>
  );
}
