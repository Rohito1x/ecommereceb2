"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import {
  IconCart,
  IconHome,
  IconLedger,
  IconOrder,
  IconShield,
  IconStore,
  IconTruck,
} from "@/components/Icons";
import { subscribeCartUpdated } from "@/components/MarketplacePrimitives";
import { api } from "@/lib/api";
import { toggleLang, useLang } from "@/lib/lang";
import { canBuySession, canSellSession, mediaUrl } from "@/lib/marketplace";
import { saveSession, useSession } from "@/lib/session";

type NavItem = {
  href: string;
  label: string;
  icon: "home" | "buy" | "sell" | "orders" | "loads" | "udharo" | "admin";
};

const SUPPLIER_NAV: NavItem[] = [
  { href: "/", label: "Console", icon: "home" },
  { href: "/catalogue", label: "Sell Catalogue", icon: "sell" },
  { href: "/seller/listings", label: "Storefront CMS", icon: "sell" },
  { href: "/seller/inquiries", label: "Inquiries", icon: "buy" },
  { href: "/orders", label: "Orders", icon: "orders" },
  { href: "/loads", label: "Loads", icon: "loads" },
  { href: "/udharo", label: "Udharo", icon: "udharo" },
];

const WHOLESALER_NAV: NavItem[] = [
  { href: "/", label: "Trade Desk", icon: "home" },
  { href: "/search", label: "Marketplace", icon: "buy" },
  { href: "/dashboard", label: "Dashboard", icon: "sell" },
  { href: "/catalogue", label: "Buy Stock", icon: "buy" },
  { href: "/rfq", label: "RFQs", icon: "orders" },
  { href: "/orders", label: "Orders", icon: "orders" },
  { href: "/udharo", label: "Udharo", icon: "udharo" },
];

const QUICK_CATS: [string, string][] = [
  ["/search", "All Stock"],
  ["/categories/wires", "Wires & Cables"],
  ["/categories/pipes", "Pipes & Fittings"],
  ["/categories/steel", "TMT Steel"],
  ["/categories/switchgear", "Switchgear"],
  ["/categories/fasteners", "Fasteners"],
  ["/categories/electricals", "Electricals"],
  ["/rfq", "Request for Quotation"],
];

function NavIcon({ kind, className }: { kind: NavItem["icon"]; className?: string }) {
  switch (kind) {
    case "home":
      return <IconHome className={className} />;
    case "buy":
      return <IconCart className={className} />;
    case "sell":
      return <IconStore className={className} />;
    case "orders":
      return <IconOrder className={className} />;
    case "loads":
      return <IconTruck className={className} />;
    case "udharo":
      return <IconLedger className={className} />;
    case "admin":
      return <IconShield className={className} />;
  }
}

