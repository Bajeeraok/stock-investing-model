"use client";

import React, { useEffect, useState } from "react";
import { clsx } from "clsx";
import { apiUrl } from "@/lib/apiBase";

interface OutlookHorizon {
  label: string;
  days: number;
  lean: "Leans up" | "Leans down" | "Even odds";
  up_pct: number;
  median_pct: number;
  target: number;
  range_low: number;
  range_high: number;
  bad_case: number;
  bad_case_pct: number;
  basis: "similar setups" | "all days";
  n: number;
  independent_n: number;
  thin: boolean;
}

interface Outlook {
  available: boolean;
  reason?: string;
  setup?: string | null;
  history_years?: number;
  horizons?: OutlookHorizon[];
}

interface ModelHorizon {
  ml_prob?: number;
  ml_target_gain_pct?: number;
  ml_horizon_days?: number;
}

const usd = (x: number) => `$${x >= 100 ? x.toFixed(0) : x.toFixed(2)}`;

/** Display only: per-period outlook from this ticker's own past. Never feeds BUY/SELL. */
export function OutlookCard({ ticker, modelHorizons }: { ticker: string; modelHorizons?: Record<string, ModelHorizon> | null }) {
  const [d, setD] = useState<Outlook | null>(null);
  useEffect(() => {
    const ac = new AbortController();
    fetch(apiUrl(`/api/ticker/${encodeURIComponent(ticker)}/outlook`), { signal: ac.signal })
      .then((r) => (r.ok ? r.json() : null))
      .then(setD)
      .catch(() => {});
    return () => ac.abort();
  }, [ticker]);
  if (!d || !d.available || !d.horizons?.length) return null;
  const model = Object.values(modelHorizons || {}).filter((m) => m?.ml_prob != null && m.ml_horizon_days);
  const modelFor = (days: number) => model.find((m) => Math.abs((m.ml_horizon_days ?? 0) - days) <= days * 0.25);
  return (
    <section className="rounded-xl border border-slate-700 bg-slate-800/50 px-4 py-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-semibold text-slate-100">Outlook by period</span>
        <span className="text-[12px] text-slate-500">Display only · from this ticker&apos;s past · not a buy signal</span>
      </div>
      {d.reason && <p className="mt-1 text-[13px] text-slate-300">{d.reason}</p>}
      <ul className="mt-2 space-y-1.5 text-[13px]">
        {d.horizons.map((h) => {
          const m = modelFor(h.days);
          return (
            <li key={h.days} className="leading-snug">
              <span className="font-medium text-slate-200">{h.label}:</span>{" "}
              <span className={clsx("font-semibold",
                h.lean === "Leans up" ? "text-emerald-300" : h.lean === "Leans down" ? "text-rose-300" : "text-slate-300")}>
                {h.lean}
              </span>{" "}
              <span className="text-slate-300">
                ({h.up_pct}% chance higher). Typical {usd(h.target)} ({h.median_pct >= 0 ? "+" : ""}{h.median_pct}%), likely range{" "}
                {usd(h.range_low)}–{usd(h.range_high)}, bad case {usd(h.bad_case)}.
              </span>
              {m && (
                <span className="text-slate-500"> Model: {Math.round(m.ml_prob!)}% chance of +{m.ml_target_gain_pct}% (unproven).</span>
              )}
              {h.thin && <span className="text-amber-400/80"> Few past periods, low confidence.</span>}
            </li>
          );
        })}
      </ul>
      <p className="mt-2 text-[12px] text-slate-500">
        From {d.history_years} years of this ticker&apos;s prices{d.setup ? `; short periods use past days like today (${d.setup}) when there are enough` : ""}.
        Uses the stock&apos;s own swings with a market-average drift, since one stock&apos;s past run doesn&apos;t reliably repeat.
        Likely range = middle 50% of outcomes; bad case = worst 10%.
      </p>
    </section>
  );
}
