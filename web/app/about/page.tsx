import type { Metadata } from "next";
import Link from "next/link";
import { Disclaimer } from "../learn/Disclaimer";

const PUBLISHED = process.env.NEXT_PUBLIC_PUBLISH_CONTENT === "1";
const SITE = process.env.NEXT_PUBLIC_SITE_URL || "https://thrivealpha.com";

export const metadata: Metadata = {
  metadataBase: new URL(SITE),
  title: "Thrive Alpha | Avoid the big losers, and know when SPY is the better buy",
  description:
    "Decision support for US retail investors: a downtrend check that blocks new buys, every call scored against simply owning SPY, and honest ranges and bad cases.",
  alternates: { canonical: "/about" },
  robots: PUBLISHED ? { index: true, follow: true } : { index: false, follow: false },
};

const FEATURES = [
  {
    title: "A downtrend check before every buy",
    body: "Each stock's own trend must be healthy before a new buy is allowed. In our replays, this check cut the big losers.",
  },
  {
    title: "Scored against owning SPY",
    body: "Every call is tracked against simply buying SPY over the same days. If the index did better, you see it.",
  },
  {
    title: "A clear call, with the reason",
    body: "Buy, add, hold, reduce, sell or avoid for each stock, plus the one check that is holding it back.",
  },
  {
    title: "Entry bands, not a single price",
    body: "Staged buy zones with how often each band has filled within 10 days, so you can scale in instead of chasing.",
  },
  {
    title: "Stops, targets and maximum loss",
    body: "Every idea shows where it is wrong and what it could make, plus a position-size calculator based on the risk you choose.",
  },
  {
    title: "Market weather",
    body: "Trend, fear and breadth for the whole market, so buys wait when conditions are stormy.",
  },
  {
    title: "Outlook by period",
    body: "One week to one year: a likely range and a bad case from the stock's own history. Tested since 2010, both held up.",
  },
  {
    title: "Said vs happened",
    body: "Each stock's page tracks the model's past calls against what the price actually did, misses included.",
  },
];

const POWER = [
  { n: "128", label: "US stocks and ETFs scored every night" },
  { n: "Since 2000", label: "daily prices behind each stock's odds and the market storm check (or since listing)" },
  { n: "4–5", label: "entry checks every buy must clear: trend, value, momentum, odds" },
  { n: "23,679", label: "call outcomes already checked against what happened and vs SPY, at 1 day to 3 months" },
  { n: "24", label: "automatic consistency checks per ticker, every night" },
  { n: "3", label: "core data sources: Yahoo Finance prices, FMP fundamentals and estimates, SEC filings" },
];

const PRINCIPLES = [
  "Avoiding big losses matters more than chasing the next big winner.",
  "Odds are checked against real outcomes; unproven numbers are labeled unproven.",
  "New rules must clear a strict statistical bar, after trading costs, before they can change a call.",
  "No recommendation is hidden when it turns out wrong.",
];

export default function About() {
  return (
    <div className="min-h-screen bg-slate-950 text-slate-200">
      <header className="border-b border-slate-800">
        <nav className="mx-auto flex max-w-5xl flex-wrap items-center gap-4 px-4 py-4 text-sm">
          <span className="font-bold text-emerald-400">Thrive Alpha</span>
          <Link href="/learn" className="text-slate-400 hover:text-slate-100">Learn</Link>
          <Link href="/learn/report-card" className="text-slate-400 hover:text-slate-100">Report card</Link>
          <Link href="/login" className="text-slate-400 hover:text-slate-100">Sign in</Link>
          <Link href="/" className="rounded-lg bg-emerald-500 px-3 py-1.5 font-semibold text-slate-950 hover:bg-emerald-400">Open dashboard</Link>
          {!PUBLISHED && <span className="ml-auto rounded bg-slate-800 px-2 py-0.5 text-[13px] text-slate-400">Unlisted preview</span>}
        </nav>
      </header>

      <main className="mx-auto max-w-5xl px-4">
        <section className="py-16 sm:py-24">
          <p className="text-sm font-semibold uppercase tracking-wide text-emerald-400">For US retail investors</p>
          <h1 className="mt-3 max-w-3xl text-4xl font-extrabold leading-tight sm:text-5xl">
            Avoid the big losers. Know when SPY is the better buy.
          </h1>
          <p className="mt-5 max-w-2xl text-lg leading-relaxed text-slate-400">
            Most stock sites promise winners. Our own tests found that picking large-cap winners is rarely reliable, so
            Thrive Alpha focuses on what held up: keeping you out of stocks in a downtrend, scoring every call against
            simply owning SPY, and showing a realistic bad case before you buy.
          </p>
          <div className="mt-8 flex flex-wrap gap-3 text-sm">
            <Link href="/" className="rounded-lg bg-emerald-500 px-4 py-2 font-semibold text-slate-950 hover:bg-emerald-400">
              Open the dashboard
            </Link>
            <Link href="/login" className="rounded-lg border border-emerald-500/50 px-4 py-2 font-semibold text-emerald-300 hover:border-emerald-400">
              Get the daily agent brief
            </Link>
            <Link href="/learn" className="rounded-lg border border-slate-700 px-4 py-2 font-semibold text-slate-200 hover:border-slate-500">
              Read the guides
            </Link>
          </div>
        </section>

        <section className="border-t border-slate-800 py-14">
          <h2 className="text-2xl font-bold">What it does</h2>
          <div className="mt-8 grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-3">
            {FEATURES.map((f) => (
              <div key={f.title} className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 sm:p-5">
                <h3 className="font-semibold text-slate-100">{f.title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-slate-400">{f.body}</p>
              </div>
            ))}
          </div>
        </section>

        <section className="border-t border-slate-800 py-14">
          <h2 className="text-2xl font-bold">What powers every call</h2>
          <p className="mt-2 max-w-2xl text-sm text-slate-400">
            Counted, not rounded up. A new rule goes live only after it passes a strict statistical test, after trading costs.
          </p>
          <div className="mt-8 grid grid-cols-2 gap-3 sm:gap-4 lg:grid-cols-3">
            {POWER.map((x) => (
              <div key={x.label} className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 sm:p-5">
                <p className="text-2xl font-extrabold tabular-nums text-emerald-400 sm:text-3xl">{x.n}</p>
                <p className="mt-1 text-sm leading-relaxed text-slate-400">{x.label}</p>
              </div>
            ))}
          </div>
          <p className="mt-3 text-xs text-slate-500">Figures as of December 2026.</p>
        </section>

        <section className="border-t border-slate-800 py-14">
          <h2 className="text-2xl font-bold">How we hold ourselves to account</h2>
          <ul className="mt-6 grid gap-3 sm:grid-cols-2">
            {PRINCIPLES.map((p) => (
              <li key={p} className="rounded-xl border border-slate-800 bg-slate-900/60 p-4 text-sm leading-relaxed text-slate-300">
                {p}
              </li>
            ))}
          </ul>
        </section>

        <section className="border-t border-slate-800 py-14">
          <h2 className="text-2xl font-bold">Where we are</h2>
          <p className="mt-4 max-w-3xl leading-relaxed text-slate-400">
            Thrive Alpha covers about 125 US stocks and ETFs and has tracked its calls live since November 2026. That is
            too short to claim a track record, so we don&apos;t publish performance figures yet. The private beta opens
            once the live record shows the odds hold up.
          </p>
        </section>

        <Disclaimer />
        <footer className="py-8 text-xs text-slate-500">© {new Date().getFullYear()} Thrive Alpha</footer>
      </main>
    </div>
  );
}
