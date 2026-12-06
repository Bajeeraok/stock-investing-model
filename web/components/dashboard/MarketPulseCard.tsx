"use client";

import React, { useEffect, useState } from "react";
import { clsx } from "clsx";
import { AlertTriangle } from "lucide-react";
import { apiUrl } from "@/lib/apiBase";
import { CalibrationChart, PriceStrip, ProbBar, SplitBar, type StripMark } from "./tickerDetail/viz";
import { RangeHistoryChart } from "./tickerDetail/RangeHistoryChart";

interface Levels {
  prev_close: number;
  expected_open?: number | null;
  open?: number | null;
  last?: number | null;
  close_low: number | null;
  close_mid?: number | null;
  close_high: number | null;
}
interface KeyLevel {
  price: number;
  labels: string[];
  dist_pct: number;
  p_reach?: number;
}
interface KeyLevels {
  anchor: number;
  support: KeyLevel[];
  resistance: KeyLevel[];
  vol_index?: string;
}
interface PreOpen {
  expected_gap_pct: number;
  lean: "BEARISH" | "BULLISH" | "MIXED";
  p_close_red: number;
  p_close_green: number;
  eod_range_pct: { q10: number; q50: number; q90: number };
  similar_days: number;
  high_risk: boolean;
  risk_reasons: string[];
  engine_bias?: string | null;
  note: string;
  preview?: boolean;
  as_of?: string;
  ref_close_date?: string;
  levels?: Levels | null;
  key_levels?: KeyLevels | null;
}
interface Intraday {
  move_so_far_pct: number;
  minutes_since_open: number;
  range80_pct: [number, number];
  p_close_green: number;
  actual_gap_pct?: number;
  note: string;
  as_of?: string;
  ref_close_date?: string;
  levels?: Levels | null;
  key_levels?: KeyLevels | null;
}
interface SlotSummary {
  days: number;
  direction_hit_pct: number | null;
  direction_calls: number;
  range_coverage_pct: number | null;
}
interface ScoredDay {
  date: string;
  actual_gap_pct?: number | null;
  actual_close_pct: number;
  pre_open?: { lean: string; hit: boolean | null; in_range: boolean | null; late?: boolean };
  "10:30"?: { call: string; hit: boolean; in_range: boolean };
  "12:30"?: { call: string; hit: boolean; in_range: boolean };
}
interface LogRow {
  date: string;
  symbol: string;
  lean: string | null;
  p_close_red: number | null;
  open_pred: number | null;
  open_actual: number;
  close_mid: number | null;
  close_actual: number;
  close_actual_pct: number;
  range: [number | null, number | null];
  range_result: "inside" | "above" | "below" | null;
  direction_right: boolean | null;
}
interface LogSummary {
  days: number;
  direction_calls: number;
  direction_right_pct: number | null;
  in_range_pct: number | null;
  closed_above: number;
  closed_below: number;
  avg_abs_open_err_pct: number | null;
  avg_close_err_pct: number | null;
}
export interface MarketPulse {
  as_of: string;
  ref_close_date?: string;
  phase: "pre_open" | "intraday" | "closed";
  pre_open: PreOpen | null;
  intraday: Intraday | null;
  qqq?: { pre_open: PreOpen | null; intraday: Intraday | null } | null;
  vix?: { last: number | null; pct: number | null };
  scorecard?: {
    summary: Record<string, SlotSummary>;
    days: ScoredDay[];
    daily_log?: { summary: Record<string, LogSummary>; days: LogRow[] };
    calibration?: {
      by_slot?: Record<string, { days: number; direction_hit_pct: number; range_coverage_pct: number }>;
      green_odds?: { range: [number, number]; n: number; avg_said_pct: number; closed_green_pct: number }[];
    };
  } | null;
  disclaimer: string;
}

const pct = (n: number | null | undefined, d = 2) => (n == null ? "—" : `${n >= 0 ? "+" : ""}${n.toFixed(d)}%`);
const tone = (lean?: string) =>
  lean === "BEARISH" ? "text-red-400" : lean === "BULLISH" ? "text-emerald-400" : "text-slate-300";
