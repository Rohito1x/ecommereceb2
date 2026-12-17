"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMemo, useState } from "react";

import { IconCart, IconCheck, IconSearch, IconStore } from "@/components/Icons";
import { Money } from "@/components/Money";
import {
  Button,
  Empty,
  ErrorNote,
  Field,
  Input,
  Note,
  Section,
  SignInPrompt,
  Textarea,
} from "@/components/ui";
import { api } from "@/lib/api";
import { calcLineTotalPaisa, parseQtyRational } from "@/lib/money";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

type Product = {
  id: number;
  sku: string;
  name: string;
  category: string;
  units: { unit: string; per_base: string }[];
  prices: { tier: string; unit: string; price_paisa: number }[];
};

type BuyerRow = {
  product_id: number;
  sku: string;
  name: string;
  category: string;
  unit: string;
  price_paisa: number;
};

type Supplier = { id: number; name: string };
type ImportReport = { mode: string; rows_ok: number; errors: Record<string, unknown>[] };

type CartLine = {
  product_id: number;
  sku: string;
  name: string;
  unit: string;
  qty: string;
  price_paisa: number;
};

const SAMPLE_CSV = `sku,name,category,unit,units_per_base,tier,price_npr
FR-PVC-2.5,FR PVC Copper Wire 2.5 sqmm (90 m coil),wires,coil,90,Gold,4850.00
FR-PVC-2.5,FR PVC Copper Wire 2.5 sqmm (90 m coil),wires,coil,90,Standard,5150.00
TMT-12MM,TMT Steel Rod 12 mm (Fe-500D),steel,kg,1,Gold,92.50
TMT-12MM,TMT Steel Rod 12 mm (Fe-500D),steel,kg,1,Standard,95.00`;

function gcdBigInt(a: bigint, b: bigint): bigint {
  let x = a < 0n ? -a : a;
  let y = b < 0n ? -b : b;
  while (y !== 0n) {
    const t = x % y;
    x = y;
    y = t;
  }
  return x || 1n;
}

function addRationalStrings(a: string, b: string): string {
  const ra = parseQtyRational(a);
  const rb = parseQtyRational(b);
  if (!ra || !rb) return b;
  const num = ra.num * rb.den + rb.num * ra.den;
  const den = ra.den * rb.den;
  const g = gcdBigInt(num, den);
  const rn = num / g;
  const rd = den / g;
  return rd === 1n ? rn.toString() : `${rn}/${rd}`;
}

function stepQtyString(current: string, delta: number): string {
  const parsed = Number(current.trim());
  if (!Number.isFinite(parsed) || parsed <= 0) {
    return delta > 0 ? "1" : "1";
  }
  const next = Math.max(1, Math.round(parsed) + delta);
  return String(next);
}

export default function CataloguePage() {
  const session = useSession();
  const token = session?.token;
  const kind = session?.tenant?.kind;

  if (!session) return <SignInPrompt />;
  if (kind === "supplier") return <SupplierCatalogue token={token} />;
  if (kind === "wholesaler") return <BuyerCatalogue token={token} />;
  return <Note>Platform admins have no catalogue tenant context.</Note>;
}

