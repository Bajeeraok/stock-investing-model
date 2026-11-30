"use client";

import { useCallback, useEffect, useState } from "react";
import { Loader2 } from "lucide-react";
import { apiUrl } from "@/lib/apiBase";

const SECRET_KEY = "thrive.articleIngestSecret";

interface ClubFields {
  rating?: number | null;
  price_target?: number | null;
  action?: string | null;
  shares?: number | null;
  trade_price?: number | null;
  stance?: string | null;
  buy_below?: number | null;
  trim_above?: number | null;
  view_change?: string | null;
  risk_flags?: string[];
  events?: { date?: string | null; what: string }[];
}
interface IngestResult {
  tickers: string[];
  published_at?: string | null;
  summary?: string | null;
  club?: Record<string, ClubFields>;
  extraction?: string;
}
interface Stats { club_views: number; dated: number; undated: number; tickers: number; first?: string | null; last?: string | null }

const RATING: Record<number, string> = { 1: "1 (buy now)", 2: "2 (wait for a pullback)", 3: "3 (hold, don't buy)" };

function firstLine(text: string): string {
  return (text.split("\n").map((l) => l.trim()).find((l) => l.length > 15) || "Pasted Club article").slice(0, 200);
}

function clubLine(sym: string, c: ClubFields): string {
  const bits = [sym];
  if (c.rating) bits.push(`rated ${RATING[c.rating] ?? c.rating}`);
  if (c.price_target) bits.push(`target $${c.price_target.toFixed(2)}`);
  if (c.action) bits.push(`${c.action}${c.shares ? ` ${c.shares} sh` : ""}${c.trade_price ? ` @ $${c.trade_price.toFixed(2)}` : ""}`);
  if (c.buy_below) bits.push(`would add ≤ $${c.buy_below.toFixed(2)}`);
  if (c.trim_above) bits.push(`would trim ≥ $${c.trim_above.toFixed(2)}`);
  if (c.view_change) bits.push(c.view_change === "under_review" ? "thesis under review" : c.view_change === "downgraded" ? "rating cut" : "rating raised");
  if (c.risk_flags?.length) bits.push(`risks: ${c.risk_flags.map((f) => f.replace(/_/g, " ")).join(", ")}`);
  if (c.events?.length) bits.push(`coming up: ${c.events.map((e) => (e.date ? `${e.date} ` : "") + e.what).join("; ")}`);
  if (c.stance) bits.push(c.stance);
  return bits.join(" · ");
}

