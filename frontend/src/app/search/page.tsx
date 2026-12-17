"use client";

import { useSearchParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import {
  FilterSidebar,
  ProductCard,
  SkeletonGrid,
  type FilterState,
} from "@/components/MarketplacePrimitives";
import { api } from "@/lib/api";
import type { MarketCard, MarketCategory, TradeHub } from "@/lib/marketplace";

type FacetsPayload = {
  brands: string[];
  units: string[];
  hubs: TradeHub[];
  categories: MarketCategory[];
};

function SearchInner({
  initialQ,
  initialHub,
  initialCategory,
}: {
  initialQ: string;
  initialHub: string;
  initialCategory: string;
}) {
  const [filters, setFilters] = useState<FilterState>({
    q: initialQ,
    category: initialCategory,
    hub: initialHub,
    verifiedOnly: false,
    unit: "",
    brand: "",
    minNpr: "",
    maxNpr: "",
    maxMoq: "",
    sort: "relevance",
  });
  const [facets, setFacets] = useState<FacetsPayload>({
    brands: [],
    units: [],
    hubs: [],
    categories: [],
  });
  const [items, setItems] = useState<MarketCard[]>([]);
  const [loadedKey, setLoadedKey] = useState("");

  useEffect(() => {
    const fqs = new URLSearchParams();
    if (filters.q) fqs.set("q", filters.q);
    if (filters.category) fqs.set("category", filters.category);
    api<FacetsPayload>(`/market/filters?${fqs.toString()}`).then(setFacets).catch(() => {});
  }, [filters.q, filters.category]);

  const qs = new URLSearchParams();
  if (filters.q) qs.set("q", filters.q);
  if (filters.category) qs.set("category", filters.category);
  if (filters.hub) qs.set("hub", filters.hub);
  if (filters.verifiedOnly) qs.set("verified_only", "true");
  if (filters.unit) qs.set("unit", filters.unit);
  if (filters.brand) qs.set("brand", filters.brand);
  if (filters.minNpr) qs.set("min_paisa", String(Math.round(Number(filters.minNpr)) * 100));
  if (filters.maxNpr) qs.set("max_paisa", String(Math.round(Number(filters.maxNpr)) * 100));
  if (filters.maxMoq) qs.set("max_moq", filters.maxMoq);
  if (filters.sort) qs.set("sort", filters.sort);
  const queryString = qs.toString();

  useEffect(() => {
    let active = true;
    api<MarketCard[]>(`/market/products?${queryString}`)
      .then((res) => {
        if (active) {
          setItems(res);
          setLoadedKey(queryString);
        }
      })
      .catch(() => {
        if (active) setLoadedKey(queryString);
      });
    return () => {
      active = false;
    };
  }, [queryString]);

  const loading = loadedKey !== queryString;

  const activeChips: [string, () => void][] = [];
  if (filters.q) activeChips.push([`Search: "${filters.q}"`, () => setFilters((f) => ({ ...f, q: "" }))]);
  if (filters.category) activeChips.push([`Category: ${filters.category}`, () => setFilters((f) => ({ ...f, category: "" }))]);
  if (filters.hub) activeChips.push([`Hub: ${filters.hub}`, () => setFilters((f) => ({ ...f, hub: "" }))]);
  if (filters.verifiedOnly) activeChips.push(["TrustSEAL Only", () => setFilters((f) => ({ ...f, verifiedOnly: false }))]);
  if (filters.unit) activeChips.push([`Unit: ${filters.unit}`, () => setFilters((f) => ({ ...f, unit: "" }))]);
  if (filters.brand) activeChips.push([`Brand: ${filters.brand}`, () => setFilters((f) => ({ ...f, brand: "" }))]);

  return (
    <div className="space-y-5">
      <div className="card card-body space-y-3">
        <h1>Search Wholesale Stock</h1>
        <form onSubmit={(e) => e.preventDefault()} className="flex gap-2">
          <input
            type="search"
            value={filters.q}
            onChange={(e) => setFilters((f) => ({ ...f, q: e.target.value }))}
            placeholder="Search wire, pipe, steel, brand, Nepali title or SKU..."
            className="input flex-1"
          />
        </form>
        {activeChips.length > 0 ? (
          <div className="flex flex-wrap gap-2">
            {activeChips.map(([label, clear]) => (
              <button
                key={label}
                type="button"
                onClick={clear}
                className="inline-flex items-center gap-1 rounded-full border border-sindoor/30 bg-sindoor/5 px-3 py-1 text-xs font-medium text-sindoor"
              >
                <span>{label}</span>
                <span>×</span>
              </button>
            ))}
          </div>
        ) : null}
      </div>

      <div className="grid gap-6 lg:grid-cols-[260px_1fr]">
        <FilterSidebar
          filters={filters}
          onChange={(patch) => setFilters((prev) => ({ ...prev, ...patch }))}
          onReset={() =>
            setFilters({
              q: "",
              category: "",
              hub: "",
              verifiedOnly: false,
              unit: "",
              brand: "",
              minNpr: "",
              maxNpr: "",
              maxMoq: "",
              sort: "relevance",
            })
          }
          categories={facets.categories}
          hubs={facets.hubs}
          brands={facets.brands}
          units={facets.units}
        />

        <div>
          {loading ? (
            <SkeletonGrid count={6} />
          ) : items.length === 0 ? (
            <div className="card card-body text-sm text-ink/60">
              No wholesale products matched your filters.
            </div>
          ) : (
            <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
              {items.map((item) => (
                <ProductCard key={item.product_id} product={item} />
              ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function SearchWithParams() {
  const sp = useSearchParams();
  const initialQ = sp.get("q") || "";
  const initialHub = sp.get("hub") || "";
  const initialCategory = sp.get("category") || "";
  return (
    <SearchInner
      key={`${initialQ}|${initialHub}|${initialCategory}`}
      initialQ={initialQ}
      initialHub={initialHub}
      initialCategory={initialCategory}
    />
  );
}

export default function SearchPage() {
  return (
    <Suspense fallback={<SkeletonGrid count={6} />}>
      <SearchWithParams />
    </Suspense>
  );
}
