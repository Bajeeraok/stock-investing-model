"""Business signs before big runs (research only).
PIT S&P 500 members with SEC EDGAR companyfacts, month-starts 2007-2025; facts used only if filed <= date.
  SUE        latest quarter diluted EPS minus same quarter last year, / std of prior 8 such changes
  gap        stock minus SPY return on the highest-volume day in the 50 days before the latest 10-Q/10-K filing
             (proxy for the earnings-release reaction); only filings in the last 95 days count as fresh
  rev_accel  YoY revenue growth positive and rising two quarters running
Outcomes from next open: 63- and 252-session return; winner = top 5% of all members' 252-session return.
0.2% round-trip cost. Survivor-biased (Yahoo lacks most delisted names)."""
import json, os, sys
from pathlib import Path
import numpy as np, pandas as pd
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "../../../../backend"))
from signals.statistical_validation import newey_west_t_stat, deflated_sharpe_ratio
from signals.alpha.fundamental_factors import parse_companyfacts

R = os.path.expanduser(os.environ.get("PANEL_DIR", "~/alpha_data/research"))
EDGAR = Path(os.path.expanduser(os.environ.get("EDGAR_CACHE", "~/edgar_cache")))
rd = lambda f: pd.read_pickle(f"{R}/{f}.pkl.gz", compression="gzip").sort_index()
C = rd("close"); O = rd("open").reindex_like(C); V = rd("volume").reindex_like(C)
C, O = (x.where(x > 0) for x in (C, O))
idx = C.index; COST = 0.002
memb = pd.read_csv(os.path.join(here, "../../../../backend/data/universe/sp500_membership.csv"))
memb["start_date"] = pd.to_datetime(memb["start_date"]); memb["end_date"] = pd.to_datetime(memb["end_date"]).fillna(idx.max())
months = pd.Series(idx, idx).groupby(idx.to_period("M")).first()
months = list(months[(months >= pd.Timestamp("2007-01-01")) & (months <= pd.Timestamp("2025-11-30"))])
ret1 = C.pct_change(); spy1 = ret1["SPY"]
volr = V / V.rolling(20).median().shift(1)
PK = Path(os.path.expanduser("~/alpha_data/business_signs.pkl"))


def yoy(q: pd.DataFrame) -> pd.DataFrame:
    q = q.sort_values("end").reset_index(drop=True)
    prev = q.shift(4)
    ok = ((q.end - prev.end).dt.days.between(340, 390))
    q["yoy_diff"] = np.where(ok, q.val - prev.val, np.nan)
    q["yoy_g"] = np.where(ok & (prev.val > 0), q.val / prev.val - 1, np.nan)
    return q


def ticker_rows(t, parsed):
    eps, rev = parsed.get("eps"), parsed.get("revenue")
    if eps is None or eps.empty: return []
    eps = yoy(eps); rev = yoy(rev) if rev is not None and not rev.empty else None
    gaps = {}
    for f in eps.filed.unique():
        w = volr[t].loc[f - pd.Timedelta(days=50):f].dropna()
        if len(w): day = w.idxmax(); gaps[f] = ret1[t].get(day, np.nan) - spy1.get(day, np.nan)
    out = []
    for d in months:
        k = eps[eps.filed <= d]
        if len(k) < 10 or (d - k.filed.max()).days > 95: continue
        diffs = k.yoy_diff.dropna()
        if len(diffs) < 7 or not np.isfinite(k.yoy_diff.iloc[-1]): continue
        sd = diffs.iloc[-9:-1].std()
        rec = {"date": d, "ticker": t, "sue": k.yoy_diff.iloc[-1] / sd if sd > 0 else np.nan,
               "gap": gaps.get(k.filed.iloc[-1], np.nan), "rev_accel": False}
        if rev is not None:
            rk = rev[rev.filed <= d].yoy_g.dropna()
            if len(rk) >= 3: rec["rev_accel"] = bool(rk.iloc[-1] > rk.iloc[-2] > rk.iloc[-3] and rk.iloc[-1] > 0)
        out.append(rec)
    return out


if PK.exists():
    F = pd.read_pickle(PK)
else:
    ciks = {str(v["ticker"]).upper().replace("-", "."): int(v["cik_str"])
            for v in json.loads((EDGAR / "company_tickers.json").read_text()).values()}
    rows = []
    for n, t in enumerate(C.columns):
        p = EDGAR / f"CIK{ciks.get(t, 0):010d}.json"
        if t not in ciks or not p.exists(): continue
        try: rows += ticker_rows(t, parse_companyfacts(json.loads(p.read_text())))
        except Exception as e: print("skip", t, e)
        if n % 100 == 0: print("tickers", n, flush=True)
    F = pd.DataFrame(rows); F.to_pickle(PK)

