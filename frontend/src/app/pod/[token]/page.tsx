"use client";

import Link from "next/link";
import { useParams } from "next/navigation";
import { useState } from "react";

import {
  Button,
  Empty,
  ErrorNote,
  Field,
  Input,
  Note,
  Section,
  SignInPrompt,
  StateBadge,
} from "@/components/ui";
import { api } from "@/lib/api";
import { useSession } from "@/lib/session";
import { useApi } from "@/lib/useApi";

type PodLoad = {
  id: number;
  state: string;
  carrier_name: string;
  vehicle_no: string | null;
  consignments: {
    id: number;
    order_id: number;
    zone_name: string;
    freight_status: string;
    vcts_acked: boolean;
  }[];
};

export default function PodPage() {
  const session = useSession();
  const token = session?.token;
  const params = useParams<{ token: string }>();
  const load = useApi<PodLoad>(session ? `/loads/${params.token}` : null, token);

  if (!session) return <SignInPrompt />;
  if (session.tenant?.kind !== "supplier") {
    return <Note>POD verification is the supplier dispatch step; buyers receive the delivery OTP.</Note>;
  }

  const data = load.data;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <p className="kicker">Proof of delivery</p>
          <h1 className="tabular-nums">Load #{params.token}</h1>
        </div>
        <Link href="/loads" className="link text-sm">
          ← Loads
        </Link>
      </div>

      <ErrorNote error={load.error} />

      {data ? (
        <Section
          title={`${data.carrier_name}${data.vehicle_no ? ` · ${data.vehicle_no}` : ""}`}
          action={<StateBadge state={data.state} />}
        >
          {data.state === "delivered_pending_verification" ? (
            data.consignments.length ? (
              <ul className="divide-y divide-rule">
                {data.consignments.map((c) => (
                  <PodRow key={c.id} loadId={data.id} consignment={c} token={token} />
                ))}
              </ul>
            ) : (
              <Empty>No consignments on this load.</Empty>
            )
          ) : (
            <Note>
              Photo + OTP verification opens after POD submission (state
              <code> delivered_pending_verification</code>). The load is
              <code> {data.state}</code>.
            </Note>
          )}
        </Section>
      ) : null}
    </div>
  );
}

function PodRow({
  loadId,
  consignment,
  token,
}: {
  loadId: number;
  consignment: PodLoad["consignments"][number];
  token?: string;
}) {
  const [file, setFile] = useState<File | null>(null);
  const [code, setCode] = useState("");
  const [message, setMessage] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function run(action: () => Promise<string>) {
    setBusy(true);
    setError(null);
    setMessage(null);
    try {
      setMessage(await action());
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  }

  const upload = () =>
    run(async () => {
      if (!file) throw new Error("choose a photo first");
      if (file.size > 10 * 1024 * 1024) throw new Error("photo exceeds the 10 MB cap");
      await api(`/loads/${loadId}/pod-photos`, {
        method: "POST",
        raw: await file.arrayBuffer(),
        contentType: file.type,
        token,
        extraHeaders: { "X-Consignment-Id": String(consignment.id) },
      });
      return "Photo stored on the immutable document chain.";
    });

  const requestOtp = () =>
    run(async () => {
      await api(`/consignments/${consignment.id}/pod/request-otp`, { method: "POST", token });
      return "OTP sent to the buyer's registered owner phone.";
    });

  const verify = () =>
    run(async () => {
      const out = await api<{ pod_verified: boolean; load_state: string }>(
        `/consignments/${consignment.id}/pod/verify`,
        { method: "POST", token, body: { code } },
      );
      return `Verified: ${out.pod_verified} · load now ${out.load_state}.`;
    });

  return (
    <li className="space-y-2 py-3">
      <div className="row text-sm">
        <span className="font-mono text-xs">C#{consignment.id}</span>
        <span className="text-ink/60">order #{consignment.order_id}</span>
        <span>{consignment.zone_name}</span>
      </div>

      <div className="row items-end">
        <Field label="POD photo" hint="JPEG/PNG/WebP, max 10 MB.">
          <input
            type="file"
            accept="image/jpeg,image/png,image/webp"
            className="input w-56"
            onChange={(e) => setFile(e.target.files?.[0] ?? null)}
          />
        </Field>
        <Button disabled={busy || !file} onClick={upload}>
          Upload photo
        </Button>
      </div>

      <div className="row items-end">
        <Button disabled={busy} onClick={requestOtp}>
          Request OTP
        </Button>
        <Field label="Delivery OTP">
          <Input
            className="w-28"
            inputMode="numeric"
            maxLength={6}
            value={code}
            onChange={(e) => setCode(e.target.value)}
          />
        </Field>
        <Button variant="primary" disabled={busy || code.length !== 6} onClick={verify}>
          Verify & complete
        </Button>
      </div>

      {message ? <Note tone="ok">{message}</Note> : null}
      <ErrorNote error={error} />
    </li>
  );
}
