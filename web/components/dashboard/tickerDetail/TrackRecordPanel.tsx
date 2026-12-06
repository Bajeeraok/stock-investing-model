"use client";

import { useState } from "react";
import { History } from "lucide-react";
import { earliestAvailableHorizon, useTickerTrackRecord, type AfterCallsTable, type TrackRecordHorizonStats } from "@/lib/useTickerTrackRecord";
import { fmtPct } from "./ReferenceDetailGrid";
import LatestModelDailyCard from "../LatestModelDailyCard";
import TrackErrorCard from "./TrackErrorCard";
import LossScorecardCard from "./LossScorecardCard";

function shortDay(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(`${iso.slice(0, 10)}T12:00:00`);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleDateString("en-US", { month: "short", day: "numeric" });
}

function fmtPrice(n: number | null | undefined): string {
  return n == null || !Number.isFinite(n) ? "—" : `$${n.toFixed(2)}`;
}

const CALL_LABEL = { buy: "BUY / ADD", hold: "HOLD", sell: "TRIM / SELL" } as const;
const HORIZON_LABEL: Record<string, string> = { "5": "1 week later", "20": "1 month later", "60": "3 months later" };
const MIN_N = 10;

function pctCls(v: number | null | undefined): string {
  return v == null ? "text-slate-500" : v >= 0 ? "text-emerald-400" : "text-red-400";
}

function AfterCallsCard({ table, ticker }: { table: AfterCallsTable; ticker: string }) {
  const groups = (["buy", "hold", "sell"] as const).filter((g) => table.by_call[g] && Object.keys(table.by_call[g]!).length);
  const [group, setGroup] = useState<(typeof groups)[number] | undefined>(groups[0]);
  if (!groups.length || !group) return null;
  const cells = table.by_call[group] ?? {};
  const hs = table.horizons.map(String).filter((h) => cells[h]);
  const first = hs.map((h) => cells[h]?.first_date).filter(Boolean).sort()[0];
  const rows: { label: string; key: "avg_return_pct" | "avg_vs_spy_pct" | "rose_pct" | "beat_spy_pct"; pct: boolean }[] = [
    { label: "Average move", key: "avg_return_pct", pct: true },
    { label: "Average vs SPY", key: "avg_vs_spy_pct", pct: true },
    { label: "Rose", key: "rose_pct", pct: false },
    { label: "Beat SPY", key: "beat_spy_pct", pct: false },
  ];
  return (
    <div className="rounded-xl border border-td-line bg-td-surface2/40 p-3 space-y-2">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <p className="text-[13px] font-semibold text-slate-200">What happened after our past calls on {ticker}</p>
        <div className="flex gap-1">
          {groups.map((g) => (
            <button key={g} type="button" onClick={() => setGroup(g)}
              className={`rounded-full px-2 py-0.5 text-[12px] border ${g === group ? "border-td-info/60 text-td-info" : "border-td-line text-slate-500 hover:text-slate-300"}`}>
              {CALL_LABEL[g]}
            </button>
          ))}
        </div>
      </div>
      <div className="overflow-x-auto">
        <table className="w-full text-[13px]">
          <thead>
            <tr className="text-left text-slate-500">
              <th className="py-1 pr-3 font-medium" />
              {hs.map((h) => <th key={h} className="py-1 pr-3 font-medium">{HORIZON_LABEL[h] ?? `${h} days`}</th>)}
            </tr>
          </thead>
          <tbody className="font-mono">
            {rows.map((r) => (
              <tr key={r.key} className="border-t border-td-line/60">
                <td className="py-1 pr-3 font-sans text-slate-400">{r.label}</td>
                {hs.map((h) => {
                  const v = cells[h]?.[r.key];
                  return (
                    <td key={h} className={`py-1 pr-3 ${r.pct ? pctCls(v) : "text-slate-200"}`}>
                      {v == null ? "—" : r.pct ? fmtPct(v) : `${Math.round(v)}%`}
                    </td>
                  );
                })}
              </tr>
            ))}
            <tr className="border-t border-td-line/60">
              <td className="py-1 pr-3 font-sans text-slate-400">Days counted</td>
              {hs.map((h) => {
                const n = cells[h]?.n ?? 0;
                return <td key={h} className={`py-1 pr-3 ${n < MIN_N ? "text-amber-400" : "text-slate-200"}`}>{n}{n < MIN_N ? " · small" : ""}</td>;
              })}
            </tr>
          </tbody>
        </table>
      </div>
      <p className="text-[12px] text-slate-500 leading-relaxed">
        Live calls only (no backtest), all model versions{first ? `, since ${shortDay(first)}` : ""}. Each day the call stood counts once, so
        nearby days overlap. Trading costs are not deducted. Past results don&apos;t predict the next call.
      </p>
    </div>
  );
}