const mark = (v: boolean | null | undefined) =>
  v == null ? <span className="text-slate-600">—</span> : v ? <span className="text-emerald-400">✓</span> : <span className="text-red-400">✗</span>;

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** "2026-11-05" → "Nov 5 close"; falls back to "yesterday" when the date is unknown. */
const closeLabel = (d?: string | null) => {
  const m = d && /^(\d{4})-(\d{2})-(\d{2})/.exec(d);
  return m ? `${MONTHS[Number(m[2]) - 1]} ${Number(m[3])} close` : "yesterday";
};
/** ISO timestamp → "Nov 6, 8:18 AM ET". */
const asOfEt = (iso?: string | null) => {
  if (!iso) return null;
  const t = new Date(iso);
  if (Number.isNaN(t.getTime())) return null;
  return `${t.toLocaleString("en-US", { timeZone: "America/New_York", month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })} ET`;
};
const usd = (n: number | null | undefined) =>
  n == null ? "—" : `$${n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const withDate = (note: string, label: string) => note.replace(/vs yesterday/g, `vs ${label}`);

const nearestLevels = (kl?: KeyLevels | null): StripMark[] => [
  ...(kl?.resistance[0] ? [{ v: kl.resistance[0].price, label: "Resistance", color: "#f87171" }] : []),
  ...(kl?.support[0] ? [{ v: kl.support[0].price, label: "Support", color: "#a3e635" }] : []),
];

function OddsSplit({ green }: { green: number }) {
  const g = Math.round(green * 100);
  return (
    <SplitBar
      className="mt-1.5"
      segments={[
        { pct: g, label: "Close green", cls: "bg-emerald-500/70" },
        { pct: 100 - g, label: "Close red", cls: "bg-rose-500/70" },
      ]}
    />
  );
}

function KeyLevelsLine({ kl, anchorLabel }: { kl?: KeyLevels | null; anchorLabel: string }) {
  if (!kl || (!kl.support.length && !kl.resistance.length)) return null;
  const fmt = (x: KeyLevel) => (
    <span key={x.price}>
      {usd(x.price)} <span className="text-slate-500">({x.labels.join(" · ")}, {pct(x.dist_pct)})</span>
      {x.p_reach != null && <span className="text-slate-300"> {Math.round(x.p_reach * 100)}% reach</span>}
    </span>
  );
  const join = (xs: KeyLevel[]) =>
    xs.length ? xs.map((x, i) => <React.Fragment key={x.price}>{i > 0 && " · "}{fmt(x)}</React.Fragment>) : "—";
  return (
    <div className="text-[13px] text-slate-200 mt-1 tabular-nums space-y-0.5">
      <p>
        <span className="text-red-400">Resistance</span> {join(kl.resistance)}
      </p>
      <p>
        <span className="text-emerald-400">Support</span> {join(kl.support)}
      </p>
      <p className="text-[12px] text-slate-500">
        Nearest levels vs {anchorLabel} {usd(kl.anchor)}: prior-day high/low/close, floor pivots, 5/20-day swings.
        {kl.vol_index
          ? ` "Reach" = chance price touches it before today's close, from distance, ${kl.vol_index} and time left. Once touched, these levels have not held better than random prices.`
          : " Reference levels, not predictions."}
      </p>
    </div>
  );
}

