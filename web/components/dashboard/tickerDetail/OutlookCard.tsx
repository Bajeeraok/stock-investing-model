"use client";

import React, { useEffect, useState } from "react";
import { clsx } from "clsx";
import { Area, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { apiUrl } from "@/lib/apiBase";
import { ProbBar } from "./viz";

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
  price?: number;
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
const SHORT: Record<number, string> = { 5: "1w", 21: "1m", 63: "3m", 126: "6m", 252: "1y" };

function FanChart({ price, horizons }: { price: number; horizons: OutlookHorizon[] }) {
  const data = [
    { x: "Now", bad: [price, price], mid: [price, price], typical: price },
    ...horizons.map((h) => ({
      x: SHORT[h.days] ?? h.label,
      bad: [h.bad_case, h.range_low],
      mid: [h.range_low, h.range_high],
      typical: h.target,
    })),
  ];
  return (
    <div className="mt-2 h-44 w-full">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={data} margin={{ top: 6, right: 8, bottom: 0, left: 0 }}>
          <XAxis dataKey="x" tick={{ fill: "#94a3b8", fontSize: 11 }} axisLine={false} tickLine={false} />
          <YAxis
            domain={["auto", "auto"]}
            tick={{ fill: "#94a3b8", fontSize: 11 }}
            axisLine={false}
            tickLine={false}
            width={48}
            tickFormatter={(v: number) => usd(v)}
          />
          <Tooltip
            contentStyle={{ background: "#0f172a", border: "1px solid #334155", fontSize: 12 }}
            formatter={(v: unknown, name: string) =>
              Array.isArray(v) ? [`${usd(v[0])}–${usd(v[1])}`, name] : [usd(Number(v)), name]
            }
          />
          <Area type="monotone" dataKey="bad" name="Bad case to low end" stroke="none" fill="rgba(244,63,94,0.18)" />
          <Area type="monotone" dataKey="mid" name="Likely range" stroke="none" fill="rgba(16,185,129,0.28)" />
          <Line type="monotone" dataKey="typical" name="Typical" stroke="#e2e8f0" strokeWidth={2} dot={{ r: 2.5 }} />
          <ReferenceLine y={price} stroke="#64748b" strokeDasharray="4 4" />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}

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
        <span className="text-[12px] text-slate-500">Display only · from this ticker&apos;s own price history · not a buy signal</span>
      </div>
      {d.reason && <p className="mt-1 text-[13px] text-slate-300">{d.reason}</p>}
      {d.price != null && <FanChart price={d.price} horizons={d.horizons} />}
      {(() => {
        const h3 = d.horizons.find((h) => h.days === 63);
        if (!h3 || d.price == null) return null;
        const pct = (v: number) => `${v >= d.price! ? "+" : ""}${((v / d.price! - 1) * 100).toFixed(1)}%`;
        const tags = [
          { k: "Good", v: h3.range_high, c: "border-emerald-500/40 text-emerald-300" },
          { k: "Typical", v: h3.target, c: "border-slate-500/50 text-slate-200" },
          { k: "Bad", v: h3.bad_case, c: "border-rose-500/40 text-rose-300" },
        ];
        return (
          <div className="mb-2 flex flex-wrap items-center gap-1.5 text-[12px] tabular-nums">
            <span className="text-slate-400">In 3 months:</span>
            {tags.map((t) => (
              <span key={t.k} className={clsx("rounded-full border px-2 py-0.5", t.c)}>
                {t.k} {usd(t.v)} <span className="opacity-70">{pct(t.v)}</span>
              </span>
            ))}
          </div>
        );
      })()}
      <div className="flex flex-wrap gap-x-3 text-[11px] text-slate-500">
        <span><span className="mr-1 inline-block h-2 w-3 rounded-sm bg-emerald-500/40" />Likely range (middle half)</span>
        <span><span className="mr-1 inline-block h-2 w-3 rounded-sm bg-rose-500/30" />Down to the bad case (worst 10%)</span>
        <span><span className="mr-1 inline-block h-0.5 w-3 bg-slate-200 align-middle" />Typical</span>
        <span>Dashed: today</span>
      </div>
      <ul className="mt-3 space-y-3 text-[13px]">
        {d.horizons.map((h) => {
          const m = modelFor(h.days);
          return (
            <li key={h.days} className="leading-snug">
              <div className="flex items-center gap-2">
                <span className="w-16 shrink-0 text-[12px] text-slate-400">{h.label}</span>
                <ProbBar
                  pct={h.up_pct}
                  marker={50}
                  markerLabel="50% = coin flip"
                  tone={h.lean === "Leans up" ? "emerald" : h.lean === "Leans down" ? "rose" : "slate"}
                />
                <span className="w-10 shrink-0 text-right font-mono text-[12px] text-slate-200" title={`${h.up_pct}% chance higher`}>{h.up_pct}%</span>
              </div>
              <div className="mt-0.5 pl-[4.5rem] flex flex-wrap gap-x-3 text-[12px] tabular-nums text-slate-400">
                <span className={clsx("font-semibold",
                  h.lean === "Leans up" ? "text-emerald-300" : h.lean === "Leans down" ? "text-rose-300" : "text-slate-300")}>
                  {h.lean}
                </span>
                <span>Typical <span className="text-slate-200">{usd(h.target)}</span> ({h.median_pct >= 0 ? "+" : ""}{h.median_pct}%)</span>
                <span>Range {usd(h.range_low)}–{usd(h.range_high)}</span>
                <span>Bad <span className="text-rose-300/90">{usd(h.bad_case)}</span></span>
                {h.thin && <span className="text-amber-400/80">Low confidence</span>}
              </div>
              <p className="pl-[4.5rem] text-[11.5px] text-slate-500">
                From {h.independent_n} separate past {h.label} stretches
                {h.basis === "similar setups" ? " that started from a setup like today" : " (all days; too few started like today)"}
              </p>
              {m && (
                <p className="pl-[4.5rem] text-[11.5px] text-slate-500">ML model (separate, not in the chart): {Math.round(m.ml_prob!)}% chance of +{m.ml_target_gain_pct}% (unproven)</p>
              )}
            </li>
          );
        })}
      </ul>
      <details className="mt-3 text-[12px] text-slate-500">
        <summary className="cursor-pointer">How it&apos;s built</summary>
        From {d.history_years} years of this ticker&apos;s prices{d.setup ? `; short periods use past days like today (${d.setup}) when there are enough` : ""}.
        Uses the stock&apos;s own swings with a market-average drift, since one stock&apos;s past run doesn&apos;t reliably repeat.
        Likely range = middle 50% of outcomes; bad case = worst 10%.
        Prices only: earnings, valuation, news and the ML model don&apos;t move these numbers. The ML line under a period is a separate model, shown for comparison.
      </details>
    </section>
  );
}
