"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { ProductCard, SkeletonGrid, TrustSealBadge } from "@/components/MarketplacePrimitives";
import { api } from "@/lib/api";
import { T, useLang } from "@/lib/lang";
import { sellerLogoUrl, type MarketCard, type MarketCategory, type TradeHub } from "@/lib/marketplace";
import { useSession } from "@/lib/session";

type VerifiedSeller = {
  slug: string;
  name: string;
  trust_seal: boolean;
  hub_slug: string;
  hub_name: string;
};

type HomePayload = {
  hubs: TradeHub[];
  categories: MarketCategory[];
  festival_deals: MarketCard[];
  featured_products: MarketCard[];
  verified_sellers?: VerifiedSeller[];
};

export function MarketplaceHome() {
  const lang = useLang();
  const t = T[lang];
  const session = useSession();

  const [data, setData] = useState<HomePayload | null>(null);
  const [hub, setHub] = useState("");
  const [filteredProducts, setFilteredProducts] = useState<MarketCard[] | null>(null);
  const [loadingFilter, setLoadingFilter] = useState(false);

  useEffect(() => {
    let active = true;
    api<HomePayload>("/market/home")
      .then((res) => {
        if (active) setData(res);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  async function selectHub(nextHub: string) {
    setHub(nextHub);
    if (!nextHub) {
      setFilteredProducts(null);
      return;
    }
    setLoadingFilter(true);
    try {
      const list = await api<MarketCard[]>(`/market/products?hub=${encodeURIComponent(nextHub)}`);
      setFilteredProducts(list);
    } finally {
      setLoadingFilter(false);
    }
  }

  const products = filteredProducts ?? data?.featured_products ?? [];
  const loadingCatalog = data === null || loadingFilter;

  return (
    <div className="space-y-8">
      {/* Alibaba Signature 3-Column Above-the-Fold Showcase */}
      <section className="grid gap-4 lg:grid-cols-[240px_1fr_270px]">
        {/* Left: Categories Sidebar */}
        <div className="hidden lg:flex card flex-col overflow-hidden">
          <div className="border-b border-rule bg-paper/70 px-4 py-3">
            <h2 className="text-xs font-extrabold uppercase tracking-wider text-ink">
              {t.categoriesLabel}
            </h2>
          </div>
          <div className="flex-1 divide-y divide-rule/60">
            {(data?.categories ?? []).map((c) => (
              <Link
                key={c.slug}
                href={`/categories/${c.slug}`}
                className="flex items-center justify-between px-4 py-2.5 text-xs hover:bg-paper hover:text-sindoor no-underline transition-colors"
              >
                <div className="min-w-0">
                  <p className="font-semibold text-ink truncate">
                    {lang === "np" ? c.name_np : c.name}
                  </p>
                  <p className="text-[10px] text-ink/50 truncate">
                    {lang === "np" ? c.name : c.name_np}
                  </p>
                </div>
                <span className="ml-2 rounded-full bg-paper px-2 py-0.5 text-[10px] font-bold text-ink/70 tabular-nums">
                  {c.product_count}
                </span>
              </Link>
            ))}
          </div>
          <Link
            href="/search"
            className="border-t border-rule px-4 py-2.5 text-center text-xs font-semibold text-sindoor hover:bg-paper no-underline"
          >
            All Categories &amp; Filters →
          </Link>
        </div>

        {/* Center: Hero Merchandising Banner */}
        <div className="relative overflow-hidden rounded-xl bg-gradient-to-br from-[#0f172a] via-[#1e293b] to-[#7c2d12] p-6 sm:p-8 text-white shadow-sm flex flex-col justify-between gap-6">
          <div className="space-y-3 max-w-2xl">
            <div className="inline-flex items-center gap-2 rounded-full bg-white/15 px-3 py-1 text-[11px] font-semibold backdrop-blur">
              <span className="h-2 w-2 rounded-full bg-[#fb923c]" />
              <span>Nepal Wholesale Corridor · 0% Commission · Direct Mill &amp; Distributor Slabs</span>
            </div>

            <h1 className="text-2xl sm:text-3xl font-extrabold tracking-tight leading-snug text-white">
              {t.heroTitle}
            </h1>
            <p className="text-xs sm:text-sm leading-relaxed text-white/80">{t.heroSub}</p>
          </div>

          <div className="space-y-4">
            <div className="flex flex-wrap gap-2.5">
              <Link
                href="/search"
                className="btn btn-primary rounded-full px-5 py-2.5 text-xs sm:text-sm no-underline"
              >
                Source Factory Stock →
              </Link>
              <Link
                href="/rfq"
                className="inline-flex items-center justify-center rounded-full border border-white/30 bg-white/10 px-5 py-2.5 text-xs sm:text-sm font-semibold text-white hover:bg-white/20 no-underline transition-colors"
              >
                {t.postRfq}
              </Link>
            </div>

            {/* Hub Quick Pills */}
            <div className="flex flex-wrap items-center gap-1.5 pt-1">
              <span className="text-[10px] font-bold uppercase tracking-wider text-white/65 mr-1">
                {t.hubsLabel}:
              </span>
              <button
                type="button"
                onClick={() => selectHub("")}
                className={`rounded-full px-2.5 py-1 text-[11px] font-semibold transition-colors cursor-pointer ${
                  hub === "" ? "bg-white text-ink" : "bg-white/15 text-white hover:bg-white/25"
                }`}
              >
                {t.allHubs}
              </button>
              {(data?.hubs ?? []).map((h) => (
                <button
                  key={h.slug}
                  type="button"
                  onClick={() => selectHub(h.slug)}
                  className={`rounded-full px-2.5 py-1 text-[11px] font-semibold transition-colors cursor-pointer ${
                    hub === h.slug ? "bg-white text-ink" : "bg-white/15 text-white hover:bg-white/25"
                  }`}
                >
                  {lang === "np" ? h.name_np : h.district}
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Right: Alibaba-style Action & RFQ Trade Card */}
        <div className="card card-body flex flex-col justify-between gap-4 bg-white">
          {session ? (
            <div className="space-y-3">
              <p className="kicker">Welcome Back</p>
              <p className="text-base font-bold text-ink leading-snug">
                {session.tenant?.name || session.user.full_name}
              </p>
              <div className="flex flex-wrap gap-1.5">
                <span className="badge border-ledger/40 bg-ledger/5 text-ledger">
                  KYC: {session.tenant?.kyc_status ?? "active"}
                </span>
              </div>
              <div className="grid gap-2 pt-1">
                <Link href="/dashboard" className="btn btn-primary w-full rounded-full text-xs no-underline">
                  Open B2B Dashboard →
                </Link>
                <Link href="/cart" className="btn w-full rounded-full text-xs no-underline">
                  View Bulk Cart
                </Link>
              </div>
            </div>
          ) : (
            <div className="space-y-3">
              <p className="kicker">Start Wholesale Buying</p>
              <p className="text-sm font-bold text-ink">
                Verify PAN to unlock live factory slab rates across 5 Nepal hubs
              </p>
              <div className="grid grid-cols-2 gap-2">
                <Link href="/signup" className="btn btn-primary rounded-full text-xs no-underline">
                  Join Free
                </Link>
                <Link href="/login" className="btn rounded-full text-xs no-underline">
                  Sign in
                </Link>
              </div>
            </div>
          )}

          <div className="rounded-xl border border-sindoor/25 bg-[#fff7ed] p-3.5 space-y-2">
            <p className="text-xs font-bold text-ink">Need Custom Bulk Rates?</p>
            <p className="text-[11px] text-ink/70 leading-relaxed">
              Submit one RFQ and compare quotes from up to 7 verified PAN suppliers.
            </p>
            <Link href="/rfq" className="inline-flex text-xs font-bold text-sindoor hover:underline">
              Post RFQ in 60s →
            </Link>
          </div>
        </div>
      </section>

      {/* Value Pillars Bar */}
      <section className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        {[
          ["PAN TrustSEAL Suppliers", "Verified 9-digit IRD PAN + ECA 2081 legal contracts."],
          ["MOQ Bulk Tier Pricing", "Live BigInt slab discounts synced directly to factories."],
          ["VCTS & LTL Consolidation", "Prepaid zone freight pooling with Photo + OTP POD."],
          ["Himagiri Suraksha", "Zero self-custody protection backed by hash-chained bilties."],
        ].map(([title, desc]) => (
          <div key={title} className="card card-body py-3.5 space-y-1">
            <p className="text-xs font-bold text-ink">{title}</p>
            <p className="text-[11px] text-ink/60 leading-relaxed">{desc}</p>
          </div>
        ))}
      </section>

      {/* Mobile Categories Grid (visible on <lg screens) */}
      <section className="space-y-3 lg:hidden">
        <div className="flex items-center justify-between">
          <h2 className="text-base font-bold text-ink">{t.categoriesLabel}</h2>
          <Link href="/search" className="link text-xs">All →</Link>
        </div>
        <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3">
          {(data?.categories ?? []).map((c) => (
            <Link
              key={c.slug}
              href={`/categories/${c.slug}`}
              className="card p-3 no-underline hover:border-sindoor/50"
            >
              <p className="text-xs font-bold text-ink">{lang === "np" ? c.name_np : c.name}</p>
              <p className="mt-1 text-[11px] font-semibold text-sindoor">{c.product_count} SKUs →</p>
            </Link>
          ))}
        </div>
      </section>

      {/* Festival Super Deals Showcase */}
      {data && data.festival_deals.length > 0 && !hub ? (
        <section className="card overflow-hidden border-sindoor/25">
          <div className="flex flex-wrap items-center justify-between gap-2 bg-gradient-to-r from-[#fff7ed] to-white px-5 py-3.5 border-b border-rule">
            <div className="flex items-center gap-2.5">
              <span className="rounded-full bg-sindoor px-3 py-0.5 text-[11px] font-extrabold uppercase tracking-wide text-white">
                Super Deals
              </span>
              <h2 className="text-base sm:text-lg font-extrabold text-ink">{t.festivalLabel}</h2>
            </div>
            <Link href="/search" className="text-xs font-bold text-sindoor hover:underline">
              See all seasonal slabs →
            </Link>
          </div>
          <div className="p-4 sm:p-5 grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {data.festival_deals.slice(0, 4).map((item) => (
              <ProductCard key={item.product_id} product={item} />
            ))}
          </div>
        </section>
      ) : null}

      {/* Verified Trade Hub Suppliers */}
      {data?.verified_sellers && data.verified_sellers.length > 0 ? (
        <section className="space-y-3">
          <div className="flex items-center justify-between">
            <h2 className="text-lg font-extrabold text-ink">Verified Hub Leaders</h2>
            <Link href="/search?sort=verified" className="link text-xs">Explore all verified stock →</Link>
          </div>
          <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
            {data.verified_sellers.map((s) => (
              <Link
                key={s.slug}
                href={`/sellers/${s.slug}`}
                className="card card-body flex items-center gap-3 no-underline hover:border-sindoor/40 hover:shadow-sm transition-all"
              >
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={sellerLogoUrl(s.slug)}
                  alt=""
                  className="h-11 w-11 rounded-lg border border-rule object-cover bg-paper shrink-0"
                />
                <div className="min-w-0 flex-1">
                  <p className="truncate text-xs font-bold text-ink">{s.name}</p>
                  <p className="truncate text-[11px] text-ink/60">{s.hub_name}</p>
                  {s.trust_seal ? (
                    <div className="mt-1">
                      <TrustSealBadge compact />
                    </div>
                  ) : null}
                </div>
              </Link>
            ))}
          </div>
        </section>
      ) : null}

      {/* Full Wholesale Discovery Grid */}
      <section className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-lg font-extrabold text-ink">
              {hub ? `Wholesale Stock in ${hub.toUpperCase()}` : t.catalogLabel}
            </h2>
            <p className="text-xs text-ink/60">
              Factory-direct units across coils, bundles, pieces, kg, bora &amp; cartons
            </p>
          </div>
          <Link href="/search" className="btn rounded-full px-4 py-1.5 text-xs no-underline">
            Advanced Filters &amp; Sort →
          </Link>
        </div>

        {loadingCatalog ? (
          <SkeletonGrid count={8} />
        ) : products.length === 0 ? (
          <div className="card card-body text-sm text-ink/60">
            No products matched this hub yet.{" "}
            <button type="button" onClick={() => selectHub("")} className="link font-semibold">
              Show all hubs
            </button>
          </div>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {products.map((item) => (
              <ProductCard key={item.product_id} product={item} />
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
