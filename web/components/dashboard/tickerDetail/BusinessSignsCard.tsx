"use client";

import React, { useEffect, useState } from "react";
import { clsx } from "clsx";
import { apiUrl } from "@/lib/apiBase";

interface BusinessSigns {
  available: boolean;
  reason?: string;
  count?: number;
  all4?: boolean;
  fresh?: boolean;
  latest_filing?: string | null;
  signs?: Record<"earnings_beat" | "gap_up" | "revenue_accel" | "strength", boolean>;
  values?: { sue?: number | null; gap_vs_spy_pct?: number | null; revenue_yoy_pct_last3?: number[] | null; mom_12_1_pct?: number | null };
  measured?: { all4_winner_pct: number; base_winner_pct: number; all4_beat_spy_pct: number; all4_vs_spy_pts_yr: number; t: number };
}

const LABELS: [keyof NonNullable<BusinessSigns["signs"]>, string][] = [
  ["earnings_beat", "Earnings beat"],
  ["gap_up", "Gap up on earnings day"],
  ["revenue_accel", "Revenue speeding up"],
  ["strength", "Price strength (12 months)"],
];

/** Display only: the 4 business signs that came before big runs in the 2009–25 test. Never feeds BUY/SELL. */
export function BusinessSignsCard({ ticker }: { ticker: string }) {
  const [d, setD] = useState<BusinessSigns | null>(null);
  useEffect(() => {
    const ac = new AbortController();
    fetch(apiUrl(`/api/ticker/${encodeURIComponent(ticker)}/business-signs`), { signal: ac.signal })
      .then((r) => (r.ok ? r.json() : null))
      .then(setD)
      .catch(() => {});
    return () => ac.abort();
  }, [ticker]);
  if (!d || !d.available || !d.signs) return null;
  const v = d.values || {};
  const m = d.measured;
  const detail: Record<string, string> = {
    earnings_beat: v.sue != null ? `surprise score ${v.sue}` : "",
    gap_up: v.gap_vs_spy_pct != null ? `${v.gap_vs_spy_pct >= 0 ? "+" : ""}${v.gap_vs_spy_pct}% vs SPY` : "",
    revenue_accel: v.revenue_yoy_pct_last3 ? `growth ${v.revenue_yoy_pct_last3.map((x) => `${x}%`).join(" → ")}` : "",
    strength: v.mom_12_1_pct != null ? `${v.mom_12_1_pct >= 0 ? "+" : ""}${v.mom_12_1_pct}% (needs +29%)` : "",
  };
  return (
    <section className="rounded-xl border border-slate-700 bg-slate-800/50 px-4 py-3 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <span className={clsx("rounded px-2 py-0.5 text-[13px] font-semibold",
          d.all4 ? "bg-emerald-500/20 text-emerald-300" : "bg-slate-700 text-slate-300")}>
          {d.count}/4 business signs
        </span>
        <span className="text-[12px] text-slate-500">Display only · not a buy signal · unproven live</span>
      </div>
      <ul className="mt-2 grid gap-1 sm:grid-cols-2 text-[13px]">
        {LABELS.map(([k, label]) => (
          <li key={k} className={d.signs![k] ? "text-emerald-300" : "text-slate-500"}>
            {d.signs![k] ? "✓" : "–"} {label}{detail[k] ? <span className="text-slate-500"> · {detail[k]}</span> : null}
          </li>
        ))}
      </ul>
      {m && (
        <p className="mt-2 text-[12px] text-slate-400">
          In 2009–25, stocks with all 4 had a {m.all4_winner_pct}% chance of a top-5% year (vs {m.base_winner_pct}% for any stock),
          beat SPY {m.all4_beat_spy_pct}% of the time and averaged +{m.all4_vs_spy_pts_yr} pts a year vs SPY. Not proven (t {m.t}, needs 3).
          {!d.fresh && d.latest_filing ? ` Last filing ${d.latest_filing} is over 95 days old, so earnings signs are off.` : ""}
        </p>
      )}
    </section>
  );
}
