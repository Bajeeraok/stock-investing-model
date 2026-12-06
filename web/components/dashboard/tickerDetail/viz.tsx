"use client";

/** Small shared visuals for ticker-detail cards: plain SVG/CSS, no data fetching. */
import React from "react";
import { clsx } from "clsx";

const clamp = (n: number) => Math.max(0, Math.min(100, n));

/** 0–100% bar; tone picks the fill. Optional marker (e.g. base rate). */
export function ProbBar({
  pct,
  tone = "emerald",
  marker,
  markerLabel,
  className,
}: {
  pct: number;
  tone?: "emerald" | "rose" | "slate" | "amber" | "cyan";
  marker?: number | null;
  markerLabel?: string;
  className?: string;
}) {
  const fill = {
    emerald: "bg-emerald-400/80",
    rose: "bg-rose-400/80",
    slate: "bg-slate-400/70",
    amber: "bg-amber-400/80",
    cyan: "bg-cyan-400/80",
  }[tone];
  return (
    <div className={clsx("relative h-2 w-full rounded-full bg-slate-700/70", className)}>
      <div className={clsx("h-2 rounded-full", fill)} style={{ width: `${clamp(pct)}%` }} />
      {marker != null && (
        <div
          className="absolute -top-0.5 h-3 w-0.5 bg-slate-200"
          style={{ left: `${clamp(marker)}%` }}
          title={markerLabel}
        />
      )}
    </div>
  );
}

export type Segment = { pct: number; label: string; cls: string };

/** Stacked 100% bar with a legend underneath. */
export function SplitBar({ segments, className }: { segments: Segment[]; className?: string }) {
  return (
    <div className={className}>
      <div className="flex h-3 w-full overflow-hidden rounded-full bg-slate-700/70">
        {segments.map((s) =>
          s.pct > 0.5 ? <div key={s.label} className={s.cls} style={{ width: `${clamp(s.pct)}%` }} title={`${s.label} ${s.pct.toFixed(0)}%`} /> : null,
        )}
      </div>
      <div className="mt-1 flex flex-wrap gap-x-3 gap-y-0.5 text-[12px] text-slate-400">
        {segments.map((s) => (
          <span key={s.label} className="inline-flex items-center gap-1">
            <span className={clsx("inline-block h-2 w-2 rounded-sm", s.cls)} />
            {s.label} <b className="font-mono text-slate-200">{s.pct.toFixed(0)}%</b>
          </span>
        ))}
      </div>
    </div>
  );
}

/** Two-sided bar around zero: gain to the right (green), loss to the left (red). */
export function GainLossBar({ gain, loss, label }: { gain: number | null | undefined; loss: number | null | undefined; label?: string }) {
  const g = Math.abs(gain ?? 0);
  const l = Math.abs(loss ?? 0);
  const max = Math.max(g, l, 1);
  return (
    <div>
      {label && <div className="mb-0.5 text-[12px] text-slate-500">{label}</div>}
      <div className="flex items-center gap-1 text-[12px] font-mono">
        <span className="w-12 text-right text-rose-300">−{l.toFixed(1)}%</span>
        <div className="flex h-3 flex-1">
          <div className="flex w-1/2 justify-end rounded-l bg-slate-700/50">
            <div className="h-3 rounded-l bg-rose-400/80" style={{ width: `${(l / max) * 100}%` }} />
          </div>
          <div className="w-px bg-slate-300" />
          <div className="w-1/2 rounded-r bg-slate-700/50">
            <div className="h-3 rounded-r bg-emerald-400/80" style={{ width: `${(g / max) * 100}%` }} />
          </div>
        </div>
        <span className="w-12 text-emerald-300">+{g.toFixed(1)}%</span>
      </div>
    </div>
  );
}

