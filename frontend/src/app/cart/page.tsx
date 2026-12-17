"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { Money } from "@/components/Money";
import { notifyCartUpdated } from "@/components/MarketplacePrimitives";
import { Button, ErrorNote, Note, Select } from "@/components/ui";
import { api } from "@/lib/api";
import type { BuyerAddress, CartResponse } from "@/lib/marketplace";
import { formatNprRange, formatPaisaToNpr, toPaisaString } from "@/lib/money";
import { useSession } from "@/lib/session";

export default function CartPage() {
  const session = useSession();
  const token = session?.token;
  const router = useRouter();

  const [cart, setCart] = useState<CartResponse | null>(null);
  const [addresses, setAddresses] = useState<BuyerAddress[]>([]);
  const [selectedAddrId, setSelectedAddrId] = useState<string>("");
  const [customAddress, setCustomAddress] = useState("");
  const [nonce, setNonce] = useState(0);
  const [loadedKey, setLoadedKey] = useState("");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    setNonce((n) => n + 1);
  }, []);

  useEffect(() => {
    if (!token) return;
    let active = true;
    Promise.all([
      api<CartResponse>("/market/cart", { token }),
      api<BuyerAddress[]>("/market/addresses", { token }).catch(() => []),
    ])
      .then(([c, a]) => {
        if (!active) return;
        setCart(c);
        setAddresses(a);
        const def = a.find((x) => x.is_default) ?? a[0];
        if (def) setSelectedAddrId((prev) => prev || String(def.id));
        setLoadedKey(`${token}|${nonce}`);
      })
      .catch((err) => {
        if (!active) return;
        setError(err instanceof Error ? err.message : String(err));
        setLoadedKey(`${token}|${nonce}`);
      });
    return () => {
      active = false;
    };
  }, [token, nonce]);

  const loading = Boolean(token) && loadedKey !== `${token}|${nonce}`;

  async function updateQty(itemId: number, qty: string) {
    if (!token) return;
    setBusy(`qty-${itemId}`);
    setError(null);
    try {
      const next = await api<CartResponse>(`/market/cart/items/${itemId}`, {
        method: "PATCH",
        token,
        body: { qty },
      });
      setCart(next);
      notifyCartUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  }

  async function removeItem(itemId: number) {
    if (!token) return;
    setBusy(`del-${itemId}`);
    setError(null);
    try {
      const next = await api<CartResponse>(`/market/cart/items/${itemId}`, {
        method: "DELETE",
        token,
      });
      setCart(next);
      notifyCartUpdated();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  }

  async function checkout(supplierTenantId?: number) {
    if (!token) return;
    setBusy(supplierTenantId ? `chk-${supplierTenantId}` : "chk-all");
    setError(null);
    try {
      const res = await api<{ orders: { id: number }[] }>("/market/cart/checkout", {
        method: "POST",
        token,
        body: {
          supplier_tenant_id: supplierTenantId ?? null,
          address_id: selectedAddrId ? Number(selectedAddrId) : null,
          delivery_address_text: customAddress.trim() || null,
        },
      });
      notifyCartUpdated();
      if (res.orders.length > 0) {
        router.push(`/orders/${res.orders[0].id}/track`);
      } else {
        await load();
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(null);
    }
  }

  if (!session) {
    return (
      <div className="card card-body max-w-md mx-auto space-y-3 text-center">
        <h1>Sign in to view your Bulk Cart</h1>
        <Link href="/login" className="btn btn-primary no-underline mx-auto">
          Sign in →
        </Link>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="kicker">Persistent B2B Cart</p>
          <h1>Wholesale Bulk Cart</h1>
        </div>
        <Link href="/" className="btn text-xs no-underline">
          + Continue Shopping
        </Link>
      </div>

      <ErrorNote error={error} />

      {cart && !cart.kyc_verified ? (
        <Note tone="error">
          Verify your 9-digit PAN KYC with the platform admin to unlock live slab totals and place wholesale orders.
        </Note>
      ) : null}

      {loading ? (
        <div className="h-48 animate-pulse rounded-lg bg-rule/40" />
      ) : !cart || cart.suppliers.length === 0 ? (
        <div className="card card-body space-y-3 text-center py-10">
          <p className="text-sm text-ink/65">Your bulk cart is empty.</p>
          <Link href="/" className="btn btn-primary mx-auto no-underline">
            Browse Wholesale Catalog →
          </Link>
        </div>
      ) : (
        <div className="grid gap-6 lg:grid-cols-[1fr_320px] lg:items-start">
          <div className="space-y-5">
            {cart.suppliers.map((grp) => {
              const waLines = grp.items
                .map((i) => `• ${i.qty} ${i.unit} × ${i.name} (${i.sku})`)
                .join("\n");
              const phoneDigits = grp.seller_phone.replace(/\D/g, "");
              const waPhone = phoneDigits.length <= 10 ? `977${phoneDigits}` : phoneDigits;
              const waHref = `https://wa.me/${waPhone}?text=${encodeURIComponent(
                `Namaste ${grp.seller_name}! Bulk inquiry from Himagiri Cart:\n${waLines}\nPlease confirm final dispatch & rate.`,
              )}`;

              return (
                <section key={grp.supplier_tenant_id} className="card overflow-hidden">
                  <header className="card-head bg-paper/70">
                    <div>
                      <Link href={`/sellers/${grp.seller_slug}`} className="font-semibold text-ink hover:text-sindoor">
                        {grp.seller_name}
                      </Link>
                      <p className="text-xs text-ink/55">{grp.items.length} line item(s)</p>
                    </div>
                    <div className="text-right">
                      <span className="kicker block">Supplier Subtotal</span>
                      <span className="text-sm font-bold tabular-nums">
                        {grp.subtotal_paisa !== null
                          ? formatPaisaToNpr(toPaisaString(grp.subtotal_paisa))
                          : "Verify PAN to see"}
                      </span>
                    </div>
                  </header>

                  <div className="divide-y divide-rule">
                    {grp.items.map((item) => (
                      <div key={item.id} className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 p-4 text-sm">
                        <div className="min-w-0 flex-1 space-y-1">
                          <Link href={`/products/${item.product_slug}`} className="block font-semibold text-ink hover:text-sindoor">
                            {item.name}
                          </Link>
                          <p className="text-xs text-ink/55">
                            SKU: {item.sku} · MOQ: {item.moq} {item.unit}{" "}
                            {!item.meets_moq ? (
                              <span className="text-sindoor font-semibold">(Below MOQ!)</span>
                            ) : null}
                          </p>
                          <p className="text-xs text-ink/70 tabular-nums">
                            Rate:{" "}
                            {item.unit_price_paisa !== null ? (
                              <Money paisa={item.unit_price_paisa} />
                            ) : (
                              formatNprRange(item.indicative_min_paisa, item.indicative_max_paisa)
                            )}{" "}
                            / {item.unit}
                          </p>
                        </div>

                        <div className="flex items-center justify-between gap-4 sm:shrink-0">
                          <div className="flex items-center gap-2">
                            <input
                              type="text"
                              defaultValue={item.qty}
                              aria-label={`Quantity for ${item.name}`}
                              onBlur={(e) => {
                                const next = e.target.value.trim();
                                if (next && next !== item.qty) updateQty(item.id, next);
                              }}
                              className="input w-24 font-mono text-xs tabular-nums"
                            />
                            <span className="text-xs text-ink/60">{item.unit}</span>
                          </div>

                          <div className="text-right space-y-1">
                            <p className="font-semibold tabular-nums">
                              {item.line_total_paisa !== null ? <Money paisa={item.line_total_paisa} /> : "—"}
                            </p>
                            <button
                              type="button"
                              disabled={busy === `del-${item.id}`}
                              onClick={() => removeItem(item.id)}
                              className="text-xs text-sindoor hover:underline"
                            >
                              Remove
                            </button>
                          </div>
                        </div>
                      </div>
                    ))}
                  </div>

                  <div className="flex flex-wrap items-center justify-between gap-2 border-t border-rule bg-paper/40 px-4 py-3">
                    <a
                      href={waHref}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="btn btn-ledger px-3 py-1.5 text-xs no-underline"
                    >
                      Send Cart on WhatsApp
                    </a>
                    <Button
                      type="button"
                      variant="primary"
                      disabled={busy !== null || !cart.kyc_verified}
                      onClick={() => checkout(grp.supplier_tenant_id)}
                      className="px-4 py-1.5 text-xs"
                    >
                      {busy === `chk-${grp.supplier_tenant_id}` ? "Placing..." : "Order from this Supplier"}
                    </Button>
                  </div>
                </section>
              );
            })}
          </div>

          <aside className="card card-body space-y-4 sticky top-20">
            <h2>Bulk Checkout Summary</h2>
            <div className="space-y-2 text-xs">
              <div className="flex justify-between">
                <span className="text-ink/60">Suppliers</span>
                <strong className="tabular-nums">{cart.suppliers.length}</strong>
              </div>
              <div className="flex justify-between">
                <span className="text-ink/60">Line items</span>
                <strong className="tabular-nums">{cart.total_items}</strong>
              </div>
              <div className="flex justify-between border-t border-rule pt-2 text-sm">
                <span>Grand Total</span>
                <strong className="tabular-nums">
                  {cart.grand_total_paisa !== null
                    ? formatPaisaToNpr(toPaisaString(cart.grand_total_paisa))
                    : "KYC Required"}
                </strong>
              </div>
            </div>

            <div className="space-y-2">
              <label className="field">
                <span className="field-label">Delivery Address</span>
                <Select
                  value={selectedAddrId}
                  onChange={(e) => setSelectedAddrId(e.target.value)}
                >
                  <option value="">Enter custom delivery note</option>
                  {addresses.map((a) => (
                    <option key={a.id} value={String(a.id)}>
                      {a.label} — {a.address_line}, {a.district}
                    </option>
                  ))}
                </Select>
              </label>
              {!selectedAddrId ? (
                <input
                  type="text"
                  value={customAddress}
                  onChange={(e) => setCustomAddress(e.target.value)}
                  placeholder="Delivery address / contact note"
                  className="input text-xs"
                />
              ) : null}
            </div>

            <Button
              type="button"
              variant="primary"
              className="w-full"
              disabled={busy !== null || !cart.kyc_verified}
              onClick={() => checkout()}
            >
              {busy === "chk-all" ? "Submitting Orders..." : "Place Bulk Order(s)"}
            </Button>
            <p className="text-[11px] text-ink/55">
              Multi-supplier carts automatically split into individual supplier purchase orders with server-verified slab pricing.
            </p>
          </aside>
        </div>
      )}
    </div>
  );
}
