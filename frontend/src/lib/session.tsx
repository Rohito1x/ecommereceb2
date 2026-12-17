"use client";

import { useSyncExternalStore } from "react";

export type SessionUser = {
  id: number;
  tenant_id: number | null;
  phone: string;
  full_name: string;
  role: string;
  email?: string | null;
  email_verified_at?: string | null;
};

export type SessionTenant = {
  id: number;
  kind: string;
  name: string;
  pan: string | null;
  vat_registered: boolean;
  kyc_status: string;
  kyc_verified_at: string | null;
  monthly_price_paisa: number;
  can_buy?: boolean;
  can_sell?: boolean;
  trade_hub_id?: number | null;
  contract_accepted: boolean;
  contract_accepted_at: string | null;
};

export type Session = {
  token: string;
  user: SessionUser;
  tenant: SessionTenant | null;
};

const KEY = "himagiri.session";
let cache: Session | null = null;
let loaded = false;
const listeners = new Set<() => void>();

function read(): Session | null {
  try {
    const raw = localStorage.getItem(KEY);
    return raw ? (JSON.parse(raw) as Session) : null;
  } catch {
    return null;
  }
}

function getSnapshot(): Session | null {
  if (!loaded && typeof window !== "undefined") {
    loaded = true;
    cache = read();
  }
  return cache;
}

function getServerSnapshot(): Session | null {
  return null;
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** Phase A auth: bearer token in localStorage (cookie sessions deferred). */
export function useSession(): Session | null {
  return useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);
}

export function saveSession(session: Session | null): void {
  cache = session;
  loaded = true;
  if (typeof window !== "undefined") {
    if (session) localStorage.setItem(KEY, JSON.stringify(session));
    else localStorage.removeItem(KEY);
  }
  listeners.forEach((listener) => listener());
}
