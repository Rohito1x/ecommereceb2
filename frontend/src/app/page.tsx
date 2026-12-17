"use client";

import Link from "next/link";
import { useState } from "react";

import {
  IconCart,
  IconCheck,
  IconOrder,
  IconShield,
  IconStore,
  IconTruck,
} from "@/components/Icons";
import { Money } from "@/components/Money";
import { MarketplaceHome } from "@/components/MarketplaceHome";
import { SupplierSettings } from "@/components/SupplierSettings";
import {
  Button,
  Empty,
  ErrorNote,
  KpiTile,
  Note,
  Section,
  Stamp,
  StateBadge,
} from "@/components/ui";
import { api } from "@/lib/api";
import { saveSession, useSession, type SessionTenant } from "@/lib/session";
import { useApi } from "@/lib/useApi";

const SUPPLIER_LINKS: [string, string, string][] = [
  ["/seller/listings", "Storefront & Photos", "Manage published marketplace listings, up to 5 photos, MOQ & bulk slabs."],
  ["/seller/inquiries", "WhatsApp Inquiries", "Track #HG-<code> customer inquiries and convert to draft orders."],
  ["/seller/subscription", "Subscription & PSP", "Renew Starter / Growth plans via Fonepay, eSewa v2, or ConnectIPS."],
  ["/catalogue", "Sell Catalogue", "Import Tally/BUSY CSV rate cards, manage SKUs & dealer tier prices."],
  ["/orders", "Incoming Orders", "Confirm wholesale buy orders, cancel drafts, and inspect line items."],
  ["/loads", "Pool & Dispatch Loads", "Consign confirmed orders, clear freight/VCTS gates, seal & verify POD."],
  ["/udharo", "Udharo & Tally Export", "Link invoices, post receipts, settle carriers, export Tally CSV."],
];

const WHOLESALER_LINKS: [string, string, string][] = [
  ["/dashboard", "B2B Customer Hub", "Active orders & tracking, saved addresses, quick reorder & GDPR export."],
  ["/cart", "Bulk Cart & Checkout", "Review items grouped by supplier with live slab savings and checkout."],
  ["/rfq", "Post / Compare RFQs", "Collect up to 7 wholesale supplier quotes and convert the best rate."],
  ["/catalogue", "Buy Stock", "Pick a supplier, view your dealer-tier rates, and submit bulk orders."],
  ["/orders", "My Orders & Drafts", "Track order status, download Bilty PDFs, review WhatsApp photo drafts."],
  ["/udharo", "Udharo & Credit", "Check your balance, private contractor site ledgers, and bank consents."],
];

type Subscription = {
  plan: string;
  expires_at: string | null;
  expired: boolean;
  price_paisa: number;
  max_skus: number | null;
  max_users: number | null;
};

type OrderSummary = {
  id: number;
  state: string;
  supplier_tenant_id: number;
  buyer_tenant_id: number;
  total_paisa: number;
  created_at: string;
  lines: { id: number }[];
};

type ConsignmentBrief = { id: number; order_id: number };
type LoadBrief = { id: number; state: string };
type AgingBrief = { order_id: number; outstanding_paisa: number };
type MyLedgerBrief = { balance_paisa: number };
type SupplierBrief = { id: number; name: string };
type DraftBrief = { id: number };

function daysLeft(expiresAt: string): number {
  return Math.ceil((new Date(expiresAt).getTime() - Date.now()) / 86_400_000);
}

