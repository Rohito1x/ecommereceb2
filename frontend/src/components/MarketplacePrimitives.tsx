"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { api } from "@/lib/api";
import { T, useLang } from "@/lib/lang";
import {
  canBuySession,
  mediaUrl,
  type MarketCard,
  type MarketCategory,
  type TradeHub,
} from "@/lib/marketplace";
import { formatNprRange } from "@/lib/money";
import { useSession } from "@/lib/session";

const cartListeners = new Set<() => void>();
export function notifyCartUpdated(): void {
  cartListeners.forEach((fn) => fn());
}
export function subscribeCartUpdated(fn: () => void): () => void {
  cartListeners.add(fn);
  return () => cartListeners.delete(fn);
}

export function TrustSealBadge({ compact = false }: { compact?: boolean }) {
  const lang = useLang();
  return (
    <span className="inline-flex items-center gap-1 rounded-full border border-[#f59e0b]/40 bg-[#fef3c7] px-2 py-0.5 text-[10px] font-bold text-[#92400e]">
      <svg aria-hidden="true" viewBox="0 0 16 16" className="h-3 w-3 shrink-0" fill="none">
        <path
          d="M8 1.5L13.5 3.8v4.1c0 3.2-2.3 5.7-5.5 6.6-3.2-.9-5.5-3.4-5.5-6.6V3.8L8 1.5z"
          stroke="currentColor"
          strokeWidth="1.5"
        />
        <path d="M5.6 8.2l1.6 1.6 3.3-3.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
      </svg>
      <span>{compact ? "Verified" : T[lang].trustSeal}</span>
    </span>
  );
}

