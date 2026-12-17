"use client";

import Link from "next/link";
import { useCallback, useEffect, useState } from "react";

import { Money } from "@/components/Money";
import { Button, ErrorNote, Field, Input, Note, Section, Select } from "@/components/ui";
import { api } from "@/lib/api";
import { mediaUrl, type TradeHub } from "@/lib/marketplace";
import { parseNprToPaisa } from "@/lib/money";
import { useSession } from "@/lib/session";

type SellerProductRow = {
  id: number;
  sku: string;
  slug: string | null;
  name: string;
  title_np: string | null;
  category: string;
  brand: string | null;
  default_unit: string;
  moq: string;
  indicative_min_paisa: number | null;
  indicative_max_paisa: number | null;
  is_published: boolean;
  primary_image_id: number | null;
  images: { id: number; sort_order: number; is_primary: boolean }[];
  slabs: { id: number; unit: string; min_qty: string; price_paisa: number }[];
};

export default function SellerListingsPage() {
  const session = useSession();
  const token = session?.token;

  const [hubs, setHubs] = useState<TradeHub[]>([]);
  const [products, setProducts] = useState<SellerProductRow[]>([]);
  const [slug, setSlug] = useState("");
  const [hubSlug, setHubSlug] = useState("birgunj");
  const [deliveryNote, setDeliveryNote] = useState("");

  // New/Edit product form
  const [sku, setSku] = useState("");
  const [name, setName] = useState("");
  const [titleNp, setTitleNp] = useState("");
  const [category, setCategory] = useState("wires");
  const [brand, setBrand] = useState("");
  const [unit, setUnit] = useState("coil");
  const [moq, setMoq] = useState("10");
  const [minNpr, setMinNpr] = useState("2400");
  const [maxNpr, setMaxNpr] = useState("2600");
  const [slabPriceNpr, setSlabPriceNpr] = useState("2500");

  const [nonce, setNonce] = useState(0);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [okMsg, setOkMsg] = useState<string | null>(null);

  const load = useCallback(async () => {
    setNonce((n) => n + 1);
  }, []);

  useEffect(() => {
    api<TradeHub[]>("/market/hubs").then(setHubs).catch(() => {});
    if (!token) return;
    let active = true;
    Promise.all([
      api<{ configured: boolean; slug?: string; trade_hub_slug?: string; delivery_note?: string }>("/market/sellers/me/profile", { token }),
      api<SellerProductRow[]>("/market/sellers/products", { token }),
    ])
      .then(([prof, prods]) => {
        if (!active) return;
        if (prof.configured) {
          setSlug(prof.slug || "");
          setHubSlug(prof.trade_hub_slug || "birgunj");
          setDeliveryNote(prof.delivery_note || "");
        }
        setProducts(prods);
      })
      .catch((err) => {
        if (active) setError(err instanceof Error ? err.message : String(err));
      });
    return () => {
      active = false;
    };
  }, [token, nonce]);

  async function saveProfile(e: React.FormEvent) {
    e.preventDefault();
    if (!token) return;
    setBusy("profile");
    setError(null);
    setOkMsg(null);
    try {
      await api("/market/sellers/profile", {
        method: "PUT",
        token,
        body: { slug, trade_hub_slug: hubSlug, delivery_note: deliveryNote, is_published: true },
      });
      setOkMsg("Storefront profile saved.");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  }

  async function saveProduct(e: React.FormEvent) {
    e.preventDefault();
    if (!token) return;
    setBusy("product");
    setError(null);
    setOkMsg(null);
    try {
      const minP = Number(parseNprToPaisa(minNpr));
      const maxP = Number(parseNprToPaisa(maxNpr));
      const slabP = Number(parseNprToPaisa(slabPriceNpr));
      await api("/market/sellers/products", {
        method: "POST",
        token,
        body: {
          sku,
          name,
          title_np: titleNp,
          category,
          brand,
          default_unit: unit,
          moq,
          indicative_min_paisa: minP,
          indicative_max_paisa: maxP,
          is_published: true,
          slabs: [{ unit, min_qty: moq, price_paisa: slabP }],
        },
      });
      setSku("");
      setName("");
      setTitleNp("");
      setOkMsg("Product saved & published to marketplace.");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  }

  async function uploadPhoto(productId: number, file: File | null) {
    if (!token || !file) return;
    setBusy(`up-${productId}`);
    setError(null);
    try {
      const fd = new FormData();
      fd.append("file", file);
      await api(`/market/sellers/products/${productId}/images`, {
        method: "POST",
        token,
        formData: fd,
      });
      setOkMsg("Photo uploaded cleanly.");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  }

  async function setPrimary(productId: number, imageId: number) {
    if (!token) return;
    await api(`/market/sellers/products/${productId}/images/${imageId}/primary`, { method: "PATCH", token });
    await load();
  }

  async function deleteImage(productId: number, imageId: number) {
    if (!token) return;
    await api(`/market/sellers/products/${productId}/images/${imageId}`, { method: "DELETE", token });
    await load();
  }

  if (!session) {
    return (
      <div className="card card-body max-w-md mx-auto text-center space-y-3">
        <h1>Sign in as a verified seller</h1>
        <Link href="/login" className="btn btn-primary no-underline mx-auto">Sign in</Link>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="kicker">Seller Storefront CMS</p>
          <h1>Listings, Slabs &amp; Product Photos</h1>
        </div>
        <div className="flex gap-2">
          <Link href="/seller/inquiries" className="btn text-xs no-underline">WhatsApp Inquiries</Link>
          <Link href="/seller/subscription" className="btn text-xs no-underline">Plans &amp; PSP</Link>
        </div>
      </div>

      <ErrorNote error={error} />
      {okMsg ? <Note tone="ok">{okMsg}</Note> : null}

      <Section title="Public Storefront Settings">
        <form onSubmit={saveProfile} className="grid gap-3 sm:grid-cols-3">
          <Field label="Storefront URL Slug">
            <Input value={slug} onChange={(e) => setSlug(e.target.value)} placeholder="my-hardware-hub" required />
          </Field>
          <Field label="Trade Hub">
            <Select value={hubSlug} onChange={(e) => setHubSlug(e.target.value)}>
              {hubs.map((h) => (
                <option key={h.slug} value={h.slug}>{h.name}</option>
              ))}
            </Select>
          </Field>
          <Field label="Dispatch Note">
            <Input value={deliveryNote} onChange={(e) => setDeliveryNote(e.target.value)} placeholder="Same-day Birgunj dispatch" />
          </Field>
          <div className="sm:col-span-3">
            <Button type="submit" variant="primary" disabled={busy === "profile"}>
              {busy === "profile" ? "Saving..." : "Save Storefront Profile"}
            </Button>
          </div>
        </form>
      </Section>

      <Section title="Add / Update Marketplace Listing">
        <form onSubmit={saveProduct} className="grid gap-3 sm:grid-cols-4">
          <Field label="SKU"><Input value={sku} onChange={(e) => setSku(e.target.value)} placeholder="WIRE-25" required /></Field>
          <div className="sm:col-span-2">
            <Field label="English Product Name"><Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Rathi FR Wire 2.5 sqmm" required /></Field>
          </div>
          <Field label="Nepali Title (नेपाली)"><Input value={titleNp} onChange={(e) => setTitleNp(e.target.value)} placeholder="तामाको तार" /></Field>
          <Field label="Category">
            <Select value={category} onChange={(e) => setCategory(e.target.value)}>
              <option value="wires">Wires &amp; Cables</option>
              <option value="pipes">Pipes &amp; Fittings</option>
              <option value="steel">TMT Steel &amp; Hardware</option>
              <option value="switchgear">Switchgear</option>
              <option value="fasteners">Fasteners</option>
              <option value="electricals">Electricals</option>
            </Select>
          </Field>
          <Field label="Brand"><Input value={brand} onChange={(e) => setBrand(e.target.value)} placeholder="Rathi" /></Field>
          <Field label="Unit">
            <Select value={unit} onChange={(e) => setUnit(e.target.value)}>
              {["coil", "piece", "kg", "bundle", "bora", "carton", "foot"].map((u) => (
                <option key={u} value={u}>{u}</option>
              ))}
            </Select>
          </Field>
          <Field label="MOQ"><Input value={moq} onChange={(e) => setMoq(e.target.value)} required /></Field>
          <Field label="Min Indicative NPR"><Input value={minNpr} onChange={(e) => setMinNpr(e.target.value)} /></Field>
          <Field label="Max Indicative NPR"><Input value={maxNpr} onChange={(e) => setMaxNpr(e.target.value)} /></Field>
          <Field label="MOQ Slab Price (NPR)"><Input value={slabPriceNpr} onChange={(e) => setSlabPriceNpr(e.target.value)} required /></Field>
          <div className="sm:col-span-4">
            <Button type="submit" variant="primary" disabled={busy === "product"}>
              {busy === "product" ? "Publishing..." : "Publish Product & Slab"}
            </Button>
          </div>
        </form>
      </Section>

      <Section title={`Your Marketplace Catalog (${products.length})`}>
        <div className="space-y-4">
          {products.map((p) => (
            <div key={p.id} className="rounded-lg border border-rule p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <span className="font-mono text-xs text-ink/55">{p.sku}</span>
                  <h3 className="font-semibold text-ink">{p.name}</h3>
                  <p className="text-xs text-ink/60">
                    MOQ: {p.moq} {p.default_unit} ·{" "}
                    {p.slabs.map((s) => (
                      <span key={s.id} className="mr-2">
                        ≥{s.min_qty}: <Money paisa={s.price_paisa} />
                      </span>
                    ))}
                  </p>
                </div>
                {p.slug ? (
                  <Link href={`/products/${p.slug}`} className="btn px-2.5 py-1 text-xs no-underline">
                    Preview Live Card →
                  </Link>
                ) : null}
              </div>

              {/* Multi-Photo Uploader (max 5 JPEG/PNG/WebP, 5 MB) */}
              <div className="flex flex-wrap items-center gap-3">
                {p.images.map((im) => (
                  <div key={im.id} className="relative w-24 rounded-md border border-rule bg-paper p-1 text-center text-[10px]">
                    {/* eslint-disable-next-line @next/next/no-img-element */}
                    <img src={mediaUrl(im.id)} alt="" className="h-16 w-full rounded object-cover" />
                    <div className="mt-1 flex justify-between gap-1">
                      <button
                        type="button"
                        onClick={() => setPrimary(p.id, im.id)}
                        className={im.is_primary ? "font-bold text-ledger" : "text-ink/65 hover:underline"}
                      >
                        {im.is_primary ? "Primary" : "Make 1st"}
                      </button>
                      <button type="button" onClick={() => deleteImage(p.id, im.id)} className="text-sindoor hover:underline">
                        Del
                      </button>
                    </div>
                  </div>
                ))}

                {p.images.length < 5 ? (
                  <label className="flex h-20 w-36 cursor-pointer flex-col items-center justify-center rounded-md border border-dashed border-ink/30 bg-paper px-2 text-center text-[11px] text-ink/70 hover:border-sindoor">
                    <span>{busy === `up-${p.id}` ? "Uploading..." : "+ Upload Photo"}</span>
                    <span className="text-[10px] text-ink/50">{p.images.length}/5 (5 MB max)</span>
                    <input
                      type="file"
                      accept="image/png,image/jpeg,image/webp"
                      className="hidden"
                      onChange={(e) => uploadPhoto(p.id, e.target.files?.[0] ?? null)}
                    />
                  </label>
                ) : null}
              </div>
            </div>
          ))}
        </div>
      </Section>
    </div>
  );
}