function GuestTradeLanding() {
  return (
    <div className="space-y-6">
      <section className="card overflow-hidden">
        <div className="grid gap-6 p-6 sm:p-8 lg:grid-cols-[1.35fr_1fr] lg:items-center">
          <div className="space-y-4">
            <div className="inline-flex items-center gap-2 rounded-full border border-sindoor/30 bg-sindoor/5 px-3 py-1 text-xs font-semibold text-sindoor">
              <IconShield className="h-3.5 w-3.5" />
              <span>Birgunj–Kathmandu B2B Corridor</span>
            </div>
            <h1 className="text-2xl font-semibold tracking-tight sm:text-3xl">
              Buy wholesale stock or sell &amp; dispatch corridor orders from one desk.
            </h1>
            <p className="max-w-2xl text-sm leading-relaxed text-ink/70">
              Built for Nepal hardware, electricals, pipes, and steel trade: exact dealer-tier
              pricing, Nepali unit conversions, compliance-gated LTL pooling (Insurance s606 +
              VCTS + prepaid freight), Bilty PDFs, and double-entry Udharo ledgers.
            </p>
            <div className="flex flex-wrap items-center gap-3 pt-1">
              <Link href="/login" className="btn btn-primary px-5 py-2.5 no-underline">
                Sign in with Phone OTP →
              </Link>
              <Link href="/login" className="link text-sm">
                Go to sign in →
              </Link>
            </div>
          </div>

          <div className="grid gap-3">
            <div className="rounded-lg border border-ledger/30 bg-ledger/5 p-4">
              <div className="flex items-center gap-2 text-sm font-semibold text-ledger">
                <IconCart className="h-4 w-4" />
                <span>For Buyers (Wholesalers)</span>
              </div>
              <p className="mt-1 text-xs leading-relaxed text-ink/70">
                View your assigned dealer-tier prices, build multi-SKU orders with exact paisa
                math, track dispatch &amp; Bilty PDFs, and run private contractor site ledgers.
              </p>
            </div>
            <div className="rounded-lg border border-sindoor/30 bg-sindoor/5 p-4">
              <div className="flex items-center gap-2 text-sm font-semibold text-sindoor">
                <IconStore className="h-4 w-4" />
                <span>For Sellers (Anchor Suppliers)</span>
              </div>
              <p className="mt-1 text-xs leading-relaxed text-ink/70">
                Upload Tally/BUSY CSV rate cards, confirm buyer orders, pool Kathmandu LTL loads,
                verify photo+OTP POD, and export accounting vouchers.
              </p>
            </div>
          </div>
        </div>
      </section>

      <div className="grid gap-4 sm:grid-cols-3">
        <div className="card card-body space-y-1.5">
          <p className="kicker">Exact Money &amp; Units</p>
          <p className="text-sm font-semibold">Zero float math · BIGINT paisa</p>
          <p className="text-xs text-ink/60">
            Supports coils, bundles, kg, pieces, feet, fractions, and Devanagari digits.
          </p>
        </div>
        <div className="card card-body space-y-1.5">
          <p className="kicker">Corridor Compliance</p>
          <p className="text-sm font-semibold">Insurance + VCTS + Prepaid Gate</p>
          <p className="text-xs text-ink/60">
            Generates deterministic Devanagari Bilty PDFs and DRI VCTS manifests.
          </p>
        </div>
        <div className="card card-body space-y-1.5">
          <p className="kicker">Tenant Isolation</p>
          <p className="text-sm font-semibold">PostgreSQL FORCE RLS</p>
          <p className="text-xs text-ink/60">
            Dealer tiers never leak cross-buyer; contractor site ledgers stay invisible to suppliers.
          </p>
        </div>
      </div>
    </div>
  );
}