base = []
for d in months:
    i = idx.get_loc(d)
    if i < 260 or i + 1 + 252 >= len(idx): continue
    u = [x for x in memb[(memb.start_date <= d) & (memb.end_date >= d)].ticker if x in C.columns]
    e = O.loc[idx[i + 1], u]
    f = pd.DataFrame({"fwd12": C.loc[idx[i + 252], u] / e - 1 - COST, "fwd3": C.loc[idx[i + 63], u] / e - 1 - COST,
                      "mom": C.loc[idx[i - 21], u] / C.loc[idx[i - 252], u] - 1}).dropna()
    f["spy12"] = C["SPY"].iloc[i + 252] / O["SPY"].iloc[i + 1] - 1
    f["spy3"] = C["SPY"].iloc[i + 63] / O["SPY"].iloc[i + 1] - 1
    f["winner"] = f.fwd12 >= f.fwd12.quantile(0.95)
    f["mom_top"] = f.mom.rank(pct=True) >= 0.8
    f["date"] = d; f["ticker"] = f.index
    base.append(f)
B = pd.concat(base, ignore_index=True)
D = B.merge(F, on=["date", "ticker"], how="inner")
D["sue_top"] = D.groupby("date").sue.rank(pct=True) >= 0.8
D["sue_bot"] = D.groupby("date").sue.rank(pct=True) <= 0.2
D["gap_top"] = D.groupby("date").gap.rank(pct=True) >= 0.8
D["yr"] = D.date.dt.year
print(f"members-months {len(B)}, with fresh fundamentals {len(D)} ({D.ticker.nunique()} names), months {D.date.nunique()}")

GROUPS = {
    "all with fundamentals": lambda x: x.sue.notna() | True,
    "SUE top 20%": lambda x: x.sue_top,
    "earnings-day gap top 20%": lambda x: x.gap_top,
    "revenue accelerating": lambda x: x.rev_accel,
    "SUE top + gap up": lambda x: x.sue_top & (x.gap > 0),
    "SUE top + gap up + rev accel": lambda x: x.sue_top & (x.gap > 0) & x.rev_accel,
    "SUE top + gap up + momentum top": lambda x: x.sue_top & (x.gap > 0) & x.mom_top,
    "all 4 signs": lambda x: x.sue_top & (x.gap > 0) & x.rev_accel & x.mom_top,
    "SUE bottom 20% (control)": lambda x: x.sue_bot,
}


def table(sub, name):
    out, ex3 = [], {}
    for g, fn in GROUPS.items():
        s = sub[fn(sub)]
        if len(s) < 30: continue
        m = s.groupby("date").agg(x12=("fwd12", "mean"), s12=("spy12", "first"), x3=("fwd3", "mean"), s3=("spy3", "first"))
        ex3[g] = (m.x3 - m.s3)
        out.append({"group": g, "n": len(s), "per_month": round(len(s) / sub.date.nunique(), 1),
                    "winner%": 100 * s.winner.mean(), "beat_SPY_12m%": 100 * (s.fwd12 > s.spy12).mean(),
                    "vs_SPY_12m": 100 * (m.x12 - m.s12).mean(), "t12": newey_west_t_stat((m.x12 - m.s12).values, 12),
                    "vs_SPY_3m": 100 * (m.x3 - m.s3).mean(), "t3": newey_west_t_stat((m.x3 - m.s3).values, 3),
                    "median_12m%": 100 * s.fwd12.median(), "worst5_12m%": 100 * s.fwd12.quantile(0.05)})
    print(f"\n-- {name}"); print(pd.DataFrame(out).set_index("group").round(2).to_string())
    return ex3

print(f"base winner rate (all members) {100*B.winner.mean():.1f}%")
ex = table(D, "2007-2025")
table(D[D.yr <= 2015], "2007-15")
table(D[D.yr >= 2017], "2017-25 (2016 embargoed)")
best = max((g for g in ex if "control" not in g and g != "all with fundamentals"), key=lambda g: ex[g].mean())
print("best 3m vs SPY:", best, "DSR", deflated_sharpe_ratio(ex[best].dropna().values, n_trials=len(GROUPS) - 2).get("dsr"))
