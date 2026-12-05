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
