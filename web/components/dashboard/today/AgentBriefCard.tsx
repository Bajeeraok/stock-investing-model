"use client";

import { useEffect, useState } from "react";
import { clsx } from "clsx";

import { apiUrl } from "@/lib/apiBase";
import { authFetch, getSession } from "@/lib/session";

type BriefItem = { ticker: string; kind: string; tone: "up" | "down" | "info"; title: string; detail: string; held: boolean };
type Brief = { as_of: string | null; prev_as_of: string | null; items: BriefItem[]; watched?: number; status?: string };

const DOT = { up: "bg-td-accent", down: "bg-td-crit", info: "bg-td-warn" } as const;

/** What the agent noticed on your holdings and watchlist since the last signal day. Same call for everyone. */
export function AgentBriefCard({ onTickerClick }: { onTickerClick?: (t: string) => void }) {
  const [brief, setBrief] = useState<Brief | null>(null);
  const [all, setAll] = useState(false);
  const [signedIn, setSignedIn] = useState(false);
  useEffect(() => {
    const ac = new AbortController();
    const mine = Boolean(getSession());
    setSignedIn(mine);
    (mine
      ? authFetch("/api/me/brief", { signal: ac.signal }).then((r) => (r.ok ? r : fetch(apiUrl("/api/agent-brief"), { signal: ac.signal, cache: "no-store" })))
      : fetch(apiUrl("/api/agent-brief"), { signal: ac.signal, cache: "no-store" }))
      .then((r) => (r.ok ? r.json() : null))
      .then((j) => j && setBrief(j))
      .catch(() => {});
    return () => ac.abort();
  }, []);
  if (!brief || brief.status !== "ok") return null;
  const items = brief.items ?? [];
  const shown = all ? items : items.slice(0, 5);
  const fmt = (d: string | null) =>
    d ? new Date(`${d}T12:00:00`).toLocaleDateString("en-US", { month: "short", day: "numeric" }) : "";
  return (
    <section className="rounded-2xl border border-td-accent/30 bg-td-surface px-4 py-3.5">
      <div className="flex items-baseline justify-between gap-2 mb-2">
        <h3 className="text-[11.5px] font-semibold uppercase tracking-wider text-td-accent">Your agent · {items.length} update{items.length === 1 ? "" : "s"}</h3>
        <span className="text-[11px] text-td-muted tabular-nums">
          {brief.prev_as_of ? `${fmt(brief.prev_as_of)} → ${fmt(brief.as_of)}` : fmt(brief.as_of)}
        </span>
      </div>
      {!brief.prev_as_of ? (
        <p className="text-[12.5px] text-td-muted">Watching {brief.watched ?? 0} of your stocks. Changes show here from the next signal day.</p>
      ) : items.length === 0 ? (
        <p className="text-[12.5px] text-td-muted">Nothing changed on your {brief.watched ?? 0} stocks: no locks, stops or earnings to flag.</p>
      ) : (
        <ul className="space-y-2">
          {shown.map((i) => (
            <li key={`${i.ticker}-${i.kind}-${i.title}`}>
              <button type="button" onClick={() => onTickerClick?.(i.ticker)} className="w-full text-left flex items-start gap-2">
                <span className={clsx("mt-1.5 h-2 w-2 shrink-0 rounded-full", DOT[i.tone] ?? DOT.info)} />
                <span className="min-w-0">
                  <span className="text-[13.5px] font-semibold text-td-text">{i.title}</span>
                  {i.held && <span className="ml-1.5 rounded bg-td-surface2 px-1 text-[10.5px] text-td-muted">you hold</span>}
                  {i.detail && <span className="block text-[12px] text-td-muted leading-snug">{i.detail}</span>}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}
      {items.length > 5 && (
        <button type="button" onClick={() => setAll((a) => !a)} className="mt-2 text-[12px] font-semibold text-td-accent">
          {all ? "Show fewer" : `Show all ${items.length}`}
        </button>
      )}
      <p className="mt-2 text-[11px] text-td-muted">
        Same call everyone sees.{" "}
        {signedIn ? (
          <a href="/account" className="font-semibold text-td-accent">Edit your list and email</a>
        ) : (
          <a href="/login" className="font-semibold text-td-accent">Sign in to get this daily for your own stocks</a>
        )}
      </p>
    </section>
  );
}
