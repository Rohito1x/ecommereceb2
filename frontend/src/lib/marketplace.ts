import { API_BASE } from "@/lib/api";
import type { Session } from "@/lib/session";

export type TradeHub = {
  id: number;
  slug: string;
  name: string;
  name_np: string;
  district: string;
};

export type MarketCategory = {
  id: number;
  slug: string;
  name: string;
  name_np: string;
  description: string;
  product_count: number;
};

export type MarketCard = {
  product_id: number;
  supplier_tenant_id: number;
  seller_slug: string;
  seller_name: string;
  seller_phone: string;
  trust_seal: boolean;
  hub_slug: string;
  hub_name: string;
  sku: string;
  slug: string;
  name: string;
  title_np: string | null;
  category: string;
  brand: string | null;
  default_unit: string;
  moq: string;
  moq_num: number;
  moq_den: number;
  indicative_min_paisa: number | null;
  indicative_max_paisa: number | null;
  delivery_note: string | null;
  is_festival_deal: boolean;
  festival_tag: string | null;
  primary_image_id: number | null;
};

export type ProductSlab = {
  id: number;
  unit: string;
  min_qty: string;
  min_qty_num: number;
  min_qty_den: number;
  price_paisa: number;
};

export type ProductDetail = {
  product_id: number;
  supplier_tenant_id: number;
  seller_slug: string;
  seller_name: string;
  seller_phone: string;
  trust_seal: boolean;
  response_rate_pct: number;
  hub_slug: string;
  hub_name: string;
  sku: string;
  slug: string;
  name: string;
  title_np: string | null;
  category: string;
  brand: string | null;
  hsn_code: string | null;
  specs_json: Record<string, string>;
  default_unit: string;
  moq: string;
  moq_num: number;
  moq_den: number;
  indicative_min_paisa: number | null;
  indicative_max_paisa: number | null;
  delivery_note: string | null;
  is_festival_deal: boolean;
  festival_tag: string | null;
  image_ids: number[];
  slabs: ProductSlab[];
  price_gated: boolean;
};

export type CartItemRow = {
  id: number;
  product_id: number;
  product_slug: string;
  sku: string;
  name: string;
  title_np: string | null;
  unit: string;
  qty: string;
  moq: string;
  meets_moq: boolean;
  indicative_min_paisa: number | null;
  indicative_max_paisa: number | null;
  primary_image_id: number | null;
  unit_price_paisa: number | null;
  line_total_paisa: number | null;
};

export type CartSupplierGroup = {
  supplier_tenant_id: number;
  seller_slug: string;
  seller_name: string;
  seller_phone: string;
  subtotal_paisa: number | null;
  items: CartItemRow[];
};

export type CartResponse = {
  total_items: number;
  kyc_verified: boolean;
  grand_total_paisa: number | null;
  suppliers: CartSupplierGroup[];
};

export type BuyerAddress = {
  id: number;
  label: string;
  district: string;
  hub_id: number | null;
  hub_slug: string | null;
  hub_name: string | null;
  address_line: string;
  contact_phone: string;
  is_default: boolean;
};

export type OrderTrackStage = {
  key: string;
  label: string;
  done: boolean;
  at: string | null;
};

export type OrderTracking = {
  order_id: number;
  state: string;
  channel: string;
  supplier_tenant_id: number;
  supplier_name: string;
  seller_slug: string | null;
  buyer_tenant_id: number;
  total_paisa: number;
  delivery_address_text: string | null;
  suraksha_status: string;
  consignment_id: number | null;
  freight_status: string | null;
  vcts_ack_number: string | null;
  load_id: number | null;
  load_state: string | null;
  vehicle_no: string | null;
  carrier_name: string | null;
  bilty_doc_id: number | null;
  pod_photo_doc_id: number | null;
  checkposts: { name: string; note: string; pinged_at: string }[];
  stages: OrderTrackStage[];
};

export type DashboardData = {
  tenant_id: number;
  business_name: string;
  kyc_status: string;
  can_buy: boolean;
  can_sell: boolean;
  trust_seal: boolean;
  cart_count: number;
  address_count: number;
  active_order_count: number;
  recent_orders: {
    order_id: number;
    state: string;
    channel: string;
    supplier_tenant_id: number;
    supplier_name: string;
    seller_slug: string | null;
    total_paisa: number;
    suraksha_status: string;
    freight_status: string | null;
    vcts_ack_number: string | null;
    load_state: string | null;
    pod_verified: boolean;
    created_at: string;
  }[];
  recent_rfqs: {
    id: number;
    title: string;
    category: string;
    qty: string;
    unit: string;
    state: string;
    quote_count: number;
    created_at: string;
  }[];
  quick_reorder: {
    product_id: number;
    slug: string;
    name: string;
    title_np: string | null;
    seller_name: string;
    unit: string;
    qty: string;
    primary_image_id: number | null;
    unit_price_paisa: number | null;
  }[];
};

export function mediaUrl(imageId: number): string {
  return `${API_BASE}/market/media/${imageId}`;
}

export function sellerLogoUrl(slug: string): string {
  return `${API_BASE}/market/sellers/${slug}/logo`;
}

export function canBuySession(session: Session | null): boolean {
  if (!session?.tenant) return false;
  return Boolean(session.tenant.can_buy || session.tenant.kind === "wholesaler");
}

export function canSellSession(session: Session | null): boolean {
  if (!session?.tenant) return false;
  return Boolean(session.tenant.can_sell || session.tenant.kind === "supplier");
}
