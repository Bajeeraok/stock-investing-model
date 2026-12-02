"""Sector ETF rotation vs SPY (research only).
Select SPDR sectors (XLRE/XLC join once they have 13 months of history), yfinance total-return closes 1999-2026.
Signal at month-end close, trade next session close, 0.1% per side on turnover. Variants are fixed up front."""
import os, sys
import numpy as np, pandas as pd, yfinance as yf
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "../../../../backend"))
from signals.statistical_validation import newey_west_t_stat, deflated_sharpe_ratio, probability_of_backtest_overfitting

SECT = "XLK XLF XLE XLV XLY XLP XLI XLB XLU XLRE XLC".split()
PK = os.path.expanduser("~/alpha_data/sector_closes.pkl")
if os.path.exists(PK):
    P = pd.read_pickle(PK)
else:
    P = yf.download(SECT + ["SPY"], start="1998-12-01", auto_adjust=True, progress=False)["Close"]; P.to_pickle(PK)
P = P.dropna(subset=["SPY"]); r = P.pct_change()
me = P.groupby(P.index.to_period("M")).tail(1).index
SIDE = 0.001


def mom(lb, skip=0):
    return P.shift(skip * 21) / P.shift(lb * 21) - 1


def weights(kind, k):
    W = pd.DataFrame(0.0, P.index, P.columns)
    m12, m6, m3 = mom(12, 1), mom(6), mom(3)
    ma = P.rolling(200).mean()
    for d in me:
        avail = [s for s in SECT if P[s].loc[:d].notna().sum() > 273]
        if not avail: W.loc[d, "SPY"] = 1; continue
        if kind == "equal_weight": W.loc[d, avail] = 1 / len(avail); continue
        sc = {"mom12_1": m12, "mom6": m6, "mom3": m3, "mom6_trend": m6}[kind].loc[d, avail].dropna()
        top = sc.nlargest(k).index
        if kind == "mom6_trend":
            for s in top: W.loc[d, s if P.loc[d, s] > ma.loc[d, s] else "SPY"] += 1 / k
        else: W.loc[d, top] = 1 / k
    W = W.loc[me].reindex(P.index).ffill().fillna(0)
    W.loc[W.sum(1) == 0, "SPY"] = 1
    return W.shift(2).fillna(0)  # decided at month-end close, filled next close, earns from the day after


variants = {"equal_weight": ("equal_weight", 0)}
for kind in ("mom12_1", "mom6", "mom3", "mom6_trend"):
    for k in (1, 2, 3):
        variants[f"{kind}_top{k}"] = (kind, k)
start = pd.Timestamp("2000-01-01")
nets = {"SPY": r["SPY"].loc[start:].fillna(0)}
for name, (kind, k) in variants.items():
    W = weights(kind, k)
    net = (W * r.fillna(0)).sum(1) - W.diff().abs().sum(1) * SIDE
    nets[name] = net.loc[start:]


def stats(x, b):
    eq = (1 + x).cumprod(); yrs = len(x) / 252
    yr = (1 + x).groupby(x.index.year).prod() - 1; yb = (1 + b).groupby(b.index.year).prod() - 1
    mo = (1 + x).groupby(x.index.to_period("M")).prod() - (1 + b).groupby(b.index.to_period("M")).prod()
    return {"CAGR%": 100 * (eq.iloc[-1] ** (1 / yrs) - 1), "vol%": 100 * x.std() * np.sqrt(252), "maxDD%": 100 * (eq / eq.cummax() - 1).min(),
            "worst_yr%": 100 * yr.min(), "yrs_beat_SPY%": 100 * (yr > yb).mean(), "vs_SPY_mo%": 100 * mo.mean(),
            "t": newey_west_t_stat(mo.values, 3), "_mo": mo}


for lab, sl in (("2000-2026", slice(None)), ("2000-12", slice("2000", "2012")), ("2013-26", slice("2013", "2026")), ("2021-26", slice("2021", "2026"))):
    T = {k: stats(v.loc[sl], nets["SPY"].loc[sl]) for k, v in nets.items()}
    print(f"\n-- {lab}"); print(pd.DataFrame({k: {a: b for a, b in v.items() if a != "_mo"} for k, v in T.items()}).T.round(2).to_string())
T = {k: stats(v, nets["SPY"]) for k, v in nets.items() if k != "SPY"}
best = max(T, key=lambda k: T[k]["vs_SPY_mo%"])
print("\nbest:", best, "DSR", deflated_sharpe_ratio(T[best]["_mo"].values, n_trials=len(T)).get("dsr"))
mon = pd.DataFrame({k: (1 + v).groupby(v.index.to_period("M")).prod() - 1 for k, v in nets.items() if k != "SPY"})
print("PBO", probability_of_backtest_overfitting(mon.values))
yr = pd.DataFrame({k: (1 + v).groupby(v.index.year).prod() - 1 for k, v in nets.items()})
print("\nper-year returns % (SPY, equal_weight, best):"); print((100 * yr[["SPY", "equal_weight", best]]).round(1).to_string())
