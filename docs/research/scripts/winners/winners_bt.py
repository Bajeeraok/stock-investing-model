"""Winner profile + let-winners-run exits (research only).
PIT S&P 500 members, month-starts 2007-2025. Winner = next-252-session return in the top 5% of that month's members.
Fixed profile (no fitting): within 5% of 52-week high, top-20% 12-1 momentum, above 200d MA.
Exits on profile buys (enter next open): hold 252, +30% target / -15% stop, 25% trailing stop, 15% stop then 25% trail.
Survivor-biased (missing delisted names). 0.2% round-trip cost. Halves 2007-15 / 2017-25 with a 12-month embargo (2016 dropped)."""
import os, sys
import numpy as np, pandas as pd
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "../../../../backend"))
from signals.statistical_validation import newey_west_t_stat

R = os.path.expanduser(os.environ.get("PANEL_DIR", "~/alpha_data/research"))
rd = lambda f: pd.read_pickle(f"{R}/{f}.pkl.gz", compression="gzip").sort_index()
C = rd("close"); O = rd("open").reindex_like(C); L = rd("low").reindex_like(C); Hh = rd("high").reindex_like(C)
C, O, L, Hh = (x.where(x > 0) for x in (C, O, L, Hh))
idx = C.index
memb = pd.read_csv(os.path.join(here, "../../../../backend/data/universe/sp500_membership.csv"))
memb["start_date"] = pd.to_datetime(memb["start_date"]); memb["end_date"] = pd.to_datetime(memb["end_date"]).fillna(idx.max())
COST, HZ = 0.002, 252
ma200 = C.rolling(200).mean(); hi52 = C.rolling(252).max()
months = pd.Series(idx, idx).groupby(idx.to_period("M")).first()
months = months[(months >= pd.Timestamp("2007-01-01")) & (months <= pd.Timestamp("2025-11-30"))]


def members(d):
    m = memb[(memb.start_date <= d) & (memb.end_date >= d)].ticker
    return [t for t in m if t in C.columns]


def exit_ret(t, i, kind):
    e = O[t].iloc[i + 1]
    if not e > 0: return None
    end = min(i + 1 + HZ, len(idx) - 1)
    peak = e
    for j in range(i + 1, end + 1):
        lo, hi = L[t].iloc[j], Hh[t].iloc[j]
        if not (lo > 0): continue
        if kind == "target30_stop15":
            if lo <= e * 0.85: return 0.85 - 1 - COST
            if hi >= e * 1.30: return 0.30 - COST
        elif kind in ("trail25", "stop15_trail25"):
            stop = peak * 0.75
            if kind == "stop15_trail25": stop = max(stop, e * 0.85)
            if lo <= stop: return stop / e - 1 - COST
            peak = max(peak, hi)
    c = C[t].iloc[end]
    return (c / e - 1 - COST) if c > 0 else None


rows = []
for d in months:
    i = idx.get_loc(d)
    if i < 260 or i + 1 + HZ >= len(idx): continue
    u = members(d)
    f = pd.DataFrame(index=u)
    f["mom"] = C.loc[idx[i - 21], u] / C.loc[idx[i - 252], u] - 1
    f["near_high"] = C.loc[d, u] / hi52.loc[d, u] - 1
    f["above200"] = C.loc[d, u] > ma200.loc[d, u]
    f["fwd"] = C.loc[idx[i + 1 + HZ], u] / O.loc[idx[i + 1], u] - 1
    f["spy"] = C["SPY"].iloc[i + 1 + HZ] / O["SPY"].iloc[i + 1] - 1
    f = f.dropna()
    f["winner"] = f.fwd >= f.fwd.quantile(0.95)
    f["mom_pct"] = f.mom.rank(pct=True)
    f["profile"] = (f.near_high >= -0.05) & (f.mom_pct >= 0.8) & f.above200
    f["date"] = d; f["ticker"] = f.index
    rows.append(f)
df = pd.concat(rows, ignore_index=True)
df["yr"] = df.date.dt.year
print(f"stock-months {len(df)}, months {df.date.nunique()}, base winner rate {100*df.winner.mean():.1f}%")

def table(sub, name):
    out = []
    for g, s in (("all members", sub), ("profile", sub[sub.profile]), ("not profile", sub[~sub.profile]),
                 ("top-20% momentum", sub[sub.mom_pct >= 0.8]), ("within 5% of high", sub[sub.near_high >= -0.05]),
                 ("bottom-20% momentum", sub[sub.mom_pct <= 0.2])):
        m = s.groupby("date").agg(w=("winner", "mean"), x=("fwd", "mean"), spy=("spy", "first"))
        out.append({"group": g, "n": len(s), "winner_rate%": 100 * s.winner.mean(), "beat_SPY%": 100 * (s.fwd > s.spy).mean(),
                    "avg_12m%": 100 * s.fwd.mean(), "median_12m%": 100 * s.fwd.median(),
                    "vs_SPY_pts": 100 * (m.x - m.spy).mean(), "t_vs_SPY": newey_west_t_stat((m.x - m.spy).values, 12)})
    print(f"\n-- {name}"); print(pd.DataFrame(out).set_index("group").round(2).to_string())

table(df, "2007-2025 all")
table(df[df.yr <= 2015], "2007-15")
table(df[df.yr >= 2017], "2017-25 (after 12m embargo)")

prof = df[df.profile]
print("\nprofile confidence by year (winner rate vs base 5%):")
print(prof.groupby("yr").winner.mean().mul(100).round(1).to_string())

ex = []
for r in prof.itertuples():
    i = idx.get_loc(r.date)
    rec = {"date": r.date, "spy": r.spy, "hold252": r.fwd - COST}
    for k in ("target30_stop15", "trail25", "stop15_trail25"):
        rec[k] = exit_ret(r.ticker, i, k)
    ex.append(rec)
ex = pd.DataFrame(ex).dropna()
print(f"\n-- exits on {len(ex)} profile buys (12-month max hold)")
out = []
for k in ("hold252", "target30_stop15", "trail25", "stop15_trail25"):
    x = ex[k]; w, l = x[x > 0], x[x <= 0]
    m = ex.groupby("date").agg(x=(k, "mean"), spy=("spy", "first"))
    out.append({"exit": k, "win%": 100 * (x > 0).mean(), "avg_win%": 100 * w.mean(), "avg_loss%": 100 * l.mean(),
                "win/loss": w.mean() / -l.mean(), "avg%": 100 * x.mean(), "worst5%": 100 * x.quantile(0.05),
                "best5%": 100 * x.quantile(0.95), "vs_SPY_pts": 100 * (m.x - m.spy).mean(),
                "t_vs_SPY": newey_west_t_stat((m.x - m.spy).values, 12)})
print(pd.DataFrame(out).set_index("exit").round(2).to_string())
