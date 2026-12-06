"use client";

import { useEffect, useState } from "react";
import { Moon } from "lucide-react";
import { apiUrl } from "@/lib/apiBase";

type OvernightItem = {
  ticker: string;
  previous_close: number;
  mark_price: number;
  change_pct: number;
  at_et: string;
  heads_up?: boolean;
};

type OvernightSnapshot = { feed_available?: boolean; items?: OvernightItem[]; as_of_et?: string };

function fmtTime(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? ""
    : d.toLocaleTimeString("en-US", { timeZone: "America/New_York", hour: "numeric", minute: "2-digit" }) + " ET";
}

/** Overnight-session (9 PM–4 AM ET) move vs last close. Display only; hidden when the feed has no overnight trades. */
export function OvernightMoves({ ticker }: { ticker?: string }) {
  const [snap, setSnap] = useState<OvernightSnapshot | null>(null);

  useEffect(() => {
    let alive = true;
    fetch(apiUrl("/api/overnight/snapshot"), { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((j) => alive && setSnap(j))
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, []);

  if (!snap?.feed_available) return null;
  const items = (snap.items ?? []).filter((i) => !ticker || i.ticker === ticker.toUpperCase());
  if (items.length === 0) return null;
  const shown = ticker ? items : [...items].sort((a, b) => Math.abs(b.change_pct) - Math.abs(a.change_pct)).slice(0, 8);

  return (
    <div className="rounded-lg border border-indigo-500/30 bg-indigo-950/20 px-3 py-2 text-[13px]">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="flex items-center gap-1 font-semibold text-indigo-300">
          <Moon className="h-3.5 w-3.5" aria-hidden />
          Overnight move
        </span>
        {shown.map((i) => (
          <span key={i.ticker} className="font-mono">
            {!ticker && <span className="text-slate-300 mr-1">{i.ticker}</span>}
            <span className={i.change_pct >= 0 ? "text-emerald-300" : "text-red-300"}>
              {i.change_pct >= 0 ? "+" : ""}
              {i.change_pct.toFixed(1)}%
            </span>
            {ticker && (
              <span className="text-slate-400 ml-1">
                ${i.mark_price.toFixed(2)} vs close ${i.previous_close.toFixed(2)} · {fmtTime(i.at_et)}
              </span>
            )}
            {i.heads_up && <span className="ml-1 text-amber-300">≥5%</span>}
          </span>
        ))}
      </div>
      <p className="mt-1 text-[11px] text-slate-500">
        Thin overnight trading, capped at ±20% bands. Display only: stops and buy/sell levels use regular-session prices.
      </p>
    </div>
  );
}
