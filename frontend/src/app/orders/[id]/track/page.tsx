"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { Suspense, useEffect, useState } from "react";

import { Money } from "@/components/Money";
import { Button, ErrorNote, Note, Section, StateBadge } from "@/components/ui";
import { api, download } from "@/lib/api";
import type { OrderTracking } from "@/lib/marketplace";
import { useSession } from "@/lib/session";

function TrackingInner() {
  const params = useParams<{ id: string }>();
  const orderId = String(params?.id || "");
  const session = useSession();
  const token = session?.token;

  const [track, setTrack] = useState<OrderTracking | null>(null);
  const [loadedKey, setLoadedKey] = useState("");
  const [error, setError] = useState<string | null>(null);

  const reqKey = token && orderId ? `${token}|${orderId}` : "";

  useEffect(() => {
    if (!reqKey) return;
    let active = true;
    api<OrderTracking>(`/market/orders/${encodeURIComponent(orderId)}/tracking`, { token })
      .then((res) => {
        if (active) {
          setTrack(res);
          setLoadedKey(reqKey);
        }
      })
      .catch((err) => {
        if (active) {
          setError(err instanceof Error ? err.message : "Could not load tracking");
          setLoadedKey(reqKey);
        }
      });
    return () => {
      active = false;
    };
  }, [orderId, token, reqKey]);

  const loading = Boolean(reqKey) && loadedKey !== reqKey;

  if (!session) {
    return (
      <div className="card card-body max-w-md mx-auto text-center space-y-3">
        <h1>Sign in to view live order tracking</h1>
        <Link href="/login" className="btn btn-primary no-underline mx-auto">Sign in</Link>
      </div>
    );
  }

  if (loading) return <div className="h-64 animate-pulse rounded-lg bg-rule/40" />;
  if (!track) return <ErrorNote error={error ?? "Order not found"} />;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="kicker">Live Corridor Order Tracking</p>
          <div className="flex flex-wrap items-center gap-2">
            <h1>Order #{track.order_id}</h1>
            <StateBadge state={track.state} />
            <span className="badge border-ledger/40 text-ledger">
              Suraksha: {track.suraksha_status}
            </span>
          </div>
          <p className="mt-1 text-xs text-ink/65">
            Supplier: <strong>{track.supplier_name}</strong> · Total:{" "}
            <Money paisa={track.total_paisa} />
          </p>
        </div>
        <div className="flex gap-2">
          {track.consignment_id && token ? (
            <Button
              type="button"
              onClick={() =>
                download(
                  `/consignments/${track.consignment_id}/bilty.pdf`,
                  token,
                  `bilty-${track.consignment_id}.pdf`,
                )
              }
              className="text-xs"
            >
              Download Bilty PDF
            </Button>
          ) : null}
          <Link href="/dashboard" className="btn text-xs no-underline">
            ← Dashboard
          </Link>
        </div>
      </div>

      {/* 6-Stage Milestone Stepper */}
      <Section title="Dispatch & POD Milestones">
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {track.stages.map((st, idx) => (
            <div
              key={st.key}
              className={`rounded-lg border p-3.5 text-xs ${
                st.done
                  ? "border-ledger/40 bg-ledger/5"
                  : "border-rule bg-paper/50 opacity-75"
              }`}
            >
              <div className="flex items-center justify-between">
                <span className="font-mono text-[11px] font-bold">
                  STEP {idx + 1}
                </span>
                <span className={`badge ${st.done ? "badge-confirmed" : "badge-draft"}`}>
                  {st.done ? "Completed" : "Pending"}
                </span>
              </div>
              <p className="mt-1.5 text-sm font-semibold text-ink">{st.label}</p>
              {st.at ? (
                <p className="mt-1 font-mono text-[11px] text-ink/60">
                  {st.at.replace("T", " ").slice(0, 19)} UTC
                </p>
              ) : null}
            </div>
          ))}
        </div>
      </Section>

      <div className="grid gap-6 lg:grid-cols-2">
        <Section title="LTL Truck, VCTS & Delivery Info">
          <dl className="grid grid-cols-2 gap-3 text-xs">
            <div>
              <dt className="text-ink/55">VCTS Ack #</dt>
              <dd className="font-mono font-semibold text-ink">{track.vcts_ack_number || "Pending"}</dd>
            </div>
            <div>
              <dt className="text-ink/55">Freight Payment</dt>
              <dd className="font-semibold text-ink">{track.freight_status || "Pending booking"}</dd>
            </div>
            <div>
              <dt className="text-ink/55">Truck / Vehicle</dt>
              <dd className="font-mono font-semibold text-ink">{track.vehicle_no || "Unassigned"}</dd>
            </div>
            <div>
              <dt className="text-ink/55">Carrier</dt>
              <dd className="font-semibold text-ink">{track.carrier_name || "Unassigned"}</dd>
            </div>
            {track.delivery_address_text ? (
              <div className="col-span-2">
                <dt className="text-ink/55">Delivery Destination</dt>
                <dd className="font-medium text-ink">{track.delivery_address_text}</dd>
              </div>
            ) : null}
          </dl>
        </Section>

        <Section title="Corridor Checkpost Pings">
          {track.checkposts.length === 0 ? (
            <Note>No highway checkpost pings recorded yet for this load.</Note>
          ) : (
            <ul className="space-y-2 text-xs">
              {track.checkposts.map((cp, idx) => (
                <li key={idx} className="flex items-start justify-between border-b border-rule/60 pb-2">
                  <div>
                    <p className="font-semibold text-ink">{cp.name}</p>
                    {cp.note ? <p className="text-ink/60">{cp.note}</p> : null}
                  </div>
                  <span className="font-mono text-[11px] text-ink/55">
                    {cp.pinged_at.replace("T", " ").slice(0, 16)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </Section>
      </div>
    </div>
  );
}

export default function TrackOrderPage() {
  return (
    <Suspense fallback={<div className="h-64 animate-pulse rounded-lg bg-rule/40" />}>
      <TrackingInner />
    </Suspense>
  );
}
