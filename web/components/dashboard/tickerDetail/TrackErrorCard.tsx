"use client";

import type { Calibration, ErrorSummary, TrackRecordResponse } from "@/lib/useTickerTrackRecord";
import { fmtPct } from "./ReferenceDetailGrid";
import { CalibrationChart, ProbBar } from "./viz";

function CalView({ cal, actualLabel }: { cal: Calibration; actualLabel: string }) {
  const pts = cal.buckets.map((b) => ({
    said: b.avg_predicted_pct,
    actual: b.actual_hit_pct ?? b.came_true_pct ?? b.actual_up_pct ?? 0,
    n: b.n,
  }));
  return (
    <div className="mt-1 flex flex-wrap items-start gap-3">
      <CalibrationChart points={pts} />
      <div className="min-w-[200px] flex-1">
        <div className="text-[12px] text-slate-500">
          Across: what we said · Up: what happened. On the dashed line = odds were right; below it = too hopeful.
        </div>
        <details className="mt-1">
          <summary className="cursor-pointer text-[12px] text-slate-500">Numbers</summary>
          <CalTable cal={cal} actualLabel={actualLabel} />
        </details>
      </div>
    </div>
  );
}

function pp(n: number | null | undefined): string {
  if (n == null || !Number.isFinite(n)) return "—";
  return `${n >= 0 ? "+" : ""}${n.toFixed(1)} pts`;
}

