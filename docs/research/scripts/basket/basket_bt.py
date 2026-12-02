"""Monthly ranked basket vs SPY (research only). Point-in-time S&P 500 members, 2007-2026.

On each month's last session (close d) rank members with fixed literature factors, no fitting:
  mom       12-1 month return (close d-21 / close d-252 - 1)            (Jegadeesh-Titman)
  lowvol    minus 252-day daily-return volatility                          (Ang et al., Frazzini-Pedersen)
  quality   TTM gross profit / total assets from EDGAR filed <= d          (Novy-Marx)
  blend     mean percentile of the factors available
  blend_stop  blend with a 15% stop from entry, checked on daily lows
Buy the top N equal-weight at the next session's open, hold to the open after the next rebalance.
Cost 0.2% round trip on the share of the basket replaced each month. Benchmarks: SPY and the
equal-weight member universe over the same open-to-open periods.
Survivor bias: delisted names missing from Yahoo are absent (flatters results).
"""
import json, os, sys
from pathlib import Path
import numpy as np, pandas as pd

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "../../../../backend"))
from signals.statistical_validation import deflated_sharpe_ratio, newey_west_t_stat, probability_of_backtest_overfitting

R = os.path.expanduser(os.environ.get("PANEL_DIR", "~/alpha_data/research"))
EDGAR = Path(os.path.expanduser(os.environ.get("EDGAR_CACHE", "~/edgar_cache")))
N = int(os.environ.get("TOP_N", 25)); COST = 0.002; STOP = 0.15
rd = lambda f: pd.read_pickle(f"{R}/{f}.pkl.gz", compression="gzip").sort_index()
C = rd("close"); O = rd("open").reindex_like(C); L = rd("low").reindex_like(C)
C, O, L = (x.where(x > 0) for x in (C, O, L))
idx = C.index
memb = pd.read_csv(os.path.join(here, "../../../../backend/data/universe/sp500_membership.csv"))
memb["start_date"] = pd.to_datetime(memb["start_date"]); memb["end_date"] = pd.to_datetime(memb["end_date"])


def members(d):
    m = memb[(memb.start_date <= d) & (memb.end_date.isna() | (memb.end_date > d))]
    return [t for t in set(m.ticker) if t in C.columns]


def quality_table():
    pk = Path(os.path.expanduser("~/alpha_data/basket_quality.pkl"))
    if pk.exists():
        return pd.read_pickle(pk)
    from signals.alpha.fundamental_factors import parse_companyfacts, _known, _ttm
    ciks = {str(v["ticker"]).upper().replace("-", "."): int(v["cik_str"])
            for v in json.loads((EDGAR / "company_tickers.json").read_text()).values()}
    out = {}
    for t in C.columns:
        p = EDGAR / f"CIK{ciks.get(t, 0):010d}.json"
        if t not in ciks or not p.exists():
            continue
        try:
            parsed = parse_companyfacts(json.loads(p.read_text()))
        except Exception:
            continue
        gp, ta = parsed.get("gross_profit"), parsed.get("assets")
        if gp is None or ta is None or gp.empty or ta.empty:
            continue
        s = {}
        for d in rebal:
            g = _ttm(_known(gp, d)); a = _known(ta, d)
            if g is not None and not a.empty and float(a["val"].iloc[-1]) > 0:
                s[d] = g / float(a["val"].iloc[-1])
        if s:
            out[t] = pd.Series(s)
    q = pd.DataFrame(out)
    q.to_pickle(pk)
    return q


me = pd.Series(idx, index=idx).groupby([idx.year, idx.month]).last()
rebal = [d for d in me.values if d >= pd.Timestamp("2007-01-31")][:-1]
rebal = [pd.Timestamp(d) for d in rebal]
pos = {d: i for i, d in enumerate(idx)}
lr = np.log(C).diff()
q = quality_table()
print("quality coverage names", q.shape[1], flush=True)