/** Paste a CNBC Investing Club article; the backend keeps only the extracted Club facts (advisory, tracked). */
export default function ClubPastePanel() {
  const [secret, setSecret] = useState("");
  const [savedSecret, setSavedSecret] = useState(false);
  const [text, setText] = useState("");
  const [ticker, setTicker] = useState("");
  const [url, setUrl] = useState("");
  const [date, setDate] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<IngestResult | null>(null);
  const [stats, setStats] = useState<Stats | null>(null);

  const loadStats = useCallback(() => {
    fetch(apiUrl("/api/ingest/club-stats"), { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((j) => j && setStats(j))
      .catch(() => {});
  }, []);

  useEffect(() => {
    const s = window.localStorage.getItem(SECRET_KEY) || "";
    setSecret(s);
    setSavedSecret(Boolean(s));
    loadStats();
  }, [loadStats]);

  const submit = async () => {
    setError("");
    setResult(null);
    if (!text.trim()) return setError("Paste the article text (or a free cnbc.com link) first.");
    const linkOnly = /^https?:\/\/\S+$/.test(text.trim());
    if (!secret.trim()) return setError("Enter your ARTICLE_INGEST_SECRET once (it stays on this device).");
    setBusy(true);
    try {
      const res = await fetch(apiUrl("/api/ingest/article"), {
        method: "POST",
        headers: { "Content-Type": "text/plain" },
        body: JSON.stringify({
          secret: secret.trim(),
          ticker: ticker.trim(),
          title: linkOnly ? "" : firstLine(text),
          text: linkOnly ? "" : text,
          url: linkOnly ? text.trim() : url.trim() || null,
          source: "CNBC Investing Club (pasted)",
          published: date ? `${date}T16:00:00` : null,
        }),
      });
      const j = await res.json().catch(() => ({}));
      if (!res.ok) {
        setError(
          res.status === 403
            ? "Secret doesn't match Railway's ARTICLE_INGEST_SECRET."
            : String(j?.detail || j?.error || `Failed (HTTP ${res.status})`)
        );
        return;
      }
      window.localStorage.setItem(SECRET_KEY, secret.trim());
      setSavedSecret(true);
      setResult(j as IngestResult);
      setText("");
      setTicker("");
      setUrl("");
      setDate("");
      loadStats();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Network error");
    } finally {
      setBusy(false);
    }
  };

  const input = "w-full rounded-md border border-slate-600 bg-slate-900 px-2.5 py-2 text-sm text-slate-100";
  const clubEntries = Object.entries(result?.club ?? {});

  return (
    <div className="space-y-3 text-sm text-slate-200">
      <p>
        <b>How:</b> open the Club article, select all, copy, paste below, then tap Save. For free cnbc.com news, the
        link alone works; Club articles need the copied text because we don&apos;t log in to read them. Only the Club&apos;s rating,
        target, trade and a short summary are kept, not the article.
      </p>
      <p>
        <b>Effect on signals:</b> none. It shows as a Second opinion on the ticker&apos;s Verdict tab and is tracked
        against later prices. It feeds BUY/HOLD/SELL only if it passes our test with 30+ calls.
      </p>
      {stats && (
        <p className="rounded-md border border-slate-700 bg-slate-800/50 px-2.5 py-1.5">
          <b>Collected so far:</b> {stats.club_views} Club calls on {stats.tickers} tickers
          {stats.first ? `, ${stats.first.slice(0, 10)} to ${stats.last?.slice(0, 10)}` : ""}
          {stats.undated ? ` (${stats.undated} without a publish date)` : ""}. The test needs at least 30.
        </p>
      )}
      <textarea
        className={`${input} min-h-[160px]`}
        placeholder="Paste the whole article text here (including the 'Published …' line), or just the link for a free cnbc.com article"
        value={text}
        onChange={(e) => setText(e.target.value)}
      />
      <div className="grid gap-2 sm:grid-cols-3">
        <label className="space-y-1">
          <span className="block text-[13px] text-slate-300">Main ticker (optional)</span>
          <input className={input} value={ticker} onChange={(e) => setTicker(e.target.value.toUpperCase())} placeholder="e.g. NVDA" />
        </label>
        <label className="space-y-1">
          <span className="block text-[13px] text-slate-300">Publish date (only if not in the text)</span>
          <input type="date" className={input} value={date} onChange={(e) => setDate(e.target.value)} />
        </label>
        <label className="space-y-1">
          <span className="block text-[13px] text-slate-300">Article link (optional, avoids duplicates)</span>
          <input className={input} value={url} onChange={(e) => setUrl(e.target.value)} placeholder="https://www.cnbc.com/…" />
        </label>
      </div>
      {!savedSecret && (
        <label className="block space-y-1">
          <span className="block text-[13px] text-slate-300">ARTICLE_INGEST_SECRET (asked once, saved on this device)</span>
          <input type="password" className={input} value={secret} onChange={(e) => setSecret(e.target.value)} autoComplete="off" />
        </label>
      )}
      <div className="flex flex-wrap items-center gap-3">
        <button
          type="button"
          onClick={submit}
          disabled={busy}
          className="inline-flex items-center gap-2 rounded-lg bg-emerald-600 px-4 py-2 font-medium text-white hover:bg-emerald-500 disabled:opacity-50"
        >
          {busy && <Loader2 className="h-4 w-4 animate-spin" />}
          {busy ? "Reading article…" : "Save Club article"}
        </button>
        {savedSecret && (
          <button
            type="button"
            className="text-[13px] text-slate-300 underline"
            onClick={() => {
              window.localStorage.removeItem(SECRET_KEY);
              setSecret("");
              setSavedSecret(false);
            }}
          >
            Change secret
          </button>
        )}
      </div>
      {error && <p className="rounded-md border border-red-500/40 bg-red-500/10 px-2.5 py-1.5 text-red-200">{error}</p>}
      {result && (
        <div className="space-y-1 rounded-md border border-emerald-500/40 bg-emerald-500/10 px-2.5 py-2">
          <p>
            <b>Saved for:</b> {result.tickers.join(", ")}
          </p>
          <p>
            <b>Published:</b>{" "}
            {result.published_at
              ? result.published_at.slice(0, 16).replace("T", " ") + " ET"
              : "not found. It is dated today, so add the publish date and save it again for the history test."}
          </p>
          {clubEntries.length > 0 ? (
            clubEntries.map(([sym, c]) => <p key={sym}>{clubLine(sym, c)}</p>)
          ) : (
            <p>
              <b>Club view:</b>{" "}
              {result.extraction === "unconfigured"
                ? "not read (AI extraction is off on the server), so only the clip was stored."
                : result.extraction === "failed"
                  ? "the AI read failed this time, so only the clip was stored. Tap Save again in a minute; it replaces this copy."
                  : "no rating, target or trade found in this article."}
            </p>
          )}
          {result.summary && <p><b>Summary:</b> {result.summary}</p>}
        </div>
      )}
    </div>
  );
}
