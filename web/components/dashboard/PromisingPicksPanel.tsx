"use client";

import { useEffect, useState } from "react";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "";

type Pick = { ticker: string; close: number; rank: number };
type Row = { as_of: string; status: string; sessions: number; through?: string; return_pct?: number | null; spy_pct?: number; excess_pct?: number | null; trend_ok?: boolean; gated_return_pct?: number | null };
type Resp = {
  tier: string;
  backtest: { excess_t: number; beat_spy_months_pct: number; months: number; by_period?: Record<string, number> } | null;
  latest: { as_of: string; universe_n: number; picks: Pick[]; trend_ok?: boolean } | null;
  record: Row[];
  next_list_in_sessions?: number | null;
  live: { months: number; avg_excess_pct: number; beat_spy_months: number; cum_return_pct: number; cum_spy_pct: number; cum_gated_pct?: number; gated_cash_months?: number } | null;
};

const sgn = (v: number) => `${v >= 0 ? "+" : ""}${v.toFixed(1)}%`;

export function PromisingPicksPanel({ onTickerClick }: { onTickerClick?: (t: string) => void }) {
  const [d, setD] = useState<Resp | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    fetch(`${API_BASE}/api/research/promising-picks`)
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then(setD)
      .catch((e) => setErr(String(e.message || e)));
  }, []);
  if (err) return <p className="text-[13px] text-slate-500">Promising picks unavailable ({err}).</p>;
  if (!d) return <p className="text-[13px] text-slate-500">Loading…</p>;
  const open = d.record.find((r) => r.status === "open");
  return (
    <div className="space-y-3 text-[13px]">
      <div className="flex flex-wrap items-center gap-2">
        <span className="rounded-full border border-amber-500/40 bg-amber-500/10 px-2 py-0.5 text-[12px] font-semibold text-amber-200">
          Promising, not proven
        </span>
        <span className="text-slate-400">Research list · same for everyone · doesn&apos;t change any call</span>
      </div>
      <p className="leading-snug text-slate-400">
        Each month our stock-ranking model picks its top 10% of the S&amp;P 500 (equal weight, held a month), and we score
        the list against SPY. Its history test cleared our &quot;promising&quot; bar (t {d.backtest?.excess_t.toFixed(1) ?? "—"}; proven needs 3.0),
        with most of the edge before 2021. This live record decides whether it ever becomes a signal.
      </p>
      {d.live ? (
        <div className="grid grid-cols-2 gap-2 tabular-nums sm:grid-cols-4">
          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-2">
            <p className="text-[11px] text-slate-500">Live months</p>
            <p className="font-semibold text-slate-100">{d.live.months}</p>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-2">
            <p className="text-[11px] text-slate-500">Beat SPY</p>
            <p className="font-semibold text-slate-100">{d.live.beat_spy_months} of {d.live.months}</p>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-2">
            <p className="text-[11px] text-slate-500">Total vs SPY</p>
            <p className="font-semibold text-slate-100">{sgn(d.live.cum_return_pct)} vs {sgn(d.live.cum_spy_pct)}</p>
          </div>
          <div className="rounded-lg border border-slate-800 bg-slate-900/60 p-2" title="Same picks, but cash for any month that starts with SPY below its 200-day average">
            <p className="text-[11px] text-slate-500">With trend gate</p>
            <p className="font-semibold text-slate-100">
              {d.live.cum_gated_pct != null ? sgn(d.live.cum_gated_pct) : "—"}
              {d.live.gated_cash_months ? <span className="text-[11px] font-normal text-slate-500"> · {d.live.gated_cash_months} in cash</span> : null}
            </p>
          </div>
        </div>
      ) : (
        <p className="text-slate-500">No finished month yet. Each list is scored when the next one is picked, about every 21 trading days.</p>
      )}
      {d.latest ? (
        <div>
          <p className="mb-1.5 text-slate-400">
            Current list from {d.latest.as_of} ({d.latest.picks.length} of {d.latest.universe_n})
            {open && open.return_pct != null && open.spy_pct != null && (
              <span className="tabular-nums">
                {" "}· so far {sgn(open.return_pct)} vs SPY {sgn(open.spy_pct)}
                {open.through ? ` (prices through ${open.through})` : ""}
              </span>
            )}
            {d.next_list_in_sessions != null && (
              <span> · new list {d.next_list_in_sessions > 0 ? `in about ${d.next_list_in_sessions} trading days` : "after the next close"}</span>
            )}
            {d.latest.trend_ok === false && <span> · trend gate: SPY below its 200-day average, so the gated line is in cash this month</span>}
          </p>
          <div className="flex flex-wrap gap-1.5">
            {d.latest.picks.map((p) => (
              <button
                key={p.ticker}
                type="button"
                onClick={() => onTickerClick?.(p.ticker)}
                className="rounded-md border border-slate-700 px-1.5 py-0.5 font-mono text-[12px] text-slate-200 hover:border-slate-500"
              >
                {p.ticker}
              </button>
            ))}
          </div>
          <p className="mt-1.5 text-[12px] text-slate-500">Not buy calls: open a ticker to see its own checks, entry band and stop.</p>
        </div>
      ) : (
        <p className="text-slate-500">The first list is picked after the next market close.</p>
      )}
    </div>
  );
}
