"use client";

import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { Money } from "@/components/Money";
import { notifyCartUpdated, TrustSealBadge } from "@/components/MarketplacePrimitives";
import { Button, ErrorNote, Note } from "@/components/ui";
import { api } from "@/lib/api";
import { T, useLang } from "@/lib/lang";
import { canBuySession, mediaUrl, sellerLogoUrl, type ProductDetail } from "@/lib/marketplace";
import { calcLineTotalPaisa, formatNprRange, formatPaisaToNpr, parseQtyRational } from "@/lib/money";
import { useSession } from "@/lib/session";

function ProductDetailInner() {
  const params = useParams<{ slug: string }>();
  const slug = String(params?.slug || "");
  const router = useRouter();
  const session = useSession();
  const lang = useLang();
  const t = T[lang];

  const [detail, setDetail] = useState<ProductDetail | null>(null);
  const [loadedKey, setLoadedKey] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [activeImage, setActiveImage] = useState<number>(0);
  const [lightboxOpen, setLightboxOpen] = useState(false);

  const [unit, setUnit] = useState("piece");
  const [qty, setQty] = useState("1");
  const [addressText, setAddressText] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [okMsg, setOkMsg] = useState<string | null>(null);

  const reqKey = `${slug}|${session?.token ?? "anon"}`;

  useEffect(() => {
    let active = true;
    api<ProductDetail>(`/market/products/${encodeURIComponent(slug)}`, {
      token: session?.token,
    })
      .then((res) => {
        if (!active) return;
        setDetail(res);
        setUnit(res.default_unit);
        setQty(res.moq);
        setActiveImage(0);
        setError(null);
        setLoadedKey(reqKey);
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : "Product not found");
        setLoadedKey(reqKey);
      });
    return () => {
      active = false;
    };
  }, [slug, session?.token, reqKey]);

  const loading = loadedKey !== reqKey;

  if (loading) {
    return (
      <div className="grid gap-6 lg:grid-cols-2 animate-pulse">
        <div className="aspect-[4/3] rounded-lg bg-rule/50" />
        <div className="space-y-4">
          <div className="h-6 w-3/4 rounded bg-rule/70" />
          <div className="h-24 rounded bg-rule/50" />
          <div className="h-32 rounded bg-rule/50" />
        </div>
      </div>
    );
  }

  if (!detail) {
    return (
      <div className="space-y-4">
        <ErrorNote error={error ?? "Product not found"} />
        <Link href="/" className="btn no-underline">
          ← Back to marketplace
        </Link>
      </div>
    );
  }

  const canBuy = canBuySession(session);
  const isOwn = session?.tenant?.id === detail.supplier_tenant_id;
  const parsedQty = parseQtyRational(qty);
  const parsedMoq = parseQtyRational(detail.moq);
  const meetsMoq =
    parsedQty !== null &&
    parsedMoq !== null &&
    parsedQty.num * parsedMoq.den >= parsedMoq.num * parsedQty.den;

  // Match applicable wholesale slab using exact BigInt comparison
  const matchingSlabs = detail.slabs.filter((s) => s.unit === unit);
  let activeSlab = matchingSlabs[0] ?? null;
  if (parsedQty) {
    for (const slab of matchingSlabs) {
      if (parsedQty.num * BigInt(slab.min_qty_den) >= BigInt(slab.min_qty_num) * parsedQty.den) {
        activeSlab = slab;
      }
    }
  }
  const estimatedTotalPaisa =
    activeSlab && parsedQty ? calcLineTotalPaisa(qty, activeSlab.price_paisa) : null;

  async function addToCart() {
    if (!session) {
      router.push("/login");
      return;
    }
    if (!detail) return;
    setBusy("cart");
    setError(null);
    setOkMsg(null);
    try {
      await api("/market/cart/items", {
        method: "POST",
        token: session.token,
        body: { product_id: detail.product_id, unit, qty },
      });
      notifyCartUpdated();
      setOkMsg(`Added ${qty} ${unit} to your bulk cart.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  }

  async function placeDirectOrder() {
    if (!session) {
      router.push("/login");
      return;
    }
    if (!detail) return;
    setBusy("order");
    setError(null);
    setOkMsg(null);
    try {
      const ord = await api<{ id: number }>("/market/orders/direct", {
        method: "POST",
        token: session.token,
        body: {
          product_id: detail.product_id,
          unit,
          qty,
          delivery_address_text: addressText.trim() || null,
        },
      });
      router.push(`/orders/${ord.id}/track`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  }

  async function buyOnWhatsApp() {
    if (!detail) return;
    setBusy("wa");
    setError(null);
    try {
      const res = await api<{ whatsapp_url: string; inquiry_code: string }>(
        "/market/whatsapp-inquiries",
        {
          method: "POST",
          token: session?.token,
          body: {
            product_id: detail.product_id,
            unit,
            qty,
            price_ref_paisa: activeSlab?.price_paisa ?? detail.indicative_min_paisa,
          },
        },
      );
      window.open(res.whatsapp_url, "_blank", "noopener,noreferrer");
      setOkMsg(`WhatsApp inquiry #${res.inquiry_code} logged with seller.`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  }

  const mainImageId = detail.image_ids[activeImage] ?? null;

  return (
    <div className="space-y-6 pb-14 sm:pb-0">
      <div className="flex flex-wrap items-center gap-2 text-xs text-ink/60">
        <Link href="/" className="hover:text-sindoor">Marketplace</Link>
        <span>/</span>
        <Link href={`/categories/${detail.category}`} className="hover:text-sindoor capitalize">
          {detail.category}
        </Link>
        <span>/</span>
        <span className="text-ink font-medium">{detail.sku}</span>
      </div>

      <div className="grid gap-6 lg:grid-cols-2 lg:items-start">
        {/* Left: Multi-photo Gallery + Click-to-Zoom Lightbox */}
        <div className="min-w-0 space-y-3">
          <button
            type="button"
            aria-label={`Open full-size photo of ${detail.name}`}
            onClick={() => mainImageId && setLightboxOpen(true)}
            className="card block w-full overflow-hidden aspect-[4/3] bg-paper text-left cursor-zoom-in"
          >
            {mainImageId ? (
              // eslint-disable-next-line @next/next/no-img-element
              <img
                src={mediaUrl(mainImageId)}
                alt={detail.name}
                className="h-full w-full object-cover"
              />
            ) : (
              <div className="flex h-full w-full items-center justify-center text-sm text-ink/45">
                No product photo uploaded yet
              </div>
            )}
          </button>

          {detail.image_ids.length > 1 ? (
            <div className="flex gap-2 overflow-x-auto pb-1">
              {detail.image_ids.map((id, idx) => (
                <button
                  key={id}
                  type="button"
                  aria-label={`View photo ${idx + 1} of ${detail.image_ids.length} for ${detail.name}`}
                  aria-pressed={idx === activeImage}
                  onClick={() => setActiveImage(idx)}
                  className={`h-16 w-20 shrink-0 overflow-hidden rounded-md border-2 ${
                    idx === activeImage ? "border-sindoor" : "border-rule"
                  }`}
                >
                  {/* eslint-disable-next-line @next/next/no-img-element */}
                  <img src={mediaUrl(id)} alt="" className="h-full w-full object-cover" />
                </button>
              ))}
            </div>
          ) : null}

          {/* Technical Specifications */}
          <div className="card card-body space-y-2">
            <p className="kicker">Product Specifications</p>
            <dl className="grid grid-cols-2 gap-x-4 gap-y-2 text-xs">
              <div className="min-w-0 border-b border-rule/60 pb-1">
                <dt className="text-ink/55">SKU</dt>
                <dd className="break-words font-mono font-medium text-ink">{detail.sku}</dd>
              </div>
              {detail.brand ? (
                <div className="min-w-0 border-b border-rule/60 pb-1">
                  <dt className="text-ink/55">Brand</dt>
                  <dd className="break-words font-medium text-ink">{detail.brand}</dd>
                </div>
              ) : null}
              {detail.hsn_code ? (
                <div className="min-w-0 border-b border-rule/60 pb-1">
                  <dt className="text-ink/55">HSN Code</dt>
                  <dd className="break-words font-mono font-medium text-ink">{detail.hsn_code}</dd>
                </div>
              ) : null}
              {Object.entries(detail.specs_json).map(([k, v]) => (
                <div key={k} className="min-w-0 border-b border-rule/60 pb-1">
                  <dt className="text-ink/55 capitalize">{k.replace(/_/g, " ")}</dt>
                  <dd className="break-words font-medium text-ink">{String(v)}</dd>
                </div>
              ))}
            </dl>
          </div>
        </div>

        {/* Right: Pricing Slabs, Seller Card & Instant Order Actions */}
        <div className="min-w-0 space-y-4">
          <div className="card card-body space-y-3">
            <div className="flex flex-wrap items-center gap-2">
              {detail.trust_seal ? <TrustSealBadge /> : null}
              <span className="badge border-rule text-ink/75">{detail.hub_name}</span>
              {detail.is_festival_deal ? (
                <span className="badge border-sindoor/40 bg-sindoor/5 text-sindoor">
                  {detail.festival_tag || "Festival Deal"}
                </span>
              ) : null}
            </div>

            <div>
              <h1>{lang === "np" && detail.title_np ? detail.title_np : detail.name}</h1>
              {detail.title_np ? (
                <p className="mt-1 text-sm text-ink/60">
                  {lang === "np" ? detail.name : detail.title_np}
                </p>
              ) : null}
            </div>

            <div className="rounded-md bg-paper p-3 space-y-1">
              <p className="kicker">Indicative Market Band</p>
              <p className="text-xl font-bold tabular-nums text-ink">
                {formatNprRange(detail.indicative_min_paisa, detail.indicative_max_paisa)}
                <span className="ml-1 text-xs font-normal text-ink/60">/ {detail.default_unit}</span>
              </p>
              <p className="text-xs text-ink/65">
                Minimum Order Quantity (MOQ):{" "}
                <strong className="tabular-nums text-ink">{detail.moq} {detail.default_unit}</strong>
              </p>
            </div>

            {/* Wholesale Slabs or KYC Gate */}
            {detail.price_gated ? (
              <div className="rounded-xl border border-[#f59e0b]/40 bg-[#fffbeb] p-4 space-y-2.5 text-xs">
                <p className="font-bold text-ink">{t.verifyPanHint}</p>
                <div className="flex flex-wrap gap-2">
                  {!session ? (
                    <>
                      <Link href="/login" className="btn btn-primary rounded-full px-4 py-1.5 text-xs no-underline">
                        Sign in to Unlock
                      </Link>
                      <Link href="/signup" className="btn rounded-full px-4 py-1.5 text-xs no-underline">
                        Verify PAN / Sign up
                      </Link>
                    </>
                  ) : (
                    <Link href="/dashboard" className="btn btn-primary rounded-full px-4 py-1.5 text-xs no-underline">
                      Check PAN KYC Status →
                    </Link>
                  )}
                </div>
              </div>
            ) : detail.slabs.length > 0 ? (
              <div className="space-y-2">
                <p className="kicker">Wholesale MOQ Tier Slabs (Click a tier to apply qty)</p>
                <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
                  {detail.slabs.map((slab) => {
                    const selected = activeSlab?.id === slab.id;
                    return (
                      <button
                        key={slab.id}
                        type="button"
                        onClick={() => {
                          setUnit(slab.unit);
                          setQty(slab.min_qty);
                        }}
                        className={`min-w-0 rounded-xl border-2 p-2.5 text-left transition-all cursor-pointer ${
                          selected
                            ? "border-sindoor bg-[#fff7ed] shadow-xs"
                            : "border-rule bg-white hover:border-sindoor/40"
                        }`}
                      >
                        <p className="text-[11px] font-semibold text-ink/60 tabular-nums">
                          ≥ {slab.min_qty} {slab.unit}
                        </p>
                        <p className="mt-1 text-sm sm:text-base font-extrabold tabular-nums text-sindoor">
                          <Money paisa={slab.price_paisa} />
                        </p>
                      </button>
                    );
                  })}
                </div>
              </div>
            ) : null}

            {/* Interactive Quantity & BigInt Calculator */}
            <div className="space-y-3 border-t border-rule pt-4">
              <div className="grid gap-3 sm:grid-cols-2">
                <div className="field">
                  <span className="field-label">Quantity ({unit})</span>
                  <div className="flex items-center rounded-lg border border-rule bg-white overflow-hidden">
                    <button
                      type="button"
                      aria-label="Decrease quantity"
                      onClick={() => {
                        const n = Number(qty);
                        const minQ = Number(detail.moq) || 1;
                        if (Number.isFinite(n)) setQty(String(Math.max(minQ, Math.floor(n) - 1)));
                      }}
                      className="px-3 py-2 text-sm font-bold text-ink/70 hover:bg-paper cursor-pointer"
                    >
                      −
                    </button>
                    <input
                      type="text"
                      aria-label="Order quantity"
                      value={qty}
                      onChange={(e) => setQty(e.target.value)}
                      className="w-full text-center font-mono text-sm font-semibold tabular-nums outline-none py-2"
                    />
                    <button
                      type="button"
                      aria-label="Increase quantity"
                      onClick={() => {
                        const n = Number(qty);
                        if (Number.isFinite(n)) setQty(String(Math.floor(n) + 1));
                      }}
                      className="px-3 py-2 text-sm font-bold text-ink/70 hover:bg-paper cursor-pointer"
                    >
                      +
                    </button>
                  </div>
                </div>
                <div className="rounded-xl border border-rule bg-paper px-3.5 py-2">
                  <span className="field-label">Exact Estimate</span>
                  <p className="mt-0.5 text-lg font-extrabold tabular-nums text-sindoor">
                    {estimatedTotalPaisa !== null
                      ? formatPaisaToNpr(estimatedTotalPaisa)
                      : detail.indicative_min_paisa
                        ? "Confirm on WhatsApp / KYC"
                        : "—"}
                  </p>
                </div>
              </div>

              {!meetsMoq && parsedQty ? (
                <p className="text-xs font-medium text-sindoor">
                  Minimum quantity is {detail.moq} {detail.default_unit}.
                </p>
              ) : null}

              {canBuy && !isOwn ? (
                <label className="field">
                  <span className="field-label">Delivery note / site address (optional)</span>
                  <input
                    type="text"
                    value={addressText}
                    onChange={(e) => setAddressText(e.target.value)}
                    placeholder="e.g. Kalanki Godown, Kathmandu"
                    className="input"
                  />
                </label>
              ) : null}

              <ErrorNote error={error} />
              {okMsg ? <Note tone="ok">{okMsg}</Note> : null}

              <div className="grid gap-2.5 sm:grid-cols-2">
                <Button
                  type="button"
                  variant="primary"
                  className="rounded-full py-2.5 cursor-pointer"
                  disabled={busy !== null || !meetsMoq || isOwn}
                  onClick={placeDirectOrder}
                >
                  {busy === "order" ? "Placing Order..." : "Buy Bulk Now"}
                </Button>
                <Button
                  type="button"
                  variant="ledger"
                  className="rounded-full py-2.5 cursor-pointer"
                  disabled={busy !== null}
                  onClick={buyOnWhatsApp}
                >
                  {busy === "wa" ? "Opening WhatsApp..." : t.buyWa}
                </Button>
              </div>
              {canBuy && !isOwn ? (
                <Button
                  type="button"
                  className="w-full rounded-full py-2.5 cursor-pointer"
                  disabled={busy !== null || !meetsMoq}
                  onClick={addToCart}
                >
                  {busy === "cart" ? "Adding..." : t.addToCart}
                </Button>
              ) : null}
            </div>

            <div className="border-t border-rule pt-3 text-xs text-ink/65 space-y-1">
              <p>
                <strong>Delivery &amp; Tax Disclosure:</strong>{" "}
                {(() => {
                  const note = (
                    detail.delivery_note ||
                    "Dispatched via LTL pooled corridor truck with VCTS compliance."
                  ).trim();
                  return note.endsWith(".") ? note : `${note}.`;
                })()}{" "}
                Official VAT invoices issue in Tally/BUSY by the supplier.
              </p>
              <p>
                <strong>Himagiri Suraksha:</strong> Immutable document hash chain &amp; Photo+OTP POD verified delivery.
              </p>
            </div>
          </div>

          {/* Seller Card */}
          <div className="card card-body flex items-center justify-between gap-3">
            <div className="flex items-center gap-3 min-w-0 flex-1">
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={sellerLogoUrl(detail.seller_slug)}
                alt={detail.seller_name}
                onError={(e) => {
                  (e.currentTarget as HTMLImageElement).style.display = "none";
                }}
                className="h-12 w-12 rounded-lg border border-rule object-cover shrink-0 bg-paper"
              />
              <div className="min-w-0">
                <p className="truncate font-semibold text-ink">{detail.seller_name}</p>
                <p className="text-xs text-ink/60">
                  {detail.hub_name} · {detail.response_rate_pct}% response rate
                </p>
              </div>
            </div>
            <Link href={`/sellers/${detail.seller_slug}`} className="btn px-3 py-1.5 text-xs shrink-0 no-underline">
              Visit Store →
            </Link>
          </div>
        </div>
      </div>

      {/* Sticky Mobile Action Bar */}
      <div className="fixed inset-x-0 bottom-[52px] z-20 flex gap-2 border-t border-rule bg-white/95 p-2 backdrop-blur sm:hidden">
        <button
          type="button"
          disabled={busy !== null || !meetsMoq || isOwn}
          onClick={placeDirectOrder}
          className="btn btn-primary flex-1 rounded-full py-2 text-xs"
        >
          Buy Bulk
        </button>
        <button
          type="button"
          disabled={busy !== null}
          onClick={buyOnWhatsApp}
          className="btn btn-ledger flex-1 rounded-full py-2 text-xs"
        >
          WhatsApp
        </button>
      </div>

      {/* Lightbox Modal */}
      {lightboxOpen && mainImageId ? (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-ink/80 p-4"
          onClick={() => setLightboxOpen(false)}
        >
          <div className="relative max-h-[90vh] max-w-4xl">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={mediaUrl(mainImageId)} alt={detail.name} className="max-h-[85vh] rounded-lg bg-white object-contain" />
            <button
              type="button"
              onClick={() => setLightboxOpen(false)}
              className="btn absolute right-2 top-2 px-3 py-1 text-xs"
            >
              Close
            </button>
          </div>
        </div>
      ) : null}
    </div>
  );
}

export default function ProductDetailPage() {
  return (
    <Suspense fallback={<div className="h-96 animate-pulse rounded-lg bg-rule/40" />}>
      <ProductDetailInner />
    </Suspense>
  );
}