function isRouteActive(pathname: string | null, href: string): boolean {
  if (!pathname) return false;
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`);
}

function SubNavLinks({ nav, activePath }: { nav: NavItem[]; activePath: string | null }) {
  if (!nav.length) return null;
  return (
    <nav className="hidden items-center gap-1 overflow-x-auto py-1.5 text-xs sm:flex">
      {nav.map((item) => {
        const active = isRouteActive(activePath, item.href);
        return (
          <Link
            key={item.href}
            href={item.href}
            className={`inline-flex shrink-0 items-center gap-1.5 rounded-full px-3 py-1 no-underline transition-colors ${
              active
                ? "bg-sindoor text-white font-semibold shadow-2xs"
                : "text-ink/75 hover:bg-paper hover:text-sindoor font-medium"
            }`}
          >
            <NavIcon kind={item.icon} className="h-3.5 w-3.5 shrink-0" />
            <span>{item.label}</span>
          </Link>
        );
      })}
    </nav>
  );
}

function DesktopSubNavWithActive({ nav }: { nav: NavItem[] }) {
  const pathname = usePathname();
  return <SubNavLinks nav={nav} activePath={pathname} />;
}

function MobileNavLinks({ nav, activePath }: { nav: NavItem[]; activePath: string | null }) {
  const items = nav.length
    ? nav.slice(0, 5)
    : ([
        { href: "/", label: "Home", icon: "home" },
        { href: "/search", label: "Browse", icon: "buy" },
        { href: "/rfq", label: "RFQs", icon: "orders" },
        { href: "/cart", label: "Cart", icon: "buy" },
        { href: "/dashboard", label: "Account", icon: "sell" },
      ] as NavItem[]);

  return (
    <nav
      aria-label="Mobile navigation"
      className="fixed inset-x-0 bottom-0 z-30 flex items-center justify-around border-t border-rule bg-white/95 px-1 py-1.5 backdrop-blur sm:hidden"
    >
      {items.map((item) => {
        const active = isRouteActive(activePath, item.href);
        return (
          <Link
            key={item.href}
            href={item.href}
            className={`flex flex-1 flex-col items-center gap-0.5 rounded px-1 py-1 text-[11px] no-underline ${
              active ? "font-bold text-sindoor" : "text-ink/65"
            }`}
          >
            <NavIcon kind={item.icon} className="h-4 w-4" />
            <span className="truncate">{item.label}</span>
          </Link>
        );
      })}
    </nav>
  );
}

function MobileNavWithActive({ nav }: { nav: NavItem[] }) {
  const pathname = usePathname();
  return <MobileNavLinks nav={nav} activePath={pathname} />;
}

type SuggestItem = {
  product_id: number;
  slug: string;
  name: string;
  title_np: string | null;
  category: string;
  seller_name: string;
  primary_image_id: number | null;
};

function AlibabaSearchBar() {
  const router = useRouter();
  const [q, setQ] = useState("");
  const [category, setCategory] = useState("");
  const [items, setItems] = useState<SuggestItem[]>([]);
  const [open, setOpen] = useState(false);

  useEffect(() => {
    const term = q.trim();
    if (term.length < 2) return;
    const timer = setTimeout(async () => {
      try {
        const res = await api<SuggestItem[]>(`/market/suggest?q=${encodeURIComponent(term)}`);
        setItems(res);
      } catch {
        setItems([]);
      }
    }, 180);
    return () => clearTimeout(timer);
  }, [q]);

  function onSubmit(e: React.FormEvent) {
    e.preventDefault();
    setOpen(false);
    const qs = new URLSearchParams();
    if (q.trim()) qs.set("q", q.trim());
    if (category) qs.set("category", category);
    router.push(`/search?${qs.toString()}`);
  }

  return (
    <form onSubmit={onSubmit} className="relative flex-1 max-w-2xl">
      <div className="flex items-center rounded-full border-2 border-sindoor bg-white overflow-hidden shadow-xs focus-within:ring-2 focus-within:ring-sindoor/20">
        <select
          aria-label="Search category"
          value={category}
          onChange={(e) => setCategory(e.target.value)}
          className="hidden sm:block shrink-0 whitespace-nowrap border-r border-rule bg-paper/70 px-3 py-2 text-xs font-semibold text-ink/80 outline-none cursor-pointer"
        >
          <option value="">All Categories</option>
          <option value="wires">Wires &amp; Cables</option>
          <option value="pipes">Pipes &amp; Fittings</option>
          <option value="steel">TMT Steel</option>
          <option value="switchgear">Switchgear</option>
          <option value="fasteners">Fasteners</option>
          <option value="electricals">Electricals</option>
        </select>
        <input
          type="search"
          value={q}
          onFocus={() => setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 180)}
          onChange={(e) => {
            const val = e.target.value;
            setQ(val);
            if (val.trim().length < 2) setItems([]);
            setOpen(true);
          }}
          placeholder="Search factory stock: wires, CPVC pipes, TMT rebar, brand, SKU..."
          aria-label="Global product search"
          className="min-w-0 flex-1 bg-transparent px-3.5 py-2 text-xs sm:text-sm outline-none placeholder:text-ink/45"
        />
        <button
          type="submit"
          className="m-0.5 rounded-full bg-sindoor px-4 sm:px-5 py-1.5 text-xs font-bold text-white hover:bg-[#c2410c] transition-colors shrink-0 cursor-pointer"
        >
          Search
        </button>
      </div>

      {open && items.length > 0 ? (
        <div className="absolute left-0 right-0 top-full z-40 mt-1.5 overflow-hidden rounded-xl border border-rule bg-white shadow-xl">
          <div className="bg-paper px-3.5 py-1.5 text-[10px] font-bold uppercase tracking-wider text-ink/55">
            Instant B2B Product Matches
          </div>
          {items.map((item) => (
            <Link
              key={item.product_id}
              href={`/products/${item.slug}`}
              className="flex items-center gap-3 border-t border-rule/60 px-3.5 py-2 text-xs hover:bg-paper no-underline"
            >
              {item.primary_image_id ? (
                // eslint-disable-next-line @next/next/no-img-element
                <img
                  src={mediaUrl(item.primary_image_id)}
                  alt=""
                  className="h-9 w-9 rounded-md border border-rule object-cover shrink-0"
                />
              ) : null}
              <div className="min-w-0 flex-1">
                <p className="truncate font-semibold text-ink">{item.name}</p>
                <p className="truncate text-[11px] text-ink/55">
                  {item.seller_name} · <span className="capitalize">{item.category}</span>
                </p>
              </div>
              <span className="text-[11px] font-semibold text-sindoor">View →</span>
            </Link>
          ))}
        </div>
      ) : null}
    </form>
  );
}

export function Shell({ children }: { children: React.ReactNode }) {
  const session = useSession();
  const lang = useLang();
  const router = useRouter();
  const [cartCount, setCartCount] = useState(0);

  const isAdmin = session?.user.role === "platform_admin";
  const isBuyer = canBuySession(session);
  const isSeller = canSellSession(session);

  const nav: NavItem[] = isAdmin
    ? [{ href: "/admin", label: "Admin", icon: "admin" }]
    : isSeller && !isBuyer
      ? SUPPLIER_NAV
      : session
        ? WHOLESALER_NAV
        : [];

  useEffect(() => {
    let active = true;
    async function loadCartCount() {
      if (!session?.token || !canBuySession(session)) {
        if (active) setCartCount(0);
        return;
      }
      try {
        const res = await api<{ total_items: number }>("/market/cart", { token: session.token });
        if (active) setCartCount(res.total_items || 0);
      } catch {
        if (active) setCartCount(0);
      }
    }
    loadCartCount();
    const unsub = subscribeCartUpdated(loadCartCount);
    return () => {
      active = false;
      unsub();
    };
  }, [session]);

  async function signOut() {
    if (session) {
      try {
        await api("/auth/logout", { method: "POST", token: session.token });
      } catch {
        // Ignore expired token
      }
    }
    saveSession(null);
    router.push("/login");
  }

  return (
    <div className="flex min-h-full flex-col">
      {/* Top Alibaba-style Utility Bar */}
      <div className="hidden border-b border-rule/80 bg-[#0f172a] text-[11px] text-white/85 sm:block">
        <div className="mx-auto flex w-full max-w-7xl items-center justify-between px-4 py-1.5">
          <div className="flex items-center gap-4">
            <span className="inline-flex items-center gap-1.5 font-semibold text-white">
              <span className="h-1.5 w-1.5 rounded-full bg-[#22c55e]" />
              Himagiri Suraksha Protected · 0% Goods Commission
            </span>
            <span className="text-white/60">Birgunj · Kathmandu · Pokhara · Butwal · Biratnagar</span>
          </div>
          <div className="flex items-center gap-4">
            <Link href="/rfq" className="hover:text-white no-underline">Post Bulk RFQ</Link>
            <Link href="/seller/listings" className="hover:text-white no-underline">Sell on Himagiri</Link>
            <button
              type="button"
              onClick={() => toggleLang(lang)}
              aria-label="Toggle language English or Nepali"
              className="rounded border border-white/25 bg-white/10 px-2 py-0.5 text-[11px] font-semibold text-white hover:bg-white/20 cursor-pointer"
            >
              {lang === "en" ? "नेपाली / EN" : "English / ने"}
            </button>
          </div>
        </div>
      </div>

      {/* Main Sticky Marketplace Header */}
      <header className="sticky top-0 z-30 border-b border-rule bg-white shadow-xs">
        <div className="mx-auto flex w-full max-w-7xl flex-wrap items-center gap-3 px-4 py-3">
          <Link href="/" className="flex shrink-0 items-center gap-2.5 no-underline">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-sindoor to-[#ea580c] text-base font-extrabold text-white shadow-xs">
              H
            </span>
            <div className="leading-tight">
              <span className="block text-lg font-extrabold tracking-tight text-ink">
                Himagiri
              </span>
              <span className="hidden sm:block text-[10px] font-semibold uppercase tracking-[0.14em] text-sindoor">
                Nepal B2B Wholesale
              </span>
            </div>
          </Link>

          <div className="order-3 w-full sm:order-2 sm:flex-1 sm:px-2">
            <AlibabaSearchBar />
          </div>

          <div className="order-2 ml-auto flex shrink-0 items-center gap-2 whitespace-nowrap text-xs sm:order-3">
            <button
              type="button"
              onClick={() => toggleLang(lang)}
              aria-label="Toggle language"
              className="sm:hidden rounded-lg border border-rule bg-paper px-2 py-1.5 text-[11px] font-semibold text-ink"
            >
              {lang === "en" ? "ने" : "EN"}
            </button>

            <Link
              href="/rfq"
              className="hidden md:flex flex-col items-center rounded-lg px-2 py-1 text-ink/75 hover:bg-paper hover:text-sindoor no-underline"
            >
              <IconOrder className="h-4 w-4" />
              <span className="text-[10px] font-semibold">RFQs</span>
            </Link>

            {isBuyer ? (
              <Link
                href="/cart"
                className="relative flex flex-col items-center rounded-lg px-2.5 py-1 text-ink/80 hover:bg-paper hover:text-sindoor no-underline"
              >
                <IconCart className="h-4 w-4" />
                <span className="text-[10px] font-semibold">Cart</span>
                {cartCount > 0 ? (
                  <span className="absolute -right-0.5 -top-0.5 rounded-full bg-sindoor px-1.5 text-[10px] font-bold text-white tabular-nums">
                    {cartCount}
                  </span>
                ) : null}
              </Link>
            ) : null}

            {session ? (
              <div className="flex items-center gap-2">
                {session.tenant ? (
                  <Link
                    href={isSeller && !isBuyer ? "/seller/listings" : "/dashboard"}
                    className="hidden lg:flex flex-col items-end rounded-lg px-2 py-1 hover:bg-paper no-underline"
                  >
                    <span className="max-w-32 truncate text-xs font-semibold text-ink">
                      {session.tenant.name}
                    </span>
                    <span className="text-[10px] font-semibold text-sindoor">
                      {isBuyer && isSeller ? "Buyer + Seller" : isSeller ? "Verified Desk" : "Buyer Hub"}
                    </span>
                  </Link>
                ) : (
                  <span className="badge border-sindoor/40 bg-sindoor/5 text-sindoor">
                    {session.user.role.replace("_", " ")}
                  </span>
                )}
                <button type="button" className="btn px-3 py-1.5 text-xs" onClick={signOut}>
                  Sign out
                </button>
              </div>
            ) : (
              <div className="flex items-center gap-1.5">
                <Link href="/login" className="btn px-3 py-1.5 text-xs no-underline">
                  Sign in
                </Link>
                <Link href="/signup" className="btn btn-primary px-3.5 py-1.5 text-xs no-underline">
                  Join Free
                </Link>
              </div>
            )}
          </div>
        </div>

        {/* Category / Role Ribbon */}
        <div className="border-t border-rule/70 bg-white">
          <div className="mx-auto flex w-full max-w-7xl items-center justify-between gap-4 px-4">
            {nav.length > 0 ? (
              <Suspense fallback={<SubNavLinks nav={nav} activePath={null} />}>
                <DesktopSubNavWithActive nav={nav} />
              </Suspense>
            ) : (
              <nav aria-label="Marketplace categories" className="hidden sm:flex items-center gap-1 overflow-x-auto py-1.5 text-xs">
                {QUICK_CATS.map(([href, label]) => (
                  <Link
                    key={href}
                    href={href}
                    className="shrink-0 rounded-full px-3 py-1 font-medium text-ink/75 hover:bg-paper hover:text-sindoor no-underline transition-colors"
                  >
                    {label}
                  </Link>
                ))}
              </nav>
            )}
            {isSeller ? (
              <Link href="/seller/subscription" className="hidden md:inline-flex text-[11px] font-semibold text-sindoor hover:underline shrink-0">
                Upgrade Plan (Fonepay / eSewa) →
              </Link>
            ) : null}
          </div>
        </div>
      </header>

      <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-6 pb-24 sm:pb-10">
        {children}
      </main>

      <Suspense fallback={<MobileNavLinks nav={nav} activePath={null} />}>
        <MobileNavWithActive nav={nav} />
      </Suspense>

      <footer className="border-t border-rule bg-white px-4 py-6 pb-20 text-xs text-ink/60 sm:pb-6">
        <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-4">
          <div>
            <p className="font-bold text-ink">Himagiri · Nepal B2B Wholesale Operating System</p>
            <p className="text-[11px] text-ink/55">
              Zero self-custody (NRB 2079 compliant) · 0% goods commission · Official VAT remains in Tally/BUSY
            </p>
          </div>
          <div className="flex flex-wrap gap-4 text-xs">
            <Link href="/categories/wires" className="hover:text-sindoor">Wires &amp; Cables</Link>
            <Link href="/categories/pipes" className="hover:text-sindoor">Pipes &amp; Fittings</Link>
            <Link href="/categories/steel" className="hover:text-sindoor">TMT Steel</Link>
            <Link href="/rfq" className="hover:text-sindoor">Bulk RFQs</Link>
            <Link href="/signup" className="hover:text-sindoor">Become a Supplier</Link>
          </div>
        </div>
      </footer>
    </div>
  );
}