function SupplierCatalogue({ token }: { token?: string }) {
  const [csv, setCsv] = useState("");
  const [mode, setMode] = useState<"dry_run" | "commit">("dry_run");
  const [report, setReport] = useState<ImportReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [showImport, setShowImport] = useState(false);
  const [query, setQuery] = useState("");
  const [catFilter, setCatFilter] = useState("all");

  const products = useApi<Product[]>(token ? "/catalog/products" : null, token);

  const categories = useMemo(() => {
    const cats = new Set((products.data ?? []).map((p) => p.category));
    return ["all", ...Array.from(cats).sort()];
  }, [products.data]);

  const filteredProducts = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (products.data ?? []).filter((p) => {
      if (catFilter !== "all" && p.category !== catFilter) return false;
      if (!q) return true;
      return (
        p.sku.toLowerCase().includes(q) ||
        p.name.toLowerCase().includes(q) ||
        p.category.toLowerCase().includes(q)
      );
    });
  }, [products.data, query, catFilter]);

  async function runImport() {
    setBusy(true);
    setError(null);
    setReport(null);
    try {
      setReport(
        await api<ImportReport>(`/catalog/import?mode=${mode}`, {
          method: "POST",
          raw: csv,
          contentType: "text/csv",
          token,
        }),
      );
      products.reload();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="kicker">Seller · Catalogue &amp; Rate Cards</p>
          <h1>Sell Catalogue</h1>
          <p className="mt-1 text-sm text-ink/60">
            Publish dealer-tier prices via Tally/BUSY CSV (dry-run + upsert in exact paisa).
          </p>
        </div>
        <div className="row">
          <Button
            variant={showImport ? "ghost" : "primary"}
            onClick={() => setShowImport((v) => !v)}
          >
            <IconStore className="h-4 w-4" />
            <span>{showImport ? "Hide CSV importer" : "Import CSV rate card"}</span>
          </Button>
          <Link href="/orders" className="btn no-underline">
            Incoming Orders →
          </Link>
        </div>
      </div>

      {showImport || (products.data && products.data.length === 0) ? (
        <Section
          title="Import Tally / BUSY CSV rate card"
          action={
            <Button
              type="button"
              className="px-2.5 py-1 text-xs"
              onClick={() => setCsv(SAMPLE_CSV)}
            >
              Load sample CSV
            </Button>
          }
        >
          <div className="space-y-3">
            <Field
              label="CSV file"
              hint="Columns: sku,name,category,unit,units_per_base,tier,price_npr"
            >
              <input
                type="file"
                accept=".csv,text/csv"
                className="input"
                onChange={async (event) => setCsv((await event.target.files?.[0]?.text()) ?? "")}
              />
            </Field>
            <Field label="CSV body">
              <Textarea
                rows={7}
                value={csv}
                onChange={(event) => setCsv(event.target.value)}
                placeholder={SAMPLE_CSV}
              />
            </Field>
            <div className="row items-end">
              <Field label="Mode">
                <select
                  className="input"
                  value={mode}
                  onChange={(event) => setMode(event.target.value as "dry_run" | "commit")}
                >
                  <option value="dry_run">dry_run (validate only)</option>
                  <option value="commit">commit (write + upsert)</option>
                </select>
              </Field>
              <Button
                variant="primary"
                onClick={runImport}
                disabled={busy || !csv.trim()}
              >
                {busy ? "Importing…" : "Run import"}
              </Button>
            </div>
            <ErrorNote error={error} />
            {report ? (
              <div className="space-y-2">
                <Note tone={report.errors.length ? "error" : "ok"}>
                  {report.mode}: {report.rows_ok} rows accepted, {report.errors.length} errors.
                </Note>
                {report.errors.length ? (
                  <pre className="max-h-60 overflow-auto rounded border border-rule bg-paper p-3 text-xs">
                    {JSON.stringify(report.errors, null, 2)}
                  </pre>
                ) : null}
              </div>
            ) : null}
          </div>
        </Section>
      ) : null}

      <Section
        title={`Products (${filteredProducts.length}${
          products.data && filteredProducts.length !== products.data.length
            ? ` of ${products.data.length}`
            : ""
        })`}
      >
        <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
          <div className="relative w-full sm:w-72">
            <IconSearch className="pointer-events-none absolute top-2.5 left-2.5 h-4 w-4 text-ink/40" />
            <Input
              className="pl-8"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="Search SKU or product name…"
            />
          </div>
          <div className="flex flex-wrap gap-1.5">
            {categories.map((cat) => (
              <button
                key={cat}
                type="button"
                className={`pill ${catFilter === cat ? "pill-active" : ""}`}
                onClick={() => setCatFilter(cat)}
              >
                {cat === "all" ? "All categories" : cat}
              </button>
            ))}
          </div>
        </div>

        <ErrorNote error={products.error} />
        {filteredProducts.length ? (
          <div className="overflow-x-auto">
            <table className="table">
              <thead>
                <tr>
                  <th>SKU</th>
                  <th>Product</th>
                  <th>Category</th>
                  <th>Unit conversions</th>
                  <th>Dealer-tier rates</th>
                </tr>
              </thead>
              <tbody>
                {filteredProducts.map((product) => (
                  <tr key={product.id}>
                    <td className="font-mono text-xs">{product.sku}</td>
                    <td className="font-medium text-ink">{product.name}</td>
                    <td>
                      <span className="badge border-rule bg-paper text-ink/70">
                        {product.category}
                      </span>
                    </td>
                    <td className="tabular-nums text-xs text-ink/75">
                      {product.units.map((u) => `${u.unit}×${u.per_base}`).join(", ")}
                    </td>
                    <td>
                      <div className="flex flex-wrap gap-1.5">
                        {product.prices.map((price) => (
                          <span
                            key={`${price.tier}-${price.unit}`}
                            className="inline-flex items-center gap-1 rounded border border-rule bg-paper/70 px-2 py-0.5 text-xs"
                          >
                            <span className="text-ink/60">
                              {price.tier}/{price.unit}:
                            </span>
                            <Money paisa={price.price_paisa} className="font-semibold" />
                          </span>
                        ))}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <Empty>
            {products.data?.length
              ? "No products match your filter."
              : "No products yet — import a CSV rate card above."}
          </Empty>
        )}
      </Section>
    </div>
  );
}

function BuyerCatalogue({ token }: { token?: string }) {
  const router = useRouter();
  const suppliers = useApi<Supplier[]>(token ? "/suppliers" : null, token);
  const [supplierId, setSupplierId] = useState("");
  const [qty, setQty] = useState<Record<string, string>>({});
  const [cart, setCart] = useState<CartLine[]>([]);
  const [query, setQuery] = useState("");
  const [catFilter, setCatFilter] = useState("all");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const buyer = useApi<BuyerRow[]>(
    supplierId && token ? `/catalog/buyer?supplier_tenant_id=${supplierId}` : null,
    token,
  );

  const selectedSupplier = (suppliers.data ?? []).find((s) => String(s.id) === supplierId);

  const categories = useMemo(() => {
    const cats = new Set((buyer.data ?? []).map((r) => r.category));
    return ["all", ...Array.from(cats).sort()];
  }, [buyer.data]);

  const filteredRows = useMemo(() => {
    const q = query.trim().toLowerCase();
    return (buyer.data ?? []).filter((r) => {
      if (catFilter !== "all" && r.category !== catFilter) return false;
      if (!q) return true;
      return (
        r.sku.toLowerCase().includes(q) ||
        r.name.toLowerCase().includes(q) ||
        r.category.toLowerCase().includes(q)
      );
    });
  }, [buyer.data, query, catFilter]);

  const cartTotalPaisa = useMemo(() => {
    return cart.reduce((sum, line) => {
      const lineTotal = calcLineTotalPaisa(line.qty, line.price_paisa);
      return lineTotal === null ? sum : sum + lineTotal;
    }, 0n);
  }, [cart]);

  function addLine(row: BuyerRow) {
    const key = `${row.product_id}:${row.unit}`;
    const value = (qty[key] ?? "1").trim();
    if (!parseQtyRational(value)) {
      setError(`Quantity "${value}" must be a positive number or fraction like 12, 12.5, or 25/2.`);
      return;
    }
    setError(null);
    setCart((lines) => {
      const idx = lines.findIndex(
        (l) => l.product_id === row.product_id && l.unit === row.unit,
      );
      if (idx === -1) {
        return [
          ...lines,
          {
            product_id: row.product_id,
            sku: row.sku,
            name: row.name,
            unit: row.unit,
            qty: value,
            price_paisa: row.price_paisa,
          },
        ];
      }
      return lines.map((l, i) =>
        i === idx ? { ...l, qty: addRationalStrings(l.qty, value) } : l,
      );
    });
  }

  async function createOrder() {
    setBusy(true);
    setError(null);
    try {
      const order = await api<{ id: number }>("/orders", {
        method: "POST",
        token,
        body: {
          supplier_tenant_id: Number(supplierId),
          lines: cart.map(({ product_id, unit, qty: lineQty }) => ({
            product_id,
            unit,
            qty: lineQty,
          })),
        },
      });
      setCart([]);
      router.push(`/order/${order.id}`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="kicker">Buyer · Wholesale Ordering</p>
          <h1>Buy Wholesale Stock</h1>
          <p className="mt-1 text-sm text-ink/60">
            Select a supplier, add SKUs at your assigned dealer-tier prices, and place a draft buy order.
          </p>
        </div>
        <div className="flex items-center gap-1.5 text-xs">
          <span className={`badge ${supplierId ? "badge-confirmed" : "border-sindoor text-sindoor"}`}>
            1. Supplier
          </span>
          <span className="text-ink/30">→</span>
          <span className={`badge ${cart.length ? "badge-confirmed" : "badge-draft"}`}>
            2. Build Slip
          </span>
          <span className="text-ink/30">→</span>
          <span className="badge badge-draft">3. Place Order</span>
        </div>
      </div>

      <div className="grid gap-5 lg:grid-cols-[1.65fr_1fr] lg:items-start">
        <div className="space-y-5">
          <Section title="1. Supplier">
            <Field
              label="Pick a supplier"
              hint="Only suppliers who assigned your phone to a dealer tier unlock rates."
            >
              <select
                className="input"
                value={supplierId}
                onChange={(event) => {
                  setSupplierId(event.target.value);
                  setCart([]);
                  setCatFilter("all");
                  setQuery("");
                  setError(null);
                }}
              >
                <option value="">Select…</option>
                {suppliers.data?.map((supplier) => (
                  <option key={supplier.id} value={supplier.id}>
                    {supplier.name} (#{supplier.id})
                  </option>
                ))}
              </select>
            </Field>
            <ErrorNote error={suppliers.error} />
          </Section>

          {supplierId ? (
            <Section
              title={`2. Tier catalogue (${filteredRows.length})`}
              action={
                selectedSupplier ? (
                  <span className="text-xs text-ink/55">{selectedSupplier.name}</span>
                ) : null
              }
            >
              <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
                <div className="relative w-full sm:w-64">
                  <IconSearch className="pointer-events-none absolute top-2.5 left-2.5 h-4 w-4 text-ink/40" />
                  <Input
                    className="pl-8"
                    value={query}
                    onChange={(e) => setQuery(e.target.value)}
                    placeholder="Search SKU or name…"
                  />
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {categories.map((cat) => (
                    <button
                      key={cat}
                      type="button"
                      className={`pill ${catFilter === cat ? "pill-active" : ""}`}
                      onClick={() => setCatFilter(cat)}
                    >
                      {cat === "all" ? "All" : cat}
                    </button>
                  ))}
                </div>
              </div>

              <ErrorNote error={buyer.error} />
              {filteredRows.length ? (
                <div className="overflow-x-auto">
                  <table className="table">
                    <thead>
                      <tr>
                        <th>SKU</th>
                        <th>Product</th>
                        <th>Unit</th>
                        <th>Your price</th>
                        <th>Qty</th>
                        <th />
                      </tr>
                    </thead>
                    <tbody>
                      {filteredRows.map((row) => {
                        const key = `${row.product_id}:${row.unit}`;
                        const curQty = qty[key] ?? "1";
                        const inCart = cart.find(
                          (c) => c.product_id === row.product_id && c.unit === row.unit,
                        );
                        const previewTotal = calcLineTotalPaisa(curQty, row.price_paisa);
                        return (
                          <tr key={key}>
                            <td className="font-mono text-xs">{row.sku}</td>
                            <td>
                              <div className="font-medium text-ink">{row.name}</div>
                              <div className="mt-0.5 text-[11px] text-ink/50">{row.category}</div>
                            </td>
                            <td>
                              <span className="badge border-rule bg-paper text-ink/75">
                                {row.unit}
                              </span>
                            </td>
                            <td>
                              <Money paisa={row.price_paisa} className="font-semibold" />
                              {previewTotal !== null && curQty.trim() !== "1" ? (
                                <div className="text-[11px] text-ink/50">
                                  est. <Money paisa={previewTotal} />
                                </div>
                              ) : null}
                            </td>
                            <td>
                              <div className="inline-flex items-center gap-1">
                                <button
                                  type="button"
                                  aria-label={`Decrease quantity for ${row.sku}`}
                                  className="btn h-8 w-8 px-0 py-0 text-xs"
                                  onClick={() =>
                                    setQty((c) => ({
                                      ...c,
                                      [key]: stepQtyString(c[key] ?? "1", -1),
                                    }))
                                  }
                                >
                                  −
                                </button>
                                <Input
                                  className="h-8 w-20 text-center tabular-nums"
                                  inputMode="decimal"
                                  value={curQty}
                                  onChange={(event) =>
                                    setQty((current) => ({ ...current, [key]: event.target.value }))
                                  }
                                />
                                <button
                                  type="button"
                                  aria-label={`Increase quantity for ${row.sku}`}
                                  className="btn h-8 w-8 px-0 py-0 text-xs"
                                  onClick={() =>
                                    setQty((c) => ({
                                      ...c,
                                      [key]: stepQtyString(c[key] ?? "1", 1),
                                    }))
                                  }
                                >
                                  +
                                </button>
                              </div>
                            </td>
                            <td className="text-right">
                              <Button
                                variant={inCart ? "ledger" : "primary"}
                                className="px-2.5 py-1.5 text-xs"
                                onClick={() => addLine(row)}
                              >
                                {inCart ? (
                                  <>
                                    <IconCheck className="h-3.5 w-3.5" />
                                    <span>Add ({inCart.qty})</span>
                                  </>
                                ) : (
                                  "Add"
                                )}
                              </Button>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              ) : (
                <Empty>
                  {buyer.data?.length
                    ? "No products match your search."
                    : "No tier prices visible for this supplier."}
                </Empty>
              )}
            </Section>
          ) : (
            <Note>
              Choose a supplier above to unlock your dealer-tier rate card and start building a
              wholesale order.
            </Note>
          )}
        </div>

        <div id="order-slip" className="lg:sticky lg:top-20">
          <Section
            title={`Order draft (${cart.length} lines)`}
            action={
              cart.length ? (
                <button
                  type="button"
                  className="text-xs text-ink/55 hover:text-sindoor"
                  onClick={() => setCart([])}
                >
                  Clear
                </button>
              ) : null
            }
          >
            {selectedSupplier ? (
              <p className="mb-3 text-xs text-ink/60">
                Supplier: <strong className="text-ink">{selectedSupplier.name}</strong>
              </p>
            ) : null}

            {cart.length ? (
              <ul className="mb-4 divide-y divide-rule text-sm">
                {cart.map((line, index) => {
                  const lineTotal = calcLineTotalPaisa(line.qty, line.price_paisa);
                  return (
                    <li
                      key={`${line.product_id}-${line.unit}-${index}`}
                      className="space-y-1.5 py-2.5"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="font-medium text-ink">
                            <span className="font-mono text-xs text-ink/60">{line.sku}</span>{" "}
                            · {line.name}
                          </div>
                          <div className="text-xs text-ink/55">
                            <Money paisa={line.price_paisa} /> / {line.unit}
                          </div>
                        </div>
                        <div className="text-right font-semibold">
                          {lineTotal !== null ? <Money paisa={lineTotal} /> : "—"}
                        </div>
                      </div>
                      <div className="flex items-center justify-between gap-2">
                        <div className="inline-flex items-center gap-1.5">
                          <span className="text-xs text-ink/55">Qty ({line.unit}):</span>
                          <Input
                            className="h-7 w-20 px-2 py-1 text-center text-xs tabular-nums"
                            value={line.qty}
                            onChange={(e) =>
                              setCart((lines) =>
                                lines.map((l, i) => (i === index ? { ...l, qty: e.target.value } : l)),
                              )
                            }
                          />
                        </div>
                        <Button
                          variant="danger"
                          className="px-2 py-1 text-xs"
                          onClick={() => setCart((lines) => lines.filter((_, i) => i !== index))}
                        >
                          Remove
                        </Button>
                      </div>
                    </li>
                  );
                })}
              </ul>
            ) : (
              <Empty>Add catalogue rows to build your buy order.</Empty>
            )}

            {cart.length ? (
              <div className="mb-4 flex items-center justify-between border-t border-rule pt-3 text-sm">
                <span className="font-medium text-ink/70">Estimated total</span>
                <Money paisa={cartTotalPaisa} className="text-base font-semibold" />
              </div>
            ) : null}

            <ErrorNote error={error} />

            <Button
              variant="primary"
              className="w-full"
              disabled={busy || !cart.length || !supplierId}
              onClick={createOrder}
            >
              <IconCart className="h-4 w-4" />
              <span>{busy ? "Creating…" : "Create order"}</span>
            </Button>

            <p className="mt-2.5 text-xs text-ink/50">
              Totals are computed server-side in exact paisa; nothing is priced in the browser.
            </p>
          </Section>
        </div>
      </div>

      {cart.length > 0 ? (
        <div className="fixed inset-x-3 bottom-14 z-10 flex items-center justify-between gap-3 rounded-lg border border-sindoor/40 bg-white px-4 py-2.5 shadow-lg lg:hidden">
          <div className="text-xs">
            <div className="font-semibold text-ink">
              {cart.length} line{cart.length === 1 ? "" : "s"} in order
            </div>
            <Money paisa={cartTotalPaisa} className="text-sm font-semibold text-sindoor" />
          </div>
          <a href="#order-slip" className="btn btn-primary px-3 py-1.5 text-xs no-underline">
            Review &amp; Order ↓
          </a>
        </div>
      ) : null}
    </div>
  );
}
