"use client";

import Link from "next/link";
import { useEffect, useState } from "react";

import { authFetch, errorText, getSession, setSession, type AccountUser } from "@/lib/session";

const parse = (s: string) =>
  Array.from(new Set(s.toUpperCase().split(/[\s,;]+/).map((t) => t.trim()).filter(Boolean)));

export default function Account() {
  const [user, setUser] = useState<AccountUser | null>(null);
  const [watch, setWatch] = useState("");
  const [held, setHeld] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!getSession()) {
      window.location.replace("/login");
      return;
    }
    authFetch("/api/me")
      .then(async (r) => {
        if (r.status === 401) return window.location.replace("/login");
        if (!r.ok) return setMsg(await errorText(r));
        const u: AccountUser = await r.json();
        setUser(u);
        setWatch(u.watchlist.join(", "));
        setHeld(u.holdings.map((h) => h.ticker).join(", "));
      })
      .catch(() => setMsg("Couldn't reach the server."));
  }, []);

  const save = async (patch: Partial<{ watchlist: string[]; holdings: { ticker: string }[]; email_brief: boolean }>) => {
    setSaving(true);
    setMsg(null);
    const r = await authFetch("/api/me", { method: "POST", body: JSON.stringify(patch) });
    setSaving(false);
    if (!r.ok) return setMsg(await errorText(r));
    const u: AccountUser = await r.json();
    setUser(u);
    setWatch(u.watchlist.join(", "));
    setHeld(u.holdings.map((h) => h.ticker).join(", "));
    setMsg("Saved.");
  };

  const signOut = async () => {
    await authFetch("/api/auth/logout", { method: "POST" }).catch(() => null);
    setSession(null);
    window.location.replace("/about");
  };

  const prevHeld = new Map((user?.holdings ?? []).map((h) => [h.ticker, h]));

  return (
    <div className="min-h-screen bg-slate-950 text-slate-200">
      <header className="border-b border-slate-800">
        <nav className="mx-auto flex max-w-2xl items-center gap-4 px-4 py-4 text-sm">
          <Link href="/" className="font-bold text-emerald-400">Thrive Alpha</Link>
          <Link href="/" className="text-slate-400 hover:text-slate-100">Dashboard</Link>
          <button type="button" onClick={signOut} className="ml-auto text-slate-400 hover:text-slate-100">Sign out</button>
        </nav>
      </header>
      <main className="mx-auto max-w-2xl space-y-5 px-4 py-8">
        <h1 className="text-2xl font-bold">Your agent</h1>
        {!user ? (
          <p className="text-sm text-slate-400">{msg ?? "Loading…"}</p>
        ) : (
          <>
            <p className="text-sm text-slate-400">
              Signed in as <span className="text-slate-200">{user.email}</span>. Each trading day the agent checks these stocks and tells you
              what changed: entries unlocking, new locks, stops getting close, earnings soon.
            </p>
            <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 space-y-2">
              <label className="block text-sm font-semibold" htmlFor="watch">Watchlist</label>
              <textarea
                id="watch"
                rows={3}
                value={watch}
                onChange={(e) => setWatch(e.target.value)}
                placeholder="AAPL, NVDA, BRK-B"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-sm uppercase text-slate-100 outline-none focus:border-emerald-500"
              />
              <label className="block text-sm font-semibold" htmlFor="held">Stocks you hold</label>
              <textarea
                id="held"
                rows={3}
                value={held}
                onChange={(e) => setHeld(e.target.value)}
                placeholder="MSFT, AMZN"
                className="w-full rounded-lg border border-slate-700 bg-slate-950 px-3 py-2 font-mono text-sm uppercase text-slate-100 outline-none focus:border-emerald-500"
              />
              <p className="text-xs text-slate-500">Tickers only, separated by commas or spaces. Held stocks also get stop and earnings warnings.</p>
              <button
                type="button"
                disabled={saving}
                onClick={() =>
                  save({ watchlist: parse(watch), holdings: parse(held).map((t) => prevHeld.get(t) ?? { ticker: t }) })
                }
                className="rounded-lg bg-emerald-500 px-4 py-2 text-sm font-semibold text-slate-950 hover:bg-emerald-400 disabled:opacity-60"
              >
                {saving ? "Saving…" : "Save list"}
              </button>
            </section>
            <section className="rounded-xl border border-slate-800 bg-slate-900/60 p-4">
              <label className="flex items-center justify-between gap-3 text-sm">
                <span>
                  <span className="block font-semibold">Daily email brief</span>
                  <span className="text-slate-400">Only on days something changed on your list.</span>
                </span>
                <input
                  type="checkbox"
                  checked={user.email_brief}
                  onChange={(e) => save({ email_brief: e.target.checked })}
                  className="h-5 w-5 accent-emerald-500"
                />
              </label>
            </section>
            {msg && <p className="text-sm text-slate-400">{msg}</p>}
            <p className="text-xs text-slate-500">Same calls everyone sees. Education only, not personal advice; no sizing or allocation instructions.</p>
          </>
        )}
      </main>
    </div>
  );
}