function PreOpenBlock({ sym, pre, refLabel, asOf }: { sym: string; pre: PreOpen; refLabel: string; asOf: string }) {
  const lv = pre.levels;
  return (
    <div className={clsx("rounded-lg border px-3 py-2", pre.high_risk ? "border-red-500/50 bg-red-500/10" : "border-slate-700 bg-slate-800/40")}>
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span className="text-[13px] uppercase tracking-wide text-slate-400">{pre.preview ? `Next session preview (${sym})` : `Pre-open (${sym})`}</span>
        <span className={clsx("font-semibold", tone(pre.lean))}>{pre.lean}</span>
        <span className="text-slate-300 tabular-nums">Open {pct(pre.expected_gap_pct)}</span>
        {pre.high_risk && (
          <span className="inline-flex items-center gap-1 text-red-300 font-semibold">
            <AlertTriangle className="h-3.5 w-3.5" /> High-risk day
          </span>
        )}
      </div>
      <OddsSplit green={pre.p_close_green} />
      {lv && (
        <div className="mt-1">
          <PriceStrip
            fmt={usd}
            bands={[{ lo: lv.close_low, hi: lv.close_high, cls: "bg-emerald-500/35", label: `Likely close ${usd(lv.close_low)}–${usd(lv.close_high)} (8 in 10 days)` }]}
            marks={[
              { v: lv.prev_close, label: refLabel, color: "#94a3b8" },
              { v: lv.expected_open, label: "Open ≈", color: "#60a5fa" },
              { v: lv.close_mid, label: "Median close", color: "#34d399" },
              ...nearestLevels(pre.key_levels),
            ]}
          />
        </div>
      )}
      <p className="text-[12px] text-slate-500 mt-0.5">
        As of {asOfEt(pre.as_of ?? asOf) ?? "—"} · vs {sym}&apos;s {refLabel}
        {pre.risk_reasons.length > 0 && <span className="text-red-300"> · {pre.risk_reasons.join(" · ")}</span>}
      </p>
      <details className="mt-1">
        <summary className="cursor-pointer text-[12px] text-slate-400">Support, resistance and notes</summary>
        <KeyLevelsLine kl={pre.key_levels} anchorLabel={lv?.expected_open != null ? "expected open" : "prior close"} />
        <p className="text-[13px] text-slate-400 mt-1 tabular-nums">
          Likely close {pct(pre.eod_range_pct.q10)} to {pct(pre.eod_range_pct.q90)} vs {refLabel} (median {pct(pre.eod_range_pct.q50)}).
          {pre.engine_bias && ` Engine: ${pre.engine_bias}.`}
        </p>
        <p className="text-[13px] text-slate-500 mt-0.5">{withDate(pre.note, refLabel)}</p>
      </details>
    </div>
  );
}

function IntradayBlock({ sym, intra, phase, asOf }: { sym: string; intra: Intraday; phase: MarketPulse["phase"]; asOf: string }) {
  const refLabel = closeLabel(intra.ref_close_date);
  const lv = intra.levels;
  return (
    <div className="rounded-lg border border-slate-700 bg-slate-800/40 px-3 py-2">
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span className="text-[13px] uppercase tracking-wide text-slate-400">{phase === "intraday" ? `Intraday (${sym})` : `Today's close (${sym})`}</span>
        <span className={clsx("font-semibold tabular-nums", intra.move_so_far_pct >= 0 ? "text-emerald-400" : "text-red-400")}>
          {pct(intra.move_so_far_pct)} so far
        </span>
        {phase === "intraday" && (
          <>
            <span className="text-slate-300 tabular-nums">
              Likely close {pct(intra.range80_pct[0])} to {pct(intra.range80_pct[1])}
            </span>
            <span className="text-slate-300 tabular-nums">Close green {Math.round(intra.p_close_green * 100)}%</span>
          </>
        )}
      </div>
      {phase === "intraday" && <OddsSplit green={intra.p_close_green} />}
      {lv && (
        <div className="mt-1">
          <PriceStrip
            fmt={usd}
            bands={phase === "intraday" ? [{ lo: lv.close_low, hi: lv.close_high, cls: "bg-emerald-500/35", label: `Likely close ${usd(lv.close_low)}–${usd(lv.close_high)} (8 in 10 days)` }] : []}
            marks={[
              { v: lv.prev_close, label: refLabel, color: "#94a3b8" },
              { v: lv.open, label: "Open", color: "#60a5fa" },
              { v: lv.last, label: phase === "intraday" ? "Now" : "Close", color: "#f1f5f9" },
              ...(phase === "intraday" ? [{ v: lv.close_mid, label: "Median close", color: "#34d399" }] : []),
              ...nearestLevels(intra.key_levels),
            ]}
          />
        </div>
      )}
      <p className="text-[12px] text-slate-500 mt-0.5">
        As of {asOfEt(intra.as_of ?? asOf) ?? "—"} · % vs {sym}&apos;s {refLabel}
      </p>
      <details className="mt-1">
        <summary className="cursor-pointer text-[12px] text-slate-400">Support, resistance and notes</summary>
        <KeyLevelsLine kl={intra.key_levels} anchorLabel={phase === "intraday" ? "price now" : "close"} />
        {phase === "intraday" && <p className="text-[13px] text-slate-500 mt-0.5">{withDate(intra.note, refLabel)}</p>}
      </details>
    </div>
  );
}

