"use client";

import { useEffect, useState } from "react";
import { clsx } from "clsx";
import { apiUrl } from "@/lib/apiBase";

type Rank = { rank: number | null; of?: number; sector?: string | null; sector_rank?: number | null; sector_of?: number | null };

const TONE = {
  good: "#34d399",
  mid: "#f59e0b",
  bad: "#f87171",
  none: "#475569",
} as const;

function tone(v: number | null, lo: number, hi: number): keyof typeof TONE {
  if (v == null) return "none";
  return v >= hi ? "good" : v >= lo ? "mid" : "bad";
}

function Ring({ value, size, stroke, color, children }: { value: number | null; size: number; stroke: number; color: string; children: React.ReactNode }) {
  const r = (size - stroke) / 2;
  const c = 2 * Math.PI * r;
  const fill = value == null ? 0 : Math.max(0, Math.min(100, value)) / 100;
  return (
    <span className="relative inline-flex shrink-0" style={{ width: size, height: size }}>
      <svg width={size} height={size} aria-hidden>
        <circle cx={size / 2} cy={size / 2} r={r} stroke="#1e293b" strokeWidth={stroke} fill="none" />
        <circle cx={size / 2} cy={size / 2} r={r} stroke={color} strokeWidth={stroke} fill="none" strokeLinecap="round"
          strokeDasharray={`${fill * c} ${c}`} transform={`rotate(-90 ${size / 2} ${size / 2})`} />
      </svg>
      <span className="absolute inset-0 flex items-center justify-center font-mono font-bold tabular-nums text-td-text">{children}</span>
    </span>
  );
}

export type ScoreHeaderProps = {
  ticker: string;
  score: number | null;
  verdict: { title: string; light: string };
  gatesPassed: number | null;
  gatesTotal: number | null;
  trendBullPct: number | null;
  /** (price − FV) / FV in %; negative = below fair value. */
  vsFairValuePct: number | null;
  patternScore: number | null;
  confidencePct: number | null;
  gates?: { id: string; label: string; pass: boolean; detail?: string }[];
};

/** Score ring, four sub-scores and the call, at the top of the ticker page. Display only. */
export function TickerScoreHeader(p: ScoreHeaderProps) {
  const [rank, setRank] = useState<Rank | null>(null);
  useEffect(() => {
    setRank(null);
    const ac = new AbortController();
    fetch(apiUrl(`/api/ticker-rank/${encodeURIComponent(p.ticker)}`), { signal: ac.signal, cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((j) => j && setRank(j))
      .catch(() => {});
    return () => ac.abort();
  }, [p.ticker]);

  const st = tone(p.score, 40, 60);
  const scoreWord = p.score == null ? "—" : p.score >= 60 ? "Strong" : p.score >= 40 ? "Mixed" : "Weak";
  const discount = p.vsFairValuePct == null ? null : -p.vsFairValuePct;
  const subs: { label: string; value: number | null; text: string; t: keyof typeof TONE; title: string }[] = [
    { label: "Trend", value: p.trendBullPct, text: p.trendBullPct == null ? "—" : `${Math.round(p.trendBullPct)}`, t: tone(p.trendBullPct, 40, 55),
      title: "Stock trend: the model's odds this stock is in an up-trend (needs 55%+)" },
    { label: "Value", value: discount == null ? null : Math.max(0, (discount / 20) * 100),
      text: discount == null ? "—" : `${discount >= 0 ? "−" : "+"}${Math.abs(discount).toFixed(0)}%`, t: discount == null ? "none" : discount >= 9 ? "good" : discount >= 0 ? "mid" : "bad",
      title: "Price vs model fair value (− = below fair value). Ring is full at 20% below." },
    { label: "Momentum", value: p.patternScore, text: p.patternScore == null ? "—" : `${Math.round(p.patternScore)}`, t: tone(p.patternScore, 40, 55),
      title: "Chart pattern score, 0–100" },
    { label: "Confidence", value: p.confidencePct, text: p.confidencePct == null ? "—" : `${Math.round(p.confidencePct)}%`, t: tone(p.confidencePct, 45, 55),
      title: "Model confidence (gate 55%+)" },
  ];
  const light = p.verdict.light;
  return (
    <div className="mt-2 rounded-2xl border border-td-line bg-td-surface2/40 p-3">
      <div className="flex items-center gap-3">
        <div className="min-w-0 flex-1">
          <span
            className={clsx(
              "inline-block rounded-lg border px-2.5 py-1 text-[13px] leading-snug",
              light === "green" && "border-td-accent/40 bg-td-accent-weak text-td-accent",
              light === "yellow" && "border-td-warn/40 bg-td-warn-weak text-td-warn",
              light === "red" && "border-td-crit/40 bg-td-crit-weak text-td-crit",
            )}
          >
            <b>{p.verdict.title}</b>
            {p.gatesTotal ? <span className="opacity-80"> · {p.gatesPassed ?? 0}/{p.gatesTotal} checks</span> : null}
          </span>
          {rank?.rank != null && (
            <p className="mt-1.5 text-[12px] text-td-muted tabular-nums">
              #{rank.rank} of {rank.of} tracked
              {rank.sector_rank != null && ` · #${rank.sector_rank} of ${rank.sector_of} ${rank.sector}`}
            </p>
          )}
        </div>
        <div className="flex flex-col items-center" title="Same composite score as the Signals list">
          <span className="text-[11px] text-td-muted">Score</span>
          <Ring value={p.score} size={72} stroke={7} color={TONE[st]}>
            <span className="text-xl">{p.score == null ? "—" : Math.round(p.score)}</span>
          </Ring>
          <span className="text-[11px] font-semibold" style={{ color: TONE[st] }}>{scoreWord}</span>
        </div>
      </div>
      <div className="mt-2.5 grid grid-cols-4 gap-1 text-center">
        {subs.map((s) => (
          <div key={s.label} title={s.title} className="flex flex-col items-center">
            <Ring value={s.value} size={44} stroke={4} color={TONE[s.t]}>
              <span className="text-[11px]">{s.text}</span>
            </Ring>
            <span className="mt-0.5 text-[11px] text-td-muted">{s.label}</span>
          </div>
        ))}
      </div>
      {!!p.gates?.length && (
        <div className="mt-2.5 space-y-1 border-t border-td-line pt-2 text-[12px]">
          {[
            { k: "Helps", list: p.gates.filter((g) => g.pass), c: "border-td-accent/35 text-td-accent", mark: "✓" },
            { k: "Blocks", list: p.gates.filter((g) => !g.pass), c: "border-td-crit/35 text-td-crit", mark: "✕" },
          ]
            .filter((x) => x.list.length)
            .map((x) => (
              <div key={x.k} className="flex flex-wrap items-center gap-1">
                <span className="w-12 shrink-0 text-td-muted">{x.k}</span>
                {x.list.map((g) => (
                  <span key={g.id} title={g.detail} className={clsx("rounded-full border px-2 py-0.5", x.c)}>
                    {x.mark} {g.label.replace(/\s*\(.*\)$/, "")}
                  </span>
                ))}
              </div>
            ))}
        </div>
      )}
    </div>
  );
}
