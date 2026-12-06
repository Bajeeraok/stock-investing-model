"use client";

/** Past forecasts vs what happened: predicted range (bar), predicted middle (dash), actual (dot). */
import React from "react";
import { Bar, Cell, ComposedChart, ResponsiveContainer, Scatter, Tooltip, XAxis, YAxis } from "recharts";

export type RangeHistoryRow = {
  date: string;
  lo?: number | null;
  hi?: number | null;
  mid?: number | null;
  actual?: number | null;
  inside?: boolean | null;
};

const fmt = (n: number) => `$${n.toFixed(2)}`;

function Dash(props: { cx?: number; cy?: number }) {
  const { cx, cy } = props;
  if (cx == null || cy == null) return <g />;
  return <line x1={cx - 7} x2={cx + 7} y1={cy} y2={cy} stroke="#e2e8f0" strokeWidth={2} />;
}

export function RangeHistoryChart({ rows, height = 150 }: { rows: RangeHistoryRow[]; height?: number }) {
  const data = [...rows]
    .reverse()
    .map((r) => ({
      x: r.date.slice(5),
      range: r.lo != null && r.hi != null ? [r.lo, r.hi] : null,
      mid: r.mid ?? null,
      actual: r.actual ?? null,
      inside: r.inside,
    }));
  if (!data.some((d) => d.actual != null)) return null;
  const hasRange = data.some((d) => d.range);
  return (
    <div>
      <div className="w-full" style={{ height }}>
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={data} margin={{ top: 6, right: 6, bottom: 0, left: 0 }}>
            <XAxis dataKey="x" tick={{ fill: "#94a3b8", fontSize: 10 }} axisLine={false} tickLine={false} interval="preserveStartEnd" />
            <YAxis
              domain={["auto", "auto"]}
              tick={{ fill: "#94a3b8", fontSize: 10 }}
              axisLine={false}
              tickLine={false}
              width={52}
              tickFormatter={(v: number) => fmt(v)}
            />
            <Tooltip
              contentStyle={{ background: "#0f172a", border: "1px solid #334155", fontSize: 12, padding: "4px 8px" }}
              itemStyle={{ color: "#e2e8f0", padding: 0 }}
              labelStyle={{ color: "#94a3b8" }}
              formatter={(v: unknown, name: string) => (Array.isArray(v) ? [`${fmt(v[0])}–${fmt(v[1])}`, name] : [fmt(Number(v)), name])}
            />
            {hasRange && <Bar dataKey="range" name="Predicted range" fill="rgba(100,116,139,0.45)" barSize={10} radius={3} isAnimationActive={false} />}
            <Scatter dataKey="mid" name="Predicted" shape={<Dash />} isAnimationActive={false} />
            <Scatter dataKey="actual" name="Actual" isAnimationActive={false}>
              {data.map((d, i) => (
                <Cell key={i} fill={d.inside === false ? "#fb7185" : "#34d399"} />
              ))}
            </Scatter>
          </ComposedChart>
        </ResponsiveContainer>
      </div>
      <div className="flex flex-wrap gap-x-3 text-[11px] text-slate-500">
        {hasRange && (
          <span>
            <span className="mr-1 inline-block h-2 w-3 rounded-sm bg-slate-500/60" />
            Predicted range
          </span>
        )}
        <span>
          <span className="mr-1 inline-block h-0.5 w-3 bg-slate-200 align-middle" />
          Predicted
        </span>
        <span>
          <span className="mr-1 inline-block h-2 w-2 rounded-full bg-emerald-400" />
          Actual, inside range
        </span>
        <span>
          <span className="mr-1 inline-block h-2 w-2 rounded-full bg-rose-400" />
          Actual, outside
        </span>
      </div>
    </div>
  );
}