/** Predicted vs actual dots; points on the diagonal mean the odds were right. */
export function CalibrationChart({
  points,
  size = 140,
}: {
  points: { said: number; actual: number; n: number }[];
  size?: number;
}) {
  const pad = 22;
  const w = size;
  const s = (v: number) => pad + (clamp(v) / 100) * (w - pad - 6);
  const y = (v: number) => w - pad - (clamp(v) / 100) * (w - pad - 6);
  const maxN = Math.max(...points.map((p) => p.n), 1);
  return (
    <svg width={w} height={w} className="shrink-0" role="img" aria-label="Predicted versus actual odds">
      <rect x={pad} y={6} width={w - pad - 6} height={w - pad - 6} fill="rgba(51,65,85,0.25)" rx={3} />
      <line x1={s(0)} y1={y(0)} x2={s(100)} y2={y(100)} stroke="#64748b" strokeDasharray="3 3" />
      {[0, 50, 100].map((t) => (
        <g key={t}>
          <text x={s(t)} y={w - 8} fontSize={9} fill="#94a3b8" textAnchor={t === 100 ? "end" : t === 0 ? "start" : "middle"}>{t}%</text>
          <text x={pad - 3} y={y(t) + 3} fontSize={9} fill="#94a3b8" textAnchor="end">{t}</text>
        </g>
      ))}
      {points.map((p, i) => (
        <circle
          key={i}
          cx={s(p.said)}
          cy={y(p.actual)}
          r={3 + 5 * Math.sqrt(p.n / maxN)}
          fill={Math.abs(p.actual - p.said) <= 10 ? "rgba(52,211,153,0.75)" : "rgba(251,191,36,0.75)"}
          stroke={p.n < 30 ? "#64748b" : "none"}
        >
          <title>{`Said ${p.said.toFixed(0)}% · happened ${p.actual.toFixed(0)}% · ${p.n} calls`}</title>
        </circle>
      ))}
    </svg>
  );
}

export type StripMark = { v: number | null | undefined; label: string; color: string; row?: "top" | "bottom" };
export type StripBand = { lo: number | null | undefined; hi: number | null | undefined; cls: string; label: string };

