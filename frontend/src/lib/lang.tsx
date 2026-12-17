"use client";

import { useSyncExternalStore } from "react";

export type Lang = "en" | "np";

const KEY = "himagiri.lang";
let cache: Lang = "en";
let loaded = false;
const listeners = new Set<() => void>();

function read(): Lang {
  try {
    return localStorage.getItem(KEY) === "np" ? "np" : "en";
  } catch {
    return "en";
  }
}

function getSnapshot(): Lang {
  if (!loaded && typeof window !== "undefined") {
    loaded = true;
    cache = read();
  }
  return cache;
}

function getServerSnapshot(): Lang {
  return "en";
}

function subscribe(fn: () => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export function useLang(): Lang {
  return useSyncExternalStore(subscribe, getSnapshot, getServerSnapshot);
}

export function setLang(next: Lang): void {
  cache = next;
  loaded = true;
  if (typeof window !== "undefined") {
    try {
      localStorage.setItem(KEY, next);
    } catch {
      /* ignore storage failure */
    }
  }
  listeners.forEach((fn) => fn());
}

export function toggleLang(current: Lang): void {
  setLang(current === "en" ? "np" : "en");
}

export const T = {
  en: {
    searchPlaceholder: "Search wires, CPVC pipes, TMT rebar, brand, SKU...",
    heroTitle: "Nepal's B2B Wholesale Marketplace for Hardware, Cables, Pipes & Steel",
    heroSub: "Factory-direct trade across Birgunj, Kathmandu, Pokhara, Butwal & Biratnagar — 0% goods commission, verified PAN TrustSEAL suppliers, LTL truck pooling & VCTS/POD compliance.",
    hubsLabel: "Trade Hubs",
    allHubs: "All Hubs",
    categoriesLabel: "Launch Categories",
    festivalLabel: "Dashain / Tihar Bulk Deals",
    catalogLabel: "Verified Wholesale Catalog",
    viewBuy: "View / Buy Bulk",
    addToCart: "Add to Cart",
    buyWa: "Buy on WhatsApp",
    postRfq: "Post Bulk RFQ",
    trustSeal: "TrustSEAL Verified",
    moq: "MOQ",
    verifyPanHint: "Verify PAN to unlock exact wholesale slab rates & direct bulk checkout.",
  },
  np: {
    searchPlaceholder: "तार, पीभीसी पाइप, टीएमटी डण्डी, ब्रान्ड वा SKU खोज्नुहोस्...",
    heroTitle: "हार्डवेयर, केबल, पाइप र फलामको नेपालकै थोक B2B बजार",
    heroSub: "वीरगञ्ज, काठमाडौं, पोखरा, बुटवल र विराटनगरबीच सिधै थोक व्यापार — ०% कमिसन, TrustSEAL प्रमाणित विक्रेता र सुरक्षित LTL ढुवानी।",
    hubsLabel: "व्यापारिक हबहरू",
    allHubs: "सबै हब",
    categoriesLabel: "मुख्य श्रेणीहरू",
    festivalLabel: "दशैं / तिहार थोक अफर",
    catalogLabel: "प्रमाणित थोक सामग्री",
    viewBuy: "हेर्नुहोस् / थोक किन्नुहोस्",
    addToCart: "कार्टमा राख्नुहोस्",
    buyWa: "WhatsApp मा किन्नुहोस्",
    postRfq: "थोक कोटेसन (RFQ)",
    trustSeal: "TrustSEAL प्रमाणित",
    moq: "न्यूनतम अर्डर",
    verifyPanHint: "यथार्थ थोक दर र सिधा थोक अर्डर खोल्न PAN प्रमाणित गर्नुहोस्।",
  },
} as const;