export function SkeletonGrid({ count = 8 }: { count?: number }) {
  return (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
      {Array.from({ length: count }).map((_, idx) => (
        <div key={idx} className="card overflow-hidden animate-pulse">
          <div className="aspect-[4/3] bg-rule/50" />
          <div className="card-body space-y-2.5">
            <div className="h-3 w-24 rounded bg-rule/60" />
            <div className="h-4 w-4/5 rounded bg-rule/70" />
            <div className="h-4 w-1/2 rounded bg-rule/50" />
            <div className="flex gap-2 pt-2">
              <div className="h-8 flex-1 rounded-full bg-rule/60" />
              <div className="h-8 flex-1 rounded-full bg-rule/60" />
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}

export function ProductCard({ product }: { product: MarketCard }) {
  const router = useRouter();
  const lang = useLang();
  const session = useSession();
  const t = T[lang];
  const [waBusy, setWaBusy] = useState(false);
  const [cartBusy, setCartBusy] = useState(false);
  const [notice, setNotice] = useState<string | null>(null);
  const [imgFailed, setImgFailed] = useState(false);

  const canBuy = canBuySession(session);
  const isOwn = session?.tenant?.id === product.supplier_tenant_id;

  async function handleBuyWhatsApp() {
    setWaBusy(true);
    setNotice(null);
    try {
      const res = await api<{ whatsapp_url: string; inquiry_code: string }>(
        "/market/whatsapp-inquiries",
        {
          method: "POST",
          token: session?.token,
          body: {
            product_id: product.product_id,
            unit: product.default_unit,
            qty: product.moq,
            price_ref_paisa: product.indicative_min_paisa,
          },
        },
      );
      window.open(res.whatsapp_url, "_blank", "noopener,noreferrer");
      setNotice(`WhatsApp ref #${res.inquiry_code}`);
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Could not open WhatsApp");
    } finally {
      setWaBusy(false);
    }
  }

  async function handleAddToCart() {
    if (!session) {
      router.push("/login");
      return;
    }
    setCartBusy(true);
    setNotice(null);
    try {
      await api("/market/cart/items", {
        method: "POST",
        token: session.token,
        body: {
          product_id: product.product_id,
          unit: product.default_unit,
          qty: product.moq,
        },
      });
      notifyCartUpdated();
      setNotice(`Added ${product.moq} ${product.default_unit} to cart`);
    } catch (err) {
      setNotice(err instanceof Error ? err.message : "Could not add to cart");
    } finally {
      setCartBusy(false);
    }
  }

  const displayTitle = lang === "np" && product.title_np ? product.title_np : product.name;
  const secondaryTitle = lang === "np" ? product.name : product.title_np;

  return (
    <article className="card group flex flex-col overflow-hidden transition-all duration-200 hover:-translate-y-0.5 hover:border-sindoor/40 hover:shadow-md">
      <Link href={`/products/${product.slug}`} className="relative block aspect-[4/3] bg-paper overflow-hidden">
        {product.primary_image_id && !imgFailed ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={mediaUrl(product.primary_image_id)}
            alt={product.name}
            decoding="async"
            onError={() => setImgFailed(true)}
            className="h-full w-full object-cover transition-transform duration-300 group-hover:scale-105"
          />
        ) : (
          <div className="flex h-full w-full flex-col items-center justify-center bg-paper p-4 text-center text-ink/45">
            <span className="text-xs font-semibold uppercase tracking-widest">{product.category}</span>
            <span className="mt-1 text-xs">{product.sku}</span>
          </div>
        )}
      </Link>

      <div className="flex flex-1 flex-col gap-2 p-3.5">
        <div className="flex flex-wrap items-center gap-1.5">
          {product.is_festival_deal ? (
            <span className="rounded-full bg-sindoor px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-white">
              {product.festival_tag || "Festival Deal"}
            </span>
          ) : null}
          <span className="rounded-full border border-rule bg-paper px-2 py-0.5 text-[10px] font-semibold text-ink/75">
            {product.hub_name.split(" ")[0]}
          </span>
        </div>

        <div className="min-h-[2.6rem]">
          <Link
            href={`/products/${product.slug}`}
            className="line-clamp-2 text-sm font-semibold leading-snug text-ink group-hover:text-sindoor no-underline"
          >
            {displayTitle}
          </Link>
          {secondaryTitle ? (
            <p className="mt-0.5 truncate text-[11px] text-ink/55">{secondaryTitle}</p>
          ) : null}
        </div>

        {/* Bold Alibaba-style Price & MOQ Block */}
        <div className="rounded-lg bg-paper px-2.5 py-2 space-y-0.5">
          <p className="text-base font-extrabold tabular-nums text-ink leading-tight">
            <span>{formatNprRange(product.indicative_min_paisa, product.indicative_max_paisa)}</span>
            <span className="ml-1 inline-block whitespace-nowrap text-[11px] font-medium text-ink/60">
              / {product.default_unit}
            </span>
          </p>
          <div className="flex items-center justify-between text-[11px] text-ink/65">
            <span>
              {t.moq}: <strong className="tabular-nums text-ink">{product.moq} {product.default_unit}</strong>
            </span>
            {product.brand ? <span className="font-medium text-ink/70">{product.brand}</span> : null}
          </div>
        </div>

        {/* Seller Bar */}
        <div className="mt-auto flex items-center justify-between gap-1.5 pt-1 text-[11px]">
          <Link
            href={`/sellers/${product.seller_slug}`}
            className="truncate font-medium text-ink/70 hover:text-sindoor"
          >
            {product.seller_name}
          </Link>
          {product.trust_seal ? <TrustSealBadge compact /> : null}
        </div>

        {notice ? (
          <p className="rounded-md bg-ledger/10 px-2.5 py-1 text-[11px] font-semibold text-ledger">
            {notice}
          </p>
        ) : null}

        <div className="grid grid-cols-2 gap-1.5 pt-1">
          <Link
            href={`/products/${product.slug}`}
            className="btn btn-primary rounded-full px-2.5 py-1.5 text-xs text-center no-underline"
          >
            {t.viewBuy}
          </Link>
          <button
            type="button"
            disabled={waBusy}
            onClick={handleBuyWhatsApp}
            className="btn btn-ledger rounded-full px-2.5 py-1.5 text-xs cursor-pointer"
          >
            {waBusy ? "Opening..." : t.buyWa}
          </button>
        </div>
        {canBuy && !isOwn ? (
          <button
            type="button"
            disabled={cartBusy}
            onClick={handleAddToCart}
            className="btn w-full rounded-full py-1.5 text-xs cursor-pointer"
          >
            {cartBusy ? "Adding..." : `${t.addToCart} (${product.moq} ${product.default_unit})`}
          </button>
        ) : null}
      </div>
    </article>
  );
}

export type FilterState = {
  q: string;
  category: string;
  hub: string;
  verifiedOnly: boolean;
  unit: string;
  brand: string;
  minNpr: string;
  maxNpr: string;
  maxMoq: string;
  sort: string;
};

export function FilterSidebar({
  filters,
  onChange,
  onReset,
  categories,
  hubs,
  brands,
  units,
  hideCategory = false,
}: {
  filters: FilterState;
  onChange: (next: Partial<FilterState>) => void;
  onReset: () => void;
  categories: MarketCategory[];
  hubs: TradeHub[];
  brands: string[];
  units: string[];
  hideCategory?: boolean;
}) {
  const [mobileOpen, setMobileOpen] = useState(false);

  const controls = (
    <div className="space-y-4 text-sm">
      {!hideCategory ? (
        <div className="space-y-1.5">
          <p className="kicker">Category</p>
          <select
            aria-label="Filter by category"
            value={filters.category}
            onChange={(e) => onChange({ category: e.target.value })}
            className="input"
          >
            <option value="">All categories</option>
            {categories.map((c) => (
              <option key={c.slug} value={c.slug}>
                {c.name} ({c.product_count})
              </option>
            ))}
          </select>
        </div>
      ) : null}

      <div className="space-y-1.5">
        <p className="kicker">Trade Hub</p>
        <select
          aria-label="Filter by trade hub"
          value={filters.hub}
          onChange={(e) => onChange({ hub: e.target.value })}
          className="input"
        >
          <option value="">All hubs</option>
          {hubs.map((h) => (
            <option key={h.slug} value={h.slug}>
              {h.name}
            </option>
          ))}
        </select>
      </div>

      <label className="flex cursor-pointer items-center gap-2 rounded-lg border border-rule bg-paper px-3 py-2 text-xs font-semibold">
        <input
          type="checkbox"
          checked={filters.verifiedOnly}
          onChange={(e) => onChange({ verifiedOnly: e.target.checked })}
        />
        <span>TrustSEAL Verified Only</span>
      </label>

      <div className="grid grid-cols-2 gap-2">
        <label className="field">
          <span className="field-label">Min NPR</span>
          <input
            type="number"
            min="0"
            value={filters.minNpr}
            onChange={(e) => onChange({ minNpr: e.target.value })}
            placeholder="0"
            className="input"
          />
        </label>
        <label className="field">
          <span className="field-label">Max NPR</span>
          <input
            type="number"
            min="0"
            value={filters.maxNpr}
            onChange={(e) => onChange({ maxNpr: e.target.value })}
            placeholder="Any"
            className="input"
          />
        </label>
      </div>

      <div className="grid grid-cols-2 gap-2">
        <label className="field">
          <span className="field-label">Unit</span>
          <select value={filters.unit} onChange={(e) => onChange({ unit: e.target.value })} className="input">
            <option value="">Any unit</option>
            {units.map((u) => (
              <option key={u} value={u}>
                {u}
              </option>
            ))}
          </select>
        </label>
        <label className="field">
          <span className="field-label">Max MOQ</span>
          <input
            type="number"
            min="1"
            value={filters.maxMoq}
            onChange={(e) => onChange({ maxMoq: e.target.value })}
            placeholder="Any"
            className="input"
          />
        </label>
      </div>

      <div className="space-y-1.5">
        <p className="kicker">Brand</p>
        <select
          aria-label="Filter by brand"
          value={filters.brand}
          onChange={(e) => onChange({ brand: e.target.value })}
          className="input"
        >
          <option value="">All brands</option>
          {brands.map((b) => (
            <option key={b} value={b}>
              {b}
            </option>
          ))}
        </select>
      </div>

      <div className="space-y-1.5">
        <p className="kicker">Sort</p>
        <select
          aria-label="Sort results"
          value={filters.sort}
          onChange={(e) => onChange({ sort: e.target.value })}
          className="input"
        >
          <option value="relevance">Relevance</option>
          <option value="verified">TrustSEAL First</option>
          <option value="price_asc">Price: Low to High</option>
          <option value="price_desc">Price: High to Low</option>
          <option value="moq_asc">Lowest MOQ First</option>
        </select>
      </div>

      <button type="button" onClick={onReset} className="btn w-full rounded-full text-xs cursor-pointer">
        Reset filters
      </button>
    </div>
  );

  return (
    <>
      <div className="lg:hidden">
        <button
          type="button"
          onClick={() => setMobileOpen(true)}
          className="btn w-full justify-between rounded-full text-xs"
        >
          <span>Filter &amp; Sort</span>
          <span>Adjust</span>
        </button>
        {mobileOpen ? (
          <div className="fixed inset-0 z-40 flex items-end bg-ink/40">
            <div className="w-full max-h-[85vh] overflow-y-auto rounded-t-2xl bg-white p-5 space-y-4">
              <div className="flex items-center justify-between border-b border-rule pb-3">
                <h2 className="font-semibold">Filter &amp; Sort</h2>
                <button type="button" onClick={() => setMobileOpen(false)} className="btn px-2.5 py-1 text-xs">
                  Done
                </button>
              </div>
              {controls}
            </div>
          </div>
        ) : null}
      </div>

      <aside className="hidden lg:block card card-body h-fit sticky top-28">{controls}</aside>
    </>
  );
}