/** Horizontal price line: shaded ranges plus labelled markers (prior close, now, levels). */
export function PriceStrip({ bands, marks, fmt }: { bands: StripBand[]; marks: StripMark[]; fmt: (n: number) => string }) {
  const bs = bands.filter((b): b is StripBand & { lo: number; hi: number } => b.lo != null && b.hi != null && b.hi > b.lo);
  const ms = marks
    .filter((m): m is StripMark & { v: number } => m.v != null && Number.isFinite(m.v))
    .sort((a, b) => a.v - b.v);
  const vals = [...bs.flatMap((b) => [b.lo, b.hi]), ...ms.map((m) => m.v)];
  if (vals.length < 2) return null;
  const pad = (Math.max(...vals) - Math.min(...vals) || 1) * 0.03;
  const lo = Math.min(...vals) - pad;
  const hi = Math.max(...vals) + pad;
  const pos = (v: number) => ((v - lo) / (hi - lo)) * 100;
  // Labels are ~16% wide on a phone; give each row only labels that don't collide, drop the rest to the legend.
  const GAP = 16;
  const last: Record<"top" | "bottom", number> = { top: -Infinity, bottom: -Infinity };
  const hidden: typeof ms = [];
  const placed = ms.flatMap((m) => {
    const p = pos(m.v);
    const order: ("top" | "bottom")[] = m.row ? [m.row] : p - last.top >= p - last.bottom ? ["top", "bottom"] : ["bottom", "top"];
    const row = order.find((r) => p - last[r] >= GAP);
    if (!row) {
      hidden.push(m);
      return [];
    }
    last[row] = p;
    return [{ ...m, row }];
  });
  const label = (m: (typeof placed)[number]) => {
    const p = pos(m.v);
    const shift = p < 10 ? "0%" : p > 90 ? "-100%" : "-50%";
    return (
      <div
        key={`${m.label}-${m.v}`}
        className={clsx("absolute whitespace-nowrap text-[10.5px] leading-tight", p > 90 ? "text-right" : p < 10 ? "text-left" : "text-center")}
        style={{ left: `${p}%`, transform: `translateX(${shift})`, [m.row === "top" ? "bottom" : "top"]: 0 }}
      >
        <div style={{ color: m.color }}>{m.label}</div>
        <div className="font-mono text-slate-300">{fmt(m.v)}</div>
      </div>
    );
  };
  return (
    <div className="w-full">
      <div className="relative h-7">{placed.filter((m) => m.row === "top").map(label)}</div>
      <div className="relative my-0.5 h-3 rounded-full bg-slate-700/60">
        {bs.map((b) => (
          <div
            key={b.label}
            className={clsx("absolute inset-y-0 rounded-full", b.cls)}
            style={{ left: `${pos(b.lo)}%`, width: `${pos(b.hi) - pos(b.lo)}%` }}
            title={`${b.label}: ${fmt(b.lo)}–${fmt(b.hi)}`}
          />
        ))}
        {[...placed, ...hidden].map((m) => (
          <div
            key={`t-${m.label}-${m.v}`}
            className="absolute -top-1 h-5 w-0.5 rounded"
            style={{ left: `${pos(m.v)}%`, background: m.color }}
            title={`${m.label} ${fmt(m.v)}`}
          />
        ))}
      </div>
      <div className="relative h-7">{placed.filter((m) => m.row === "bottom").map(label)}</div>
      {bs.length + hidden.length > 0 && (
        <div className="mt-0.5 flex flex-wrap gap-x-3 text-[11px] text-slate-500">
          {bs.map((b) => (
            <span key={b.label} className="inline-flex items-center gap-1">
              <span className={clsx("inline-block h-2 w-3 rounded-sm", b.cls)} />
              {b.label}
            </span>
          ))}
          {hidden.map((m) => (
            <span key={`h-${m.label}-${m.v}`} className="inline-flex items-center gap-1">
              <span className="inline-block h-2.5 w-0.5 rounded" style={{ background: m.color }} />
              {m.label} <span className="font-mono text-slate-400">{fmt(m.v)}</span>
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

/** One row per chance level: how far the low (left) and high (right) reach, on one shared price axis. */
export function OddsLadderChart({
  rows,
  spot,
  fmt,
}: {
  rows: { p: number; dip: number; pop: number; dipReached?: boolean; popReached?: boolean }[];
  spot: number;
  fmt: (n: number) => string;
}) {
  if (!rows.length) return null;
  const lo = Math.min(spot, ...rows.map((r) => r.dip));
  const hi = Math.max(spot, ...rows.map((r) => r.pop));
  const pos = (v: number) => ((v - lo) / (hi - lo || 1)) * 100;
  return (
    <div className="space-y-1">
      {rows.map((r) => (
        <div key={r.p} className="grid grid-cols-[2.5rem_4.5rem_1fr_4.5rem] items-center gap-1.5 text-[12px]">
          <span className="font-mono font-semibold text-slate-200">{Math.round(r.p * 100)}%</span>
          <span className={clsx("text-right font-mono", r.dipReached ? "text-slate-500" : "text-rose-300")}>{fmt(r.dip)}</span>
          <div className="relative h-3 rounded bg-slate-700/40">
            <div
              className="absolute inset-y-0 rounded-l bg-rose-400/60"
              style={{ left: `${pos(r.dip)}%`, width: `${pos(spot) - pos(r.dip)}%`, opacity: 0.35 + r.p * 0.65 }}
            />
            <div
              className="absolute inset-y-0 rounded-r bg-emerald-400/60"
              style={{ left: `${pos(spot)}%`, width: `${pos(r.pop) - pos(spot)}%`, opacity: 0.35 + r.p * 0.65 }}
            />
            <div className="absolute -top-0.5 h-4 w-0.5 bg-slate-100" style={{ left: `${pos(spot)}%` }} />
          </div>
          <span className={clsx("font-mono", r.popReached ? "text-slate-500" : "text-emerald-300")}>{fmt(r.pop)}</span>
        </div>
      ))}
    </div>
  );
}
