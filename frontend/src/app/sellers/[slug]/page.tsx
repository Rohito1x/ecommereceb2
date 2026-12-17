"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { ProductCard, SkeletonGrid, TrustSealBadge } from "@/components/MarketplacePrimitives";
import { ErrorNote } from "@/components/ui";
import { api } from "@/lib/api";
import { sellerLogoUrl, type MarketCard } from "@/lib/marketplace";

type SellerStorefront = {
  tenant_id: number;
  slug: string;
  name: string;
  phone: string;
  trust_seal: boolean;
  response_rate_pct: number;
  delivery_note: string;
  hub_slug: string;
  hub_name: string;
  has_logo: boolean;
  products: MarketCard[];
};

function SellerInner() {
  const params = useParams<{ slug: string }>();
  const slug = String(params?.slug || "");
  const [seller, setSeller] = useState<SellerStorefront | null>(null);
  const [loadedSlug, setLoadedSlug] = useState("");
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    api<SellerStorefront>(`/market/sellers/${encodeURIComponent(slug)}`)
      .then((res) => {
        if (active) {
          setSeller(res);
          setLoadedSlug(slug);
        }
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Seller not found");
          setLoadedSlug(slug);
        }
      });
    return () => {
      active = false;
    };
  }, [slug]);

  const loading = loadedSlug !== slug;

  if (loading) return <SkeletonGrid count={6} />;
  if (!seller) {
    return (
      <div className="space-y-4">
        <ErrorNote error={error ?? "Seller storefront not found"} />
        <Link href="/" className="btn no-underline">
          ← Back to marketplace
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <section className="card card-body flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-4">
          {seller.has_logo ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img
              src={sellerLogoUrl(seller.slug)}
              alt={seller.name}
              className="h-16 w-16 rounded-lg border border-rule object-cover bg-paper"
            />
          ) : null}
          <div className="space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <h1>{seller.name}</h1>
              {seller.trust_seal ? <TrustSealBadge /> : null}
            </div>
            <p className="text-xs text-ink/65">
              {seller.hub_name} · {seller.response_rate_pct}% response rate
              {seller.delivery_note ? ` · ${seller.delivery_note}` : ""}
            </p>
          </div>
        </div>
        <Link href="/rfq" className="btn btn-primary text-xs no-underline">
          Request Quote (RFQ)
        </Link>
      </section>

      <section className="space-y-3">
        <h2>Catalog ({seller.products.length} items)</h2>
        {seller.products.length === 0 ? (
          <div className="card card-body text-sm text-ink/60">No published items yet.</div>
        ) : (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {seller.products.map((item) => (
              <ProductCard key={item.product_id} product={item} />
            ))}
          </div>
        )}
      </section>
    </div>
  );
}

export default function SellerPage() {
  return (
    <Suspense fallback={<SkeletonGrid count={6} />}>
      <SellerInner />
    </Suspense>
  );
}
