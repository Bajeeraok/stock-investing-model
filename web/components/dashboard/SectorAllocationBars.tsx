"use client";

export function SectorAllocationBars({
  sectors,
  limitPct,
}: {
  sectors: { sector: string; pct: number }[] | null | undefined;
  limitPct?: number;
}) {
  const rows = [...(sectors ?? [])].filter((s) => s.pct > 0).sort((a, b) => b.pct - a.pct);
  if (!rows.length) return null;
  const top = rows.slice(0, 7);
  const rest = rows.slice(7).reduce((a, s) => a + s.pct, 0);
  if (rest > 0) top.push({ sector: "Other", pct: rest });
  const max = Math.max(...top.map((s) => s.pct), 1);
  return (
    <section className="rounded-2xl border border-td-line bg-td-surface px-4 py-3">
      <p className="text-[13px] font-bold uppercase tracking-wide text-td-muted mb-2">Sector mix</p>
      <ul className="space-y-1.5">
        {top.map((s) => {
          const over = limitPct != null && s.sector !== "Other" && s.pct > limitPct * 2;
          return (
            <li key={s.sector} className="grid grid-cols-[8.5rem_1fr_3rem] items-center gap-2 text-[12.5px]">
              <span className="truncate text-td-text/85" title={s.sector}>{s.sector}</span>
              <span className="h-2 rounded-full bg-td-line/50">
                <span
                  className={over ? "block h-2 rounded-full bg-td-warn" : "block h-2 rounded-full bg-td-accent"}
                  style={{ width: `${(s.pct / max) * 100}%` }}
                />
              </span>
              <span className="text-right tabular-nums text-td-muted">{s.pct.toFixed(1)}%</span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}