const RESULT_LABEL = { inside: "Inside", above: "Above top", below: "Below bottom" } as const;

function DailyLog({ log }: { log: NonNullable<NonNullable<MarketPulse["scorecard"]>["daily_log"]> }) {
  return (
    <div>
      <p className="text-[13px] text-slate-400 mb-1">Daily log · pre-open call vs actual</p>
      <table className="w-full text-[12px] tabular-nums">
        <thead className="text-slate-500">
          <tr className="text-left">
            <th className="pr-2 font-normal" />
            <th className="pr-2 font-normal">Direction</th>
            <th className="pr-2 font-normal">In range</th>
            <th className="pr-2 font-normal">Open off</th>
            <th className="font-normal">Close vs mid</th>
          </tr>
        </thead>
        <tbody>
          {Object.entries(log.summary).map(([sym, s]) => (
            <tr key={sym} className="text-slate-300 whitespace-nowrap">
              <td className="pr-2 font-mono" title={`${s.days} days`}>{sym}</td>
              <td className="pr-2" title={`${s.direction_calls} calls`}>{s.direction_right_pct != null ? `${s.direction_right_pct}%` : "—"}</td>
              <td className="pr-2" title={`${s.closed_above} closed above, ${s.closed_below} below`}>{s.in_range_pct != null ? `${s.in_range_pct}%` : "—"}</td>
              <td className="pr-2">{s.avg_abs_open_err_pct != null ? `${s.avg_abs_open_err_pct}%` : "—"}</td>
              <td>{pct(s.avg_close_err_pct)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <div className="mt-2 grid gap-3 sm:grid-cols-2">
        {Object.keys(log.summary).map((sym) => (
          <div key={sym}>
            <p className="text-[12px] text-slate-400">{sym} · 80% close range vs actual close</p>
            <RangeHistoryChart
              height={140}
              rows={log.days
                .filter((r) => r.symbol === sym)
                .slice(0, 20)
                .map((r) => ({ date: r.date, lo: r.range[0], hi: r.range[1], mid: r.close_mid, actual: r.close_actual, inside: r.range_result === "inside" }))}
            />
          </div>
        ))}
      </div>
      <details className="mt-1">
        <summary className="cursor-pointer text-[12px] text-slate-400">Daily numbers</summary>
      <div className="overflow-x-auto mt-1">
        <table className="w-full text-[13px] min-w-[560px] tabular-nums">
          <thead>
            <tr className="text-left text-slate-500 border-b border-slate-700">
              <th className="py-1 pr-2 font-medium">Date</th>
              <th className="py-1 pr-2 font-medium"></th>
              <th className="py-1 pr-2 font-medium">Open pred → actual</th>
              <th className="py-1 pr-2 font-medium">Close median → actual</th>
              <th className="py-1 pr-2 font-medium">80% range</th>
              <th className="py-1 pr-2 font-medium">In range?</th>
              <th className="py-1 font-medium">Direction</th>
            </tr>
          </thead>
          <tbody>
            {log.days.slice(0, 20).map((r) => (
              <tr key={`${r.date}-${r.symbol}`} className="border-b border-slate-800 text-slate-300">
                <td className="py-1 pr-2 font-mono">{r.date.slice(5)}</td>
                <td className="py-1 pr-2 font-mono">{r.symbol}</td>
                <td className="py-1 pr-2">
                  {usd(r.open_pred)} → {usd(r.open_actual)}
                </td>
                <td className="py-1 pr-2">
                  {usd(r.close_mid)} →{" "}
                  <span className={r.close_actual_pct >= 0 ? "text-emerald-400" : "text-red-400"}>
                    {usd(r.close_actual)} ({pct(r.close_actual_pct)})
                  </span>
                </td>
                <td className="py-1 pr-2">
                  {usd(r.range[0])}–{usd(r.range[1])}
                </td>
                <td className={clsx("py-1 pr-2", r.range_result === "inside" ? "text-emerald-400" : "text-red-400")}>
                  {r.range_result ? RESULT_LABEL[r.range_result] : "—"}
                </td>
                <td className="py-1">
                  <span className={tone(r.lean ?? undefined)}>{r.lean ?? "—"}</span>
                  {r.p_close_red != null && <span className="text-slate-500"> {Math.round(r.p_close_red * 100)}% red</span>}{" "}
                  {mark(r.direction_right)}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      </details>
    </div>
  );
}

function HitGrid({ days }: { days: ScoredDay[] }) {
  const cols = days.slice(0, 20).reverse();
  const max = Math.max(1, ...cols.map((d) => Math.abs(d.actual_close_pct)));
  const cell = (v: boolean | null | undefined, late?: boolean) => (
    <div
      className={clsx(
        "h-3.5 rounded-sm",
        late || v == null ? "bg-slate-700/50" : v ? "bg-emerald-500/75" : "bg-rose-500/75",
      )}
    />
  );
  const rows: [string, (d: ScoredDay) => React.ReactNode][] = [
    ["Pre-open", (d) => cell(d.pre_open?.hit, d.pre_open?.late)],
    ["10:30", (d) => cell(d["10:30"]?.hit)],
    ["12:30", (d) => cell(d["12:30"]?.hit)],
  ];
  const grid = { gridTemplateColumns: `3.25rem repeat(${cols.length}, minmax(0, 1fr))` };
  return (
    <div className="mt-2 overflow-x-auto">
      <div className="min-w-[300px] space-y-1">
        <div className="grid items-center gap-0.5" style={grid}>
          <span className="text-[11px] text-slate-500">SPY close</span>
          {cols.map((d) => (
            <div key={d.date} className="relative h-8" title={`${d.date}: ${pct(d.actual_close_pct)}`}>
              <div className="absolute inset-x-0 top-1/2 h-px bg-slate-600" />
              <div
                className={clsx("absolute inset-x-0.5", d.actual_close_pct >= 0 ? "bg-emerald-400/70" : "bg-rose-400/70")}
                style={
                  d.actual_close_pct >= 0
                    ? { bottom: "50%", height: `${(d.actual_close_pct / max) * 50}%` }
                    : { top: "50%", height: `${(-d.actual_close_pct / max) * 50}%` }
                }
              />
            </div>
          ))}
        </div>
        {rows.map(([label, f]) => (
          <div key={label} className="grid items-center gap-0.5" style={grid}>
            <span className="text-[11px] text-slate-500">{label}</span>
            {cols.map((d) => (
              <div key={d.date} title={`${d.date} ${label}`}>
                {f(d)}
              </div>
            ))}
          </div>
        ))}
        <div className="flex justify-between pl-[3.25rem] text-[10.5px] text-slate-500 whitespace-nowrap tabular-nums">
          {cols.length > 0 && <span>{cols[0].date.slice(5)}</span>}
          {cols.length > 2 && <span>{cols[Math.floor(cols.length / 2)].date.slice(5)}</span>}
          {cols.length > 1 && <span>{cols[cols.length - 1].date.slice(5)}</span>}
        </div>
      </div>
      <p className="mt-1 text-[11px] text-slate-500">
        Green = direction right · red = wrong · grey = not scored.
      </p>
    </div>
  );
}

/** SPY + QQQ pre-open odds + intraday likely-close range + how past SPY calls held up. */
export function MarketPulseCard() {
  const [data, setData] = useState<MarketPulse | null>(null);
  const [err, setErr] = useState(false);
  const [sym, setSym] = useState<"SPY" | "QQQ">("SPY");

  useEffect(() => {
    let alive = true;
    const load = () =>
      fetch(apiUrl("/api/market-pulse"), { cache: "no-store" })
        .then((r) => (r.ok ? r.json() : Promise.reject()))
        .then((j) => alive && (setData(j), setErr(false)))
        .catch(() => alive && setErr(true));
    load();
    const id = window.setInterval(load, 5 * 60 * 1000);
    return () => {
      alive = false;
      window.clearInterval(id);
    };
  }, []);

  if (err && !data) return <p className="text-[13px] text-slate-500">Market pulse unavailable right now.</p>;
  if (!data) return <p className="text-[13px] text-slate-500">Loading market pulse…</p>;
  const pre = data.pre_open;
  const intra = data.intraday;
  const qPre = data.qqq?.pre_open ?? null;
  const qIntra = data.qqq?.intraday ?? null;
  const sum = data.scorecard?.summary;
  const days = data.scorecard?.days ?? [];
  const preRef = closeLabel(pre?.ref_close_date ?? data.ref_close_date);
  const hasLate = days.some((d) => d.pre_open?.late);
  const hasQ = Boolean(qPre || qIntra);
  const showSym = hasQ ? sym : "SPY";

  return (
    <div className="space-y-3 text-sm">
      {hasQ && (pre || intra) && (
        <div className="inline-flex rounded-lg border border-slate-700 p-0.5 text-[12.5px] font-semibold" role="tablist">
          {(["SPY", "QQQ"] as const).map((k) => (
            <button
              key={k}
              type="button"
              role="tab"
              aria-selected={showSym === k}
              onClick={() => setSym(k)}
              className={clsx("rounded-md px-3 py-1", showSym === k ? "bg-slate-700 text-slate-100" : "text-slate-400")}
            >
              {k}
            </button>
          ))}
        </div>
      )}
      {showSym === "SPY" && pre && <PreOpenBlock sym="SPY" pre={pre} refLabel={preRef} asOf={data.as_of} />}
      {showSym === "QQQ" && qPre && <PreOpenBlock sym="QQQ" pre={qPre} refLabel={closeLabel(qPre.ref_close_date ?? data.ref_close_date)} asOf={data.as_of} />}
      {showSym === "SPY" && intra && <IntradayBlock sym="SPY" intra={intra} phase={data.phase} asOf={data.as_of} />}
      {showSym === "QQQ" && qIntra && <IntradayBlock sym="QQQ" intra={qIntra} phase={data.phase} asOf={data.as_of} />}
      {!pre && !intra && <p className="text-[13px] text-slate-500">No pulse yet — pre-open read starts ~4 AM ET on trading days.</p>}

      <div>
        <p className="text-[13px] text-slate-400 mb-1">How these calls held up</p>
        {sum && Object.values(sum).some((s) => s.days > 0) ? (
          <>
            <div className="grid grid-cols-3 gap-2 text-[13px] tabular-nums">
              {(["pre_open", "10:30", "12:30"] as const).map((k) => (
                <div key={k} className="rounded border border-slate-700 px-2 py-1">
                  <p className="text-slate-500">{k === "pre_open" ? "Pre-open" : k}</p>
                  <p className="text-slate-200">
                    Direction {sum[k]?.direction_hit_pct != null ? `${sum[k].direction_hit_pct}%` : "—"}
                    <span className="text-slate-500"> (n={sum[k]?.direction_calls ?? 0})</span>
                  </p>
                  <ProbBar pct={sum[k]?.direction_hit_pct ?? 0} tone="emerald" marker={50} markerLabel="Coin flip" className="mt-0.5" />
                  <p className="text-slate-400 mt-1">In range {sum[k]?.range_coverage_pct != null ? `${sum[k].range_coverage_pct}%` : "—"}</p>
                  <ProbBar pct={sum[k]?.range_coverage_pct ?? 0} tone="cyan" marker={80} markerLabel="Target 80%" className="mt-0.5" />
                </div>
              ))}
            </div>
            <p className="mt-1 text-[11px] text-slate-500">White mark: 50% (coin flip) for direction, 80% target for in range.</p>
            <HitGrid days={days} />
            <details className="mt-1">
              <summary className="cursor-pointer text-[12px] text-slate-400">Day-by-day table</summary>
            <div className="overflow-x-auto mt-2">
              <table className="w-full text-[13px] min-w-[420px] tabular-nums">
                <thead>
                  <tr className="text-left text-slate-500 border-b border-slate-700">
                    <th className="py-1 pr-2 font-medium">Date</th>
                    <th className="py-1 pr-2 font-medium">Pre-open call</th>
                    <th className="py-1 pr-2 font-medium">Open</th>
                    <th className="py-1 pr-2 font-medium">Close</th>
                    <th className="py-1 pr-2 font-medium">Pre</th>
                    <th className="py-1 pr-2 font-medium">10:30</th>
                    <th className="py-1 font-medium">12:30</th>
                  </tr>
                </thead>
                <tbody>
                  {days.slice(0, 10).map((d) => (
                    <tr key={d.date} className="border-b border-slate-800 text-slate-300">
                      <td className="py-1 pr-2 font-mono">{d.date}</td>
                      <td className={clsx("py-1 pr-2", d.pre_open?.late ? "text-slate-500" : tone(d.pre_open?.lean))}>
                        {d.pre_open?.lean ?? "—"}
                        {d.pre_open?.late && "*"}
                      </td>
                      <td className="py-1 pr-2">{pct(d.actual_gap_pct)}</td>
                      <td className={clsx("py-1 pr-2", d.actual_close_pct >= 0 ? "text-emerald-400" : "text-red-400")}>{pct(d.actual_close_pct)}</td>
                      <td className="py-1 pr-2">{mark(d.pre_open?.hit)}</td>
                      <td className="py-1 pr-2">{mark(d["10:30"]?.hit)}</td>
                      <td className="py-1">{mark(d["12:30"]?.hit)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            </details>
            {(data.scorecard?.calibration?.green_odds?.length ?? 0) > 0 && (
              <details className="mt-2">
                <summary className="cursor-pointer text-[13px] text-slate-400">
                  Calibration check · hourly snapshots 10:30–3:30 (not in the scores above)
                </summary>
                <p className="text-[12px] text-slate-500 mt-1">
                  When the card said X% green, how often SPY actually closed green. Later hours are easier, so they are kept out of the headline scores.
                </p>
                <div className="mt-1 flex flex-wrap items-center gap-3">
                  <CalibrationChart
                    points={data.scorecard!.calibration!.green_odds!.map((b) => ({ said: b.avg_said_pct, actual: b.closed_green_pct, n: b.n }))}
                  />
                  <p className="max-w-[16rem] text-[12px] text-slate-500">Across: what the card said · Up: how often SPY closed green. On the dashed line = odds were right.</p>
                </div>
                <table className="w-full text-[13px] tabular-nums mt-1">
                  <thead>
                    <tr className="text-left text-slate-500 border-b border-slate-700">
                      <th className="py-1 pr-2 font-medium">Said green</th>
                      <th className="py-1 pr-2 font-medium">Avg said</th>
                      <th className="py-1 pr-2 font-medium">Closed green</th>
                      <th className="py-1 font-medium">n</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.scorecard!.calibration!.green_odds!.map((b) => (
                      <tr key={b.range[0]} className="border-b border-slate-800 text-slate-300">
                        <td className="py-1 pr-2">{Math.round(b.range[0] * 100)}–{Math.round(b.range[1] * 100)}%</td>
                        <td className="py-1 pr-2">{b.avg_said_pct}%</td>
                        <td className="py-1 pr-2">{b.closed_green_pct}%</td>
                        <td className="py-1">{b.n}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <p className="text-[12px] text-slate-500 mt-1">
                  In range by hour:{" "}
                  {Object.entries(data.scorecard!.calibration!.by_slot ?? {})
                    .map(([k, v]) => `${k} ${v.range_coverage_pct}% (n=${v.days})`)
                    .join(" · ")}
                </p>
              </details>
            )}
          </>
        ) : (
          <p className="text-[13px] text-slate-500">Scoring starts after the first logged trading day (calls saved at 9:20, 10:31 and 12:31 ET).</p>
        )}
      </div>
      {(data.scorecard?.daily_log?.days.length ?? 0) > 0 && (
        <DailyLog log={data.scorecard!.daily_log!} />
      )}
      {hasLate && (
        <p className="text-[13px] text-slate-500">
          * Saved after the open by an earlier version (it already saw the first hour), so not scored. Pre-open calls are now saved at 9:20 ET.
        </p>
      )}
      <p className="text-[13px] text-slate-500">{data.disclaimer} MIXED pre-open calls aren&apos;t scored for direction.</p>
    </div>
  );
}