export default function DashboardPage() {
  const session = useSession();
  const token = session?.token;
  const isAdmin = session?.user.role === "platform_admin";
  const isSupplier = session?.tenant?.kind === "supplier";
  const isWholesaler = session?.tenant?.kind === "wholesaler";

  const { data: tenant, error, reload } = useApi<SessionTenant>(
    token && !isAdmin ? "/tenants/me" : null,
    token,
  );
  const { data: subscription } = useApi<Subscription>(
    token && isSupplier ? "/tenants/me/subscription" : null,
    token,
  );
  const orders = useApi<OrderSummary[]>(token && !isAdmin ? "/orders?limit=50" : null, token);
  const suppliers = useApi<SupplierBrief[]>(token && isWholesaler ? "/suppliers" : null, token);
  const consignments = useApi<ConsignmentBrief[]>(token && isSupplier ? "/consignments" : null, token);
  const loads = useApi<LoadBrief[]>(token && isSupplier ? "/loads" : null, token);
  const aging = useApi<AgingBrief[]>(token && isSupplier ? "/ledger/udharo/aging" : null, token);
  const myLedger = useApi<MyLedgerBrief>(token && isWholesaler ? "/ledger/my" : null, token);
  const drafts = useApi<DraftBrief[]>(token && isWholesaler ? "/drafts" : null, token);

  const [actionError, setActionError] = useState<string | null>(null);
  const [actionOk, setActionOk] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [supplierTab, setSupplierTab] = useState<"desk" | "settings">("desk");
  const [homeView, setHomeView] = useState<"desk" | "market">("desk");

  if (!session) return <MarketplaceHome />;
  // Keep guest reference unused lint clean while preserving fallback type
  void GuestTradeLanding;

  if (homeView === "market") {
    return (
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-rule bg-white px-4 py-2.5 text-xs">
          <span className="font-semibold text-ink">
            Viewing Wholesale Marketplace as {session.tenant?.name ?? session.user.phone}
          </span>
          <button
            type="button"
            onClick={() => setHomeView("desk")}
            className="btn px-3 py-1 text-xs cursor-pointer"
          >
            Back to Trade Desk →
          </button>
        </div>
        <MarketplaceHome />
      </div>
    );
  }

  const current = tenant ?? session.tenant;
  const links =
    current?.kind === "supplier"
      ? SUPPLIER_LINKS
      : current?.kind === "wholesaler"
        ? WHOLESALER_LINKS
        : [];

  const supplierNames = new Map((suppliers.data ?? []).map((s) => [s.id, s.name]));
  const allOrders = orders.data ?? [];
  const draftOrders = allOrders.filter((o) => o.state === "draft");
  const confirmedOrders = allOrders.filter((o) => o.state === "confirmed");
  const consignedOrderIds = new Set((consignments.data ?? []).map((c) => c.order_id));
  const readyToConsignCount = confirmedOrders.filter((o) => !consignedOrderIds.has(o.id)).length;
  const activeLoadsCount = (loads.data ?? []).filter(
    (l) => !["delivered", "cancelled"].includes(l.state),
  ).length;
  const openUdharoPaisa = (aging.data ?? []).reduce(
    (acc, row) => acc + (row.outstanding_paisa > 0 ? BigInt(row.outstanding_paisa) : 0n),
    0n,
  );

  async function acceptContract() {
    if (!session) return;
    setBusy("contract");
    setActionError(null);
    setActionOk(null);
    try {
      const updated = await api<SessionTenant>("/tenants/me/contract/accept", {
        method: "POST",
        token: session.token,
      });
      saveSession({ ...session, tenant: updated });
      setActionOk("ECA 2081 seller contract accepted.");
      reload();
    } catch (cause) {
      setActionError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(null);
    }
  }

  async function confirmOrderQuick(orderId: number) {
    if (!token) return;
    setBusy(`confirm-${orderId}`);
    setActionError(null);
    setActionOk(null);
    try {
      await api(`/orders/${orderId}/confirm`, { method: "POST", token });
      setActionOk(`Order #${orderId} confirmed — ready to consign.`);
      orders.reload();
    } catch (cause) {
      setActionError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="kicker">
            {isAdmin
              ? "Platform administration"
              : current?.kind === "supplier"
                ? "Anchor Supplier · Sell & Dispatch Console"
                : "Wholesaler · Buy & Track Trade Desk"}
          </p>
          <h1>{current?.name ?? session.user.full_name ?? "Himagiri"}</h1>
          <p className="mt-1 text-sm text-ink/60">
            {session.user.full_name || "Owner"} · {session.user.phone}
            {current ? ` · TENANT #${current.id}` : ""}
          </p>
        </div>

        {isWholesaler ? (
          <div className="row">
            <button
              type="button"
              onClick={() => setHomeView("market")}
              className="btn no-underline cursor-pointer"
            >
              Browse Marketplace
            </button>
            <Link href="/catalogue" className="btn btn-primary no-underline">
              <IconCart className="h-4 w-4" />
              <span>Place Buy Order</span>
            </Link>
            <Link href="/orders" className="btn no-underline">
              <IconOrder className="h-4 w-4" />
              <span>My Orders</span>
            </Link>
          </div>
        ) : isSupplier ? (
          <div className="row">
            <button
              type="button"
              onClick={() => setHomeView("market")}
              className="btn no-underline cursor-pointer"
            >
              Browse Marketplace
            </button>
            <Link href="/orders" className="btn btn-primary no-underline">
              <IconOrder className="h-4 w-4" />
              <span>Sell Orders ({draftOrders.length} pending)</span>
            </Link>
            <Link href="/loads" className="btn no-underline">
              <IconTruck className="h-4 w-4" />
              <span>Dispatch Loads</span>
            </Link>
          </div>
        ) : null}
      </div>

      <ErrorNote error={error ?? actionError} />
      {actionOk ? <Note tone="ok">{actionOk}</Note> : null}

      {current?.kind === "supplier" && subscription ? (
        subscription.expired ? (
          <Note tone="error">
            <strong>Subscription expired</strong> ({subscription.expires_at?.slice(0, 10)}) —
            read-only grace mode. You can still view data and export Tally/BUSY CSV, but
            catalog import and new or confirmed orders are blocked until the platform
            admin records a renewal.
          </Note>
        ) : subscription.expires_at && daysLeft(subscription.expires_at) <= 14 ? (
          <Note tone="error">
            <strong>
              {subscription.plan} plan expires in {daysLeft(subscription.expires_at)} day(s)
            </strong>{" "}
            ({subscription.expires_at.slice(0, 10)}). Renew to stay out of read-only
            grace mode.
          </Note>
        ) : null
      ) : null}

      {isAdmin ? (
        <Section title="Admin">
          <div className="space-y-3">
            <p className="text-sm text-ink/70">
              Onboard suppliers and wholesalers, verify PAN/VAT KYC, and manage SaaS
              plans and renewal payments.
            </p>
            <Link href="/admin" className="btn btn-primary no-underline">
              Open Admin console →
            </Link>
          </div>
        </Section>
      ) : null}

      {isSupplier && draftOrders.length > 0 ? (
        <div className="card border-sindoor/40 bg-sindoor/5 p-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <p className="text-sm font-semibold text-sindoor">
                {draftOrders.length} incoming wholesale order{draftOrders.length > 1 ? "s" : ""} waiting for confirmation
              </p>
              <p className="text-xs text-ink/70">
                Confirm draft orders to lock them for consignment creation and LTL pooling.
              </p>
            </div>
            <Link href="/orders" className="btn btn-primary text-xs no-underline">
              Review all in Orders →
            </Link>
          </div>
        </div>
      ) : null}

      {isSupplier ? (
        <>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            <KpiTile
              label="Incoming Drafts"
              value={draftOrders.length}
              hint="Awaiting seller confirmation"
              tone={draftOrders.length > 0 ? "sindoor" : "default"}
            />
            <KpiTile
              label="Ready to Consign"
              value={readyToConsignCount}
              hint="Confirmed orders without consignment"
              tone="ledger"
            />
            <KpiTile
              label="Active Loads"
              value={activeLoadsCount}
              hint="Assembled, sealed, or in transit"
            />
            <KpiTile
              label="Open Udharo"
              value={<Money paisa={openUdharoPaisa} />}
              hint="Receivable across active invoices"
            />
          </div>

          <div className="flex items-center gap-2 border-b border-rule pb-2">
            <button
              type="button"
              className={`pill ${supplierTab === "desk" ? "pill-active" : ""}`}
              onClick={() => setSupplierTab("desk")}
            >
              Sell Orders &amp; Status
            </button>
            <button
              type="button"
              className={`pill ${supplierTab === "settings" ? "pill-active" : ""}`}
              onClick={() => setSupplierTab("settings")}
            >
              Dealer Tiers, Contract &amp; Staff
            </button>
          </div>
        </>
      ) : null}

      {isWholesaler ? (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <KpiTile
            label="Draft Orders"
            value={draftOrders.length}
            hint="Waiting for supplier confirmation"
            tone={draftOrders.length > 0 ? "sindoor" : "default"}
          />
          <KpiTile
            label="Confirmed Orders"
            value={confirmedOrders.length}
            hint="Approved by supplier"
            tone="ledger"
          />
          <KpiTile
            label="WhatsApp Drafts"
            value={drafts.data?.length ?? 0}
            hint="Photo orders pending review"
          />
          <KpiTile
            label="My Udharo Balance"
            value={myLedger.data ? <Money paisa={myLedger.data.balance_paisa} /> : "—"}
            hint="Verified supplier ledger"
          />
        </div>
      ) : null}

      {!isAdmin && (!isSupplier || supplierTab === "desk") ? (
        <div className="grid gap-5 lg:grid-cols-[1.35fr_1fr]">
          <Section
            title={isSupplier ? "Recent incoming sell orders" : "Recent buy orders"}
            action={
              <Link href="/orders" className="link text-xs">
                View all ({allOrders.length}) →
              </Link>
            }
          >
            <ErrorNote error={orders.error} />
            {allOrders.length ? (
              <ul className="divide-y divide-rule">
                {allOrders.slice(0, 6).map((o) => (
                  <li key={o.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5 text-sm">
                    <div className="min-w-0 space-y-0.5">
                      <div className="flex flex-wrap items-center gap-2">
                        <Link href={`/order/${o.id}`} className="font-mono font-semibold text-ink hover:text-sindoor">
                          Order #{o.id}
                        </Link>
                        <StateBadge state={o.state} />
                        <span className="text-xs text-ink/55">
                          {o.lines.length} line{o.lines.length === 1 ? "" : "s"}
                        </span>
                      </div>
                      <p className="text-xs text-ink/60">
                        {isSupplier
                          ? `Buyer #${o.buyer_tenant_id}`
                          : supplierNames.get(o.supplier_tenant_id) ?? `Supplier #${o.supplier_tenant_id}`}{" "}
                        · {o.created_at.slice(0, 16).replace("T", " ")}
                      </p>
                    </div>
                    <div className="row">
                      <Money paisa={o.total_paisa} className="font-semibold" />
                      {isSupplier && o.state === "draft" ? (
                        <Button
                          variant="primary"
                          className="px-2.5 py-1 text-xs"
                          disabled={busy !== null}
                          onClick={() => confirmOrderQuick(o.id)}
                        >
                          <IconCheck className="h-3.5 w-3.5" />
                          <span>Confirm</span>
                        </Button>
                      ) : null}
                      <Link href={`/order/${o.id}`} className="btn px-2.5 py-1 text-xs no-underline">
                        Open →
                      </Link>
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <Empty>
                {isSupplier
                  ? "No incoming buyer orders yet."
                  : "No buy orders yet — pick a supplier in Buy Stock to start."}
              </Empty>
            )}
          </Section>

          {current ? (
            <Section title="Account & compliance status">
              <div className="space-y-4">
                <div className="space-y-1">
                  <p className="kicker">PAN / VAT KYC</p>
                  <p className="text-sm">
                    <span
                      className={`badge ${
                        current.kyc_status === "verified" ? "badge-confirmed" : "badge-draft"
                      }`}
                    >
                      {current.kyc_status}
                    </span>
                    {current.pan ? <span className="ml-2 font-mono text-xs text-ink/70">PAN {current.pan}</span> : null}
                    {current.vat_registered ? (
                      <span className="ml-2 text-xs text-ink/60">· VAT registered</span>
                    ) : null}
                  </p>
                </div>

                {current.kind === "supplier" ? (
                  <div className="space-y-1">
                    <p className="kicker">SaaS plan</p>
                    <p className="text-sm">
                      <span className="badge border-sindoor/40 text-sindoor">
                        {subscription?.plan ?? "pilot"}
                      </span>{" "}
                      <Money paisa={subscription?.price_paisa ?? current.monthly_price_paisa} /> / month
                      {subscription?.expires_at ? (
                        <span className="ml-2 text-xs text-ink/50">
                          until {subscription.expires_at.slice(0, 10)}
                        </span>
                      ) : null}
                    </p>
                  </div>
                ) : null}

                <div className="space-y-1">
                  <p className="kicker">Seller contract (ECA 2081)</p>
                  <div className="flex flex-wrap items-center gap-2">
                    <Stamp
                      ok={current.contract_accepted}
                      label={current.contract_accepted ? "accepted" : "not accepted"}
                    />
                    {current.kind === "supplier" && !current.contract_accepted ? (
                      <Button variant="primary" onClick={acceptContract} disabled={busy !== null}>
                        {busy === "contract" ? "Accepting…" : "Accept seller contract"}
                      </Button>
                    ) : null}
                  </div>
                </div>

                {current.kind === "supplier" && current.kyc_status !== "verified" ? (
                  <Note tone="error">
                    KYC verification is pending. Catalog and seller actions stay gated until
                    the platform admin verifies PAN/VAT.
                  </Note>
                ) : null}

                {current.kind === "wholesaler" ? (
                  <Note>
                    Dealer-tier prices unlock once a supplier assigns your owner phone. Your
                    contractor site ledgers remain strictly hidden from suppliers.
                  </Note>
                ) : null}
              </div>
            </Section>
          ) : null}
        </div>
      ) : null}

      {current?.kind === "supplier" && supplierTab === "settings" ? (
        <SupplierSettings
          token={token}
          activeSeller={current.kyc_status === "verified" && current.contract_accepted}
        />
      ) : null}

      {links.length ? (
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          {links.map(([href, title, blurb]) => (
            <Link
              key={href}
              href={href}
              className="card block p-4 no-underline transition-all hover:border-ink/40 hover:shadow-sm"
            >
              <div className="flex items-center justify-between gap-2">
                <p className="text-sm font-semibold text-ink">{title}</p>
                <span className="text-xs text-sindoor">→</span>
              </div>
              <p className="mt-1 text-xs leading-relaxed text-ink/65">{blurb}</p>
            </Link>
          ))}
        </div>
      ) : null}
    </div>
  );
}