VARS = ["mom", "lowvol", "quality", "blend", "blend_stop"]
rows, prev, trades = [], {v: set() for v in VARS}, []
for k in range(len(rebal) - 1):
    d, d2 = rebal[k], rebal[k + 1]
    i, j = pos[d], pos[d2]
    if j + 1 >= len(idx):
        break
    e0, e1 = idx[i + 1], idx[j + 1]
    u = [t for t in members(d) if np.isfinite(C[t].iloc[i]) and C[t].iloc[max(0, i - 252)] > 0 and np.isfinite(O[t].loc[e0])]
    if len(u) < 100:
        continue
    f = pd.DataFrame(index=u)
    f["mom"] = C.loc[idx[i - 21], u] / C.loc[idx[i - 252], u] - 1
    f["lowvol"] = -lr[u].iloc[i - 251:i + 1].std()
    f["quality"] = q.loc[d].reindex(u) if d in q.index else np.nan
    pct = f.rank(pct=True)
    f["blend"] = pct.mean(axis=1, skipna=True).where(pct.notna().sum(axis=1) >= 2)
    f["blend_stop"] = f["blend"]
    o0, o1 = O.loc[e0, u], O.loc[e1, u].fillna(C.loc[:e1, u].ffill().iloc[-1])
    gross = o1 / o0 - 1
    lows = L.loc[e0:idx[j], u].min()
    stop_ret = gross.where(~(lows <= o0 * (1 - STOP)), -STOP)
    spy = O.at[e1, "SPY"] / O.at[e0, "SPY"] - 1
    rec = {"d": d, "spy": spy, "ew": float(gross.mean()), "n_univ": len(u)}
    for v in VARS:
        s = f[v].dropna()
        if len(s) < N:
            rec[v] = np.nan; continue
        top = set(s.nlargest(N).index)
        turn = 1.0 if not prev[v] else len(top - prev[v]) / N
        prev[v] = top
        tr = (stop_ret if v == "blend_stop" else gross)[list(top)]
        trades += [(v, d, t, float(x) - COST, float(x - spy)) for t, x in tr.items()]
        r = tr.mean()
        rec[v] = float(r) - COST * turn
    rows.append(rec)

df = pd.DataFrame(rows).set_index("d")
df.to_pickle(os.path.expanduser("~/alpha_data/basket_rows.pkl"))
X = df[VARS].sub(df.spy, axis=0)
pbo = probability_of_backtest_overfitting(X.dropna().values)
mid = pd.Timestamp("2017-01-01")


def stats(r, bench):
    x = (r - bench).dropna()
    cum = (1 + r.dropna()).cumprod(); dd = float((cum / cum.cummax() - 1).min())
    yr = (1 + r).groupby(r.index.year).prod() - (1 + bench).groupby(bench.index.year).prod()
    return {"months": len(x), "ann_ret": (1 + r.mean()) ** 12 - 1, "xs_mo": x.mean() * 100,
            "t": newey_west_t_stat(x.values), "hit": (x > 0).mean() * 100, "yrs_beat": (yr > 0).mean() * 100,
            "max_dd": dd * 100, "worst_mo": r.min() * 100, "dsr": deflated_sharpe_ratio(x.values, len(VARS))["dsr"]}


out = []
for v in VARS + ["ew"]:
    for name, sl in (("all", slice(None)), ("2007-16", slice(None, mid)), ("2017-26", slice(mid, None))):
        s = stats(df[v][sl], df.spy[sl]); s.update(var=v, period=name, vs="SPY"); out.append(s)
    s = stats(df[v], df.ew); s.update(var=v, period="all", vs="EW univ"); out.append(s)
res = pd.DataFrame(out).set_index(["var", "period", "vs"]).round(2)
spy_s = stats(df.spy, df.spy * 0)
print(f"months {len(df)}  SPY ann {((1 + df.spy.mean()) ** 12 - 1) * 100:.1f}%  SPY max dd {spy_s['max_dd']:.0f}%  PBO {pbo}")
print(res.to_string())

T = pd.DataFrame(trades, columns=["var", "d", "t", "ret", "exc"])
T.to_pickle(os.path.expanduser("~/alpha_data/basket_trades.pkl"))
print("\nPer stock-month (after cost):")
for v, g in T.groupby("var"):
    w, l = g.ret[g.ret > 0], g.ret[g.ret <= 0]
    print(f"{v:11s} trades {len(g):6d}  win {len(w) / len(g) * 100:5.1f}%  avg win {w.mean() * 100:+5.2f}%  "
          f"avg loss {l.mean() * 100:+6.2f}%  win/loss {abs(w.mean() / l.mean()):.2f}  beat SPY {(g.exc > 0).mean() * 100:5.1f}%  "
          f"worst {g.ret.min() * 100:+.0f}%")