/**
 * Standalone "Track" tab — "has our own model been right on THIS ticker?" Reads a cheap,
 * already-cached watchlist-wide forward-tracking slice filtered server-side to one ticker
 * (see signals/forward_tracking_metrics.py::build_ticker_track_record). Own fetch-on-mount.
 * Previously the 8th of 10 cards buried in the Today tab's reference grid, squeezed into a
 * 1/3-width cell; promoted to its own full-width tab since the per-trade win/loss-vs-outcome
 * display bug here was confirmed live and fixed this session.
 */
export default function TrackRecordPanel({ ticker }: { ticker: string }) {
  const { data, loading } = useTickerTrackRecord(ticker);
  const [showLegacyRows, setShowLegacyRows] = useState(false);
  const [showOlderCalls, setShowOlderCalls] = useState(false);
  const [showCalls, setShowCalls] = useState(false);

  const current = data?.current;
  const legacy = data?.legacy;
  const version = data?.current_model_version;
  const earlyRead = !current || (current.n_observations ?? 0) === 0 ? earliestAvailableHorizon(data?.by_horizon) : null;

  if (loading && !data) {
    return <p className="text-sm text-slate-500">Loading signal track record…</p>;
  }
  if ((data && !data.available) || (!loading && !current && !legacy && !earlyRead)) {
    return <p className="text-sm text-slate-500">No forward-tracking history available for {ticker} yet.</p>;
  }

  const allCalls = data?.daily_calls ?? [];
  const currentCalls = version ? allCalls.filter((c) => c.model_version === version) : allCalls;
  const olderCalls = version ? allCalls.filter((c) => c.model_version !== version) : [];
  const dailyCalls = showOlderCalls ? allCalls : currentCalls;
  const scored = dailyCalls.filter((c) => c.right != null);
  const rightN = scored.filter((c) => c.right).length;
  const allTrades = data?.daily_trades ?? [];
  const currentTrades = version ? allTrades.filter((t) => t.model_version === version) : allTrades;
  const legacyTrades = version ? allTrades.filter((t) => t.model_version !== version) : [];
  const shownTrades = showLegacyRows ? allTrades : currentTrades;

  return (
    <section className="max-w-3xl space-y-3">
      <h3 className="flex items-center gap-1.5 text-sm font-semibold text-slate-100">
        <History className="h-4 w-4 text-emerald-400 shrink-0" aria-hidden />
        Signal track record
      </h3>
      <p className="text-[13px] text-slate-500 leading-relaxed">
        What we said vs. what happened, for this ticker specifically — from the same
        forward-tracking data behind the Analysis tab.
      </p>


      {current && (current.n_observations ?? 0) > 0 ? (
        <p className="text-sm text-slate-300 leading-relaxed">
          Since <span className="font-mono text-slate-200">{version}</span>: <CallsRight stats={current} />
          {current.avg_return_pct != null && (
            <>
              {" · avg return "}
              <span className={current.avg_return_pct >= 0 ? "text-emerald-400" : "text-red-400"}>
                {fmtPct(current.avg_return_pct)}
              </span>
            </>
          )}
          .
        </p>
      ) : earlyRead ? (
        <p className="text-sm text-slate-400 leading-relaxed">
          Too early for a 20d read on {ticker} under <span className="font-mono text-slate-300">{version}</span> —
          early {earlyRead.horizon}d look: <CallsRight stats={earlyRead.stats} />{" "}
          <span className="text-slate-600">(small sample — noisy)</span>.
        </p>
      ) : (
        <p className="text-sm text-slate-500 leading-relaxed">
          Not enough resolved signals on {ticker} yet under {version || "the current model"} —
          this fills in as new EOD snapshots accumulate.
        </p>
      )}

      {data?.after_calls && <AfterCallsCard table={data.after_calls} ticker={ticker} />}

      {data && <LossScorecardCard data={data} />}

      {data && <TrackErrorCard data={data} />}

      <LatestModelDailyCard data={data?.latest_model_daily} version={version} scope="ticker" />

      {allCalls.length > 0 && (
        <div className="space-y-1.5">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <p className="text-[13px] font-semibold text-slate-300">
              Daily calls{version && !showOlderCalls ? ` — ${version} only` : " — all models"}
              {scored.length > 0 && (
                <span className="ml-2 font-normal text-slate-500">
                  {rightN}/{scored.length} right on ADD/TRIM calls
                </span>
              )}
            </p>
            <span className="flex items-baseline gap-3">
              {data?.eod_date_last && (
                <span className="text-[13px] text-slate-600">through {data.eod_date_last}</span>
              )}
              {olderCalls.length > 0 && (
                <button
                  type="button"
                  onClick={() => setShowOlderCalls((s) => !s)}
                  className="text-[13px] text-slate-500 hover:text-slate-300"
                >
                  {showOlderCalls ? "Hide previous models" : `Show ${olderCalls.length} from previous models`} ›
                </button>
              )}
            </span>
          </div>
          {dailyCalls.length === 0 ? (
            <p className="text-[13px] text-slate-600">No daily calls under {version} for {ticker} yet.</p>
          ) : !showCalls ? (
            <button
              type="button"
              onClick={() => setShowCalls(true)}
              className="rounded-full border border-td-line px-2.5 py-0.5 text-[12px] text-td-info hover:border-td-info/50"
            >
              Show {Math.min(dailyCalls.length, 15)} daily calls
            </button>
          ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-[13px] min-w-[680px]">
              <thead>
                <tr className="text-left text-slate-500 border-b border-slate-700">
                  <th className="sticky left-0 z-[10] bg-td-surface border-r border-slate-700/70 shadow-[2px_0_4px_-2px_rgba(0,0,0,0.3)] py-1 pr-2 font-medium">Date · call</th>
                  <th className="py-1 pr-2 font-medium">Gates</th>
                  <th className="py-1 pr-2 font-medium" title="Closing price on the day the call was saved — a reference price, not a buy price">Close that day</th>
                  <th className="py-1 pr-2 font-medium" title="Close on the next trading day">Next day close</th>
                  <th className="py-1 pr-2 font-medium">What happened</th>
                  <th className="py-1 pr-2 font-medium">Right?</th>
                  <th className="py-1 pr-2 font-medium" title="Short-term upside goal vs that day's close — a goal, not the expected move">Target</th>
                  <th className="py-1 pr-2 font-medium" title="20-day result, and whether the target or the stop was touched in those 20 days">20d · target?</th>
                  {showOlderCalls && <th className="py-1 font-medium">Ver.</th>}
                </tr>
              </thead>
              <tbody>
                {dailyCalls.slice(0, 15).map((c) => (
                  <tr key={`${c.date}-${c.next_date}`} className="border-b border-slate-800 text-slate-300">
                    <td className="sticky left-0 z-[10] bg-td-surface border-r border-slate-700/70 shadow-[2px_0_4px_-2px_rgba(0,0,0,0.3)] py-1 pr-2 whitespace-nowrap">
                      <span className="block font-mono">{shortDay(c.date)}</span>
                      <span className="block text-[12px] text-slate-400">{c.signal ?? "—"}</span>
                    </td>
                    <td className="py-1 pr-2 font-mono text-slate-500">
                      {c.gates_passed != null ? `${c.gates_passed}/${c.gates_total ?? 4}` : "—"}
                    </td>
                    <td className="py-1 pr-2 font-mono">{fmtPrice(c.close)}</td>
                    <td className="py-1 pr-2 font-mono">{c.data_quality === "stale_session" ? (
                        <span className="text-slate-500" title="No new prices between these snapshots (holiday, duplicate run or late data) — not scored">
                          no new session
                        </span>
                      ) : c.status === "pending" ? (
                        "pending"
                      ) : (
                        fmtPrice(c.next_close)
                      )}</td>
                    <td
                      className={
                        c.return_pct == null
                          ? "py-1 pr-2 font-mono text-slate-500"
                          : c.return_pct >= 0
                            ? "py-1 pr-2 font-mono text-emerald-400"
                            : "py-1 pr-2 font-mono text-red-400"
                      }
                    >
                      {c.return_pct == null ? "—" : fmtPct(c.return_pct)}
                    </td>
                    <td className="py-1 pr-2">
                      {c.right == null ? (
                        <span className="text-slate-600" title="HOLD calls aren't scored for direction">—</span>
                      ) : c.right ? (
                        <span className="text-emerald-400">✓</span>
                      ) : (
                        <span className="text-red-400">✗</span>
                      )}
                    </td>
                    <td className="py-1 pr-2 font-mono text-slate-400">
                      {c.target_pct == null ? "—" : fmtPct(c.target_pct)}
                    </td>
                    <td className="py-1 pr-2 font-mono whitespace-nowrap">
                      {c.ret_20d_pct == null ? (
                        <span className="text-slate-600">pending</span>
                      ) : (
                        <>
                          {fmtPct(c.ret_20d_pct)}
                          {c.hit_st_stop ? (
                            <span className="text-red-400"> · stop hit</span>
                          ) : c.hit_st_target ? (
                            <span className="text-emerald-400"> · target hit</span>
                          ) : c.hit_st_target != null || c.hit_st_stop != null ? (
                            <span className="text-slate-500"> · neither</span>
                          ) : null}
                        </>
                      )}
                    </td>
                    {showOlderCalls && <td className="py-1 text-slate-600 whitespace-nowrap">{c.model_version ?? "—"}</td>}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          )}
          <p className="text-[13px] text-slate-600 leading-snug">
            What we said vs what happened: each EOD call with that day&apos;s close (a reference, not a buy price), then the next trading day&apos;s close — no waiting for a 5d/20d
            window. ADD counts as right if the next close is higher, TRIM if lower; HOLD isn&apos;t scored. Target is the
            short-term upside goal at the call, not the expected move; the last column shows whether price touched the target or the stop within 20 days
            (if both, the stop is shown).
          </p>
        </div>
      )}


      {legacy && (legacy.n_observations ?? 0) > 0 && (
        <p className="text-[13px] text-slate-600 leading-relaxed">
          Pre-{version || "current"} history: <CallsRight stats={legacy} /> — kept separate, not blended
          into the number above.
        </p>
      )}

      {allTrades.length > 0 && (
        <div>
          <div className="flex items-baseline justify-between gap-2 mb-1">
            <p className="text-[13px] text-slate-500">
              Per-trade detail (most recent first){version && !showLegacyRows ? ` — ${version} only` : ""}
            </p>
            {legacyTrades.length > 0 && (
              <button
                type="button"
                onClick={() => setShowLegacyRows((s) => !s)}
                className="text-[13px] text-slate-500 hover:text-slate-300 shrink-0"
              >
                {showLegacyRows ? "Hide" : `Show ${legacyTrades.length} legacy`} ›
              </button>
            )}
          </div>
          {shownTrades.length === 0 ? (
            <p className="text-[13px] text-slate-600">No trades logged under {version} for this ticker yet.</p>
          ) : (
            <>
              <table className="w-full text-[13px] border-collapse">
                <thead>
                  <tr className="text-left text-slate-500 border-b border-slate-700/70">
                    <th className="pr-3 py-1.5 font-medium">Date</th>
                    <th className="pr-3 py-1.5 font-medium">Signal</th>
                    <th className="pr-3 py-1.5 font-medium">Model px</th>
                    <th className="pr-3 py-1.5 font-medium">Fill px</th>
                    <th className="pr-3 py-1.5 font-medium">Target / Stop</th>
                    <th className="pr-3 py-1.5 font-medium">Outcome px</th>
                    <th className="pr-3 py-1.5 font-medium">P&amp;L</th>
                    <th className="py-1.5 font-medium">Result</th>
                    <th className="pl-3 py-1.5 font-medium">Ver.</th>
                  </tr>
                </thead>
                <tbody>
                  {shownTrades.map((t, i) => (
                    <tr key={`${t.date}-${i}`} className="border-t border-slate-800/70 text-slate-300">
                      <td className="pr-3 py-1.5 text-slate-400 whitespace-nowrap">{t.date ?? "—"}</td>
                      <td className="pr-3 py-1.5 whitespace-nowrap">{t.signal ?? "—"}</td>
                      <td className="pr-3 py-1.5 font-mono tabular-nums">{fmtPrice(t.model_price)}</td>
                      <td className="pr-3 py-1.5 font-mono tabular-nums">{fmtPrice(t.fill_price)}</td>
                      <td className="pr-3 py-1.5 font-mono tabular-nums text-slate-500 whitespace-nowrap">
                        {fmtPrice(t.target)} / {fmtPrice(t.stop)}
                      </td>
                      <td className="pr-3 py-1.5 font-mono tabular-nums">
                        {t.status === "resolved" ? (
                          fmtPrice(t.outcome_price)
                        ) : t.outcome_price != null ? (
                          <span title={t.mark_date ? `Latest marked close (${t.mark_date}) — final outcome prints at the horizon` : "Latest marked close — final outcome prints at the horizon"}>
                            {fmtPrice(t.outcome_price)} <span className="text-slate-600">(mark)</span>
                          </span>
                        ) : (
                          "—"
                        )}
                      </td>
                      <td className="pr-3 py-1.5 font-mono tabular-nums">
                        {t.status === "resolved" ? (
                          <span className={(t.return_pct ?? 0) >= 0 ? "text-emerald-400" : "text-red-400"}>
                            {fmtPct(t.return_pct)}
                          </span>
                        ) : t.unrealized_return_pct != null ? (
                          <span className={t.unrealized_return_pct >= 0 ? "text-emerald-400/70" : "text-amber-300/70"}>
                            {fmtPct(t.unrealized_return_pct)} <span className="text-slate-600">(open)</span>
                          </span>
                        ) : (
                          "—"
                        )}
                      </td>
                      <td className="py-1.5 whitespace-nowrap" title={t.volatile_note ?? undefined}>
                        {t.status === "pending" ? (
                          <span className="text-slate-500">pending</span>
                        ) : t.win ? (
                          <span className="text-emerald-400">
                            WIN{t.volatile_note && <span className="text-amber-400/80"> *</span>}
                          </span>
                        ) : (
                          <span className="text-red-400">{t.outcome === "STOP_HIT" ? "STOP" : "LOSS"}</span>
                        )}
                      </td>
                      <td className="pl-3 py-1.5 text-slate-600 whitespace-nowrap">
                        {t.track === "velocity" ? (
                          <span className="text-amber-400/80" title="Velocity track — tactical T+N rules, not the accumulate win criterion">vel</span>
                        ) : (
                          t.model_version ?? "—"
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              <p className="text-[13px] text-slate-600 mt-1.5">
                * stop also touched intraday that day, but the close still cleared target — counted as a win, same rule the headline win rate uses.
                {allTrades.some((t) => t.track === "velocity") && " \"vel\" = velocity track (T+N rules), kept separate from accumulate's win criterion."}
              </p>
            </>
          )}
        </div>
      )}
    </section>
  );
}

function CallsRight({ stats }: { stats: TrackRecordHorizonStats }) {
  const n = stats.calls_n ?? 0;
  const obs = stats.n_observations ?? 0;
  if (n === 0 || stats.calls_right_pct == null) {
    return (
      <span>
        no ADD/TRIM calls yet{obs > 0 ? ` — all ${obs} were HOLD, which isn't scored right or wrong` : ""}
      </span>
    );
  }
  const pct = stats.calls_right_pct;
  return (
    <span>
      right on{" "}
      <span className={pct >= 50 ? "text-emerald-400" : "text-amber-300"}>{pct.toFixed(0)}%</span> of ADD/TRIM
      calls <span className="text-slate-600">(n={n}; HOLD not scored)</span>
    </span>
  );
}