export function CalTable({ cal, actualLabel }: { cal: Calibration; actualLabel: string }) {
  return (
    <table className="mt-1 w-full text-[13px]">
      <thead className="text-slate-500">
        <tr className="text-left">
          <th className="pr-2 font-normal">We said</th>
          <th className="pr-2 font-normal">Avg said</th>
          <th className="pr-2 font-normal">{actualLabel}</th>
          <th className="pr-2 font-normal">Gap</th>
          <th className="font-normal">Calls</th>
        </tr>
      </thead>
      <tbody className="font-mono text-slate-300">
        {cal.buckets.map((b) => {
          const act = b.actual_hit_pct ?? b.came_true_pct ?? b.actual_up_pct ?? 0;
          const gap = act - b.avg_predicted_pct;
          return (
            <tr key={b.range}>
              <td className="pr-2">{b.range}</td>
              <td className="pr-2">{b.avg_predicted_pct.toFixed(0)}%</td>
              <td className="pr-2">{act.toFixed(0)}%</td>
              <td className={Math.abs(gap) <= 10 ? "pr-2 text-emerald-400" : "pr-2 text-amber-400"}>{pp(gap)}</td>
              <td className={b.n < 30 ? "text-slate-500" : ""}>{b.n}</td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

export function rangeLabels(e: ErrorSummary | null | undefined) {
  const hold = (e?.hold_share_pct ?? 0) >= 50;
  return hold
    ? { title: "Short-term range: how often each edge was touched", up: "Upper edge reached", down: "Lower edge touched" }
    : { title: "Short-term target and stop: how often each was hit", up: "Target reached", down: "Stop hit" };
}

export function SizedLine({ e }: { e: ErrorSummary | null | undefined }) {
  if (!e?.sized_n || e.sized_stop_hit_pct == null || e.sized_target_hit_pct == null) return null;
  return (
    <div className="mt-1 text-[13px] text-slate-400">
      Over 20 days, with a stop and target one typical 20-day move away (±{(e.avg_sigma20_pct ?? 0).toFixed(1)}%): stop hit{" "}
      <b className="text-red-400">{e.sized_stop_hit_pct.toFixed(0)}%</b>, target reached{" "}
      <b className="text-emerald-400">{e.sized_target_hit_pct.toFixed(0)}%</b>, avg result {fmtPct(e.avg_actual_pct)} ({e.sized_n} calls).
    </div>
  );
}

export function pickCal(own?: Record<string, Calibration | null> | null, pooled?: Record<string, Calibration | null> | null, h = "20") {
  const mine = own?.[h];
  if (mine && mine.n >= 30) return { cal: mine, scope: "this stock" };
  const all = pooled?.[h];
  if (all) return { cal: all, scope: "all tracked stocks" };
  return mine ? { cal: mine, scope: "this stock" } : null;
}

export default function TrackErrorCard({ data }: { data: TrackRecordResponse }) {
  const es = data.error_summary;
  const err = es?.current ?? es?.all ?? null;
  const errScope = es?.current ? "current model" : "all versions";
  const lbl = rangeLabels(err);
  const own = data.prob_calibration?.["20"];
  const prob = own ? { cal: own, scope: "this stock" } : null;
  const lvl = data.level_odds_check;
  const lvlOwn = lvl?.ticker?.["20"] ?? lvl?.ticker?.["63"];
  const lvlPick = lvlOwn ? { cal: lvlOwn, scope: "this stock" } : null;
  const gains = own?.gain_pcts?.length ? own.gain_pcts.map((g) => `+${g}%`).join("/") : "+N%";
  if (!err && !es?.swing && !prob && !lvlPick && !lvl?.pending) return null;

  return (
    <div className="rounded-lg border border-slate-800 bg-slate-900/40 p-3 text-[13px] text-slate-300">
      <div className="mb-2 text-sm font-semibold text-slate-200">How far off were we?</div>

      <div className="mb-3">
        <div className="font-medium text-slate-200">
          {lbl.title} <span className="font-normal text-slate-500">(5 days, {errScope})</span>
        </div>
        {err ? (
          <>
            <div className="mt-1 grid grid-cols-2 gap-x-4 gap-y-1 sm:grid-cols-4">
              <div title="Price touched the top of the short-term range within 5 days">
                <div className="text-slate-500">{lbl.up}</div>
                <div className="font-mono text-emerald-400">{err.target_hit_pct.toFixed(0)}%</div>
                <ProbBar pct={err.target_hit_pct} tone="emerald" className="mt-0.5 max-w-[120px]" />
              </div>
              <div title="Price touched the bottom of the short-term range within 5 days">
                <div className="text-slate-500">{lbl.down}</div>
                <div className="font-mono text-red-400">{err.stop_hit_pct.toFixed(0)}%</div>
                <ProbBar pct={err.stop_hit_pct} tone="rose" className="mt-0.5 max-w-[120px]" />
              </div>
              <div title="Close after 5 days landed inside the range">
                <div className="text-slate-500">Ended between</div>
                <div className="font-mono">{err.within_range_pct == null ? "—" : `${err.within_range_pct.toFixed(0)}%`}</div>
                {err.within_range_pct != null && <ProbBar pct={err.within_range_pct} tone="slate" className="mt-0.5 max-w-[120px]" />}
              </div>
              <div title="Average 5-day result across these calls">
                <div className="text-slate-500">Avg 5-day result</div>
                <div className="font-mono">{fmtPct(err.avg_actual_pct)}</div>
              </div>
            </div>
            <div className="mt-1 text-[13px] text-slate-500">
              This range ({fmtPct(err.avg_expected_pct)} to the top on average) is sized for a few days, so it is
              scored at 5 days. {err.n} calls
              {err.n < 30 ? " — too few to judge yet" : ""}.
            </div>
          </>
        ) : (
          <div className="mt-1 text-[13px] text-slate-500">Fills in once calls with a range reach 5 days.</div>
        )}
        <SizedLine e={es?.swing} />
      </div>

      <div className="mb-3">
        <div className="font-medium text-slate-200">
          Model odds check · {gains} within 1 month{" "}
          {prob && <span className="font-normal text-slate-500">({prob.scope}, {prob.cal.n} calls)</span>}
        </div>
        {prob ? (
          <>
            <CalView cal={prob.cal} actualLabel="Came true" />
            {prob.cal.n < 30 && <div className="mt-1 text-[13px] text-slate-500">Too few calls on this stock to judge.</div>}
          </>
        ) : (
          <div className="mt-1 text-[13px] text-slate-500">No resolved 1-month model calls on this stock yet.</div>
        )}
      </div>

      <div>
        <div className="font-medium text-slate-200">
          Entry-level hit odds check{" "}
          {lvlPick && <span className="font-normal text-slate-500">({lvlPick.scope}, {lvlPick.cal.n} levels)</span>}
        </div>
        {lvlPick ? (
          <CalView cal={lvlPick.cal} actualLabel="Actually hit" />
        ) : (
          <div className="mt-1 text-[13px] text-slate-500">
            Logging daily odds for levels 2%, 5% and 10% below the close
            {lvl?.pending ? ` (${lvl.pending} waiting for their window)` : ""}. Results appear after 20 trading days.
          </div>
        )}
      </div>

      <div className="mt-2 text-[13px] text-slate-600">
        Gap within ±10 pts is green. Under 30 calls is grey: too few to trust. All stocks: More → Model check. Education only, not advice.
      </div>
    </div>
  );
}
