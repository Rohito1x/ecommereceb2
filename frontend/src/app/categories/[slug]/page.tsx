"use client";

import { useParams } from "next/navigation";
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

function CategoryBrowseInner({ slug }: { slug: string }) {
  const [filters, setFilters] = useState<FilterState>({
    q: "",
    category: slug,
    hub: "",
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
    api<FacetsPayload>(`/market/filters?category=${encodeURIComponent(slug)}`)
      .then(setFacets)
      .catch(() => {});
  }, [slug]);

  const qs = new URLSearchParams();
  qs.set("category", slug);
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
  const catInfo = facets.categories.find((c) => c.slug === slug);

  const activeChips: [string, () => void][] = [];
  if (filters.hub) activeChips.push([`Hub: ${filters.hub}`, () => setFilters((f) => ({ ...f, hub: "" }))]);
  if (filters.verifiedOnly) activeChips.push(["TrustSEAL Only", () => setFilters((f) => ({ ...f, verifiedOnly: false }))]);
  if (filters.unit) activeChips.push([`Unit: ${filters.unit}`, () => setFilters((f) => ({ ...f, unit: "" }))]);
  if (filters.brand) activeChips.push([`Brand: ${filters.brand}`, () => setFilters((f) => ({ ...f, brand: "" }))]);
  if (filters.minNpr || filters.maxNpr) {
    activeChips.push([`NPR ${filters.minNpr || 0}–${filters.maxNpr || "∞"}`, () => setFilters((f) => ({ ...f, minNpr: "", maxNpr: "" }))]);
  }
  if (filters.maxMoq) activeChips.push([`MOQ ≤ ${filters.maxMoq}`, () => setFilters((f) => ({ ...f, maxMoq: "" }))]);

  return (
    <div className="space-y-5">
      <div className="card card-body space-y-1">
        <p className="kicker">Category Catalog</p>
        <h1>{catInfo ? `${catInfo.name} (${catInfo.name_np})` : slug}</h1>
        {catInfo?.description ? <p className="text-sm text-ink/65">{catInfo.description}</p> : null}
      </div>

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

      <div className="grid gap-6 lg:grid-cols-[260px_1fr]">
        <FilterSidebar
          filters={filters}
          onChange={(patch) => setFilters((prev) => ({ ...prev, ...patch }))}
          onReset={() =>
            setFilters({
              q: "",
              category: slug,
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
          hideCategory
        />

        <div>
          {loading ? (
            <SkeletonGrid count={6} />
          ) : items.length === 0 ? (
            <div className="card card-body text-sm text-ink/60">
              No wholesale items matched these filters.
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

function CategoryWithParams() {
  const params = useParams<{ slug: string }>();
  const slug = String(params?.slug || "");
  return <CategoryBrowseInner key={slug} slug={slug} />;
}

export default function CategoryPage() {
  return (
    <Suspense fallback={<SkeletonGrid count={6} />}>
      <CategoryWithParams />
    </Suspense>
  );
}
