"""Book-level exposure rules: how fast to get back in after a selloff (research only).
SPY / QQQ daily 2006-2026 (research panel). Signal at close t, trade at close t+1 (one-day lag, no look-ahead).
Cash earns the 13-week T-bill (^IRX). Cost 0.1% per side on each change in exposure (0.2% round trip)."""
import os, sys
import numpy as np, pandas as pd
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "../../../../backend"))
from signals.statistical_validation import newey_west_t_stat, deflated_sharpe_ratio, probability_of_backtest_overfitting

R = os.path.expanduser(os.environ.get("PANEL_DIR", "~/alpha_data/research"))
C = pd.read_pickle(f"{R}/close.pkl.gz", compression="gzip").sort_index()
irx = pd.read_pickle(os.path.expanduser("~/alpha_data/irx.pkl")); irx.index = pd.DatetimeIndex(irx.index).tz_localize(None).normalize()
SIDE = 0.001


def rules(p):
    m20, m50, m200 = (p.rolling(n).mean() for n in (20, 50, 200))
    below = p < m200
    def latch(exit_sig, enter_sig):
        s, out = 1.0, []
        for e, n in zip(exit_sig.values, enter_sig.values):
            if s == 1.0 and e: s = 0.0
            elif s == 0.0 and n: s = 1.0
            out.append(s)
        return pd.Series(out, p.index)
    return {
        "hold": pd.Series(1.0, p.index),
        "out_below_200d": (~below).astype(float),
        "out<200d, back>50d": latch(below, p > m50),
        "out<200d, back>20d rising": latch(below, (p > m20) & (m20 > m20.shift(5))),
        "half<200d (Protect)": np.where(below, 0.5, 1.0) * 1.0,
        "half<200d, full>50d": 0.5 + 0.5 * latch(below, p > m50),
    }


def stats(r, bench, cash):
    eq = (1 + r).cumprod(); yrs = len(r) / 252
    dd = (eq / eq.cummax() - 1).min()
    ex = r - cash
    yr = (1 + r).groupby(r.index.year).prod() - 1; yb = (1 + bench).groupby(bench.index.year).prod() - 1
    mo = (1 + r).groupby(r.index.to_period("M")).prod() - (1 + bench).groupby(bench.index.to_period("M")).prod()
    return {"CAGR%": 100 * (eq.iloc[-1] ** (1 / yrs) - 1), "vol%": 100 * r.std() * np.sqrt(252),
            "Sharpe": ex.mean() / r.std() * np.sqrt(252), "maxDD%": 100 * dd, "worst_yr%": 100 * yr.min(),
            "yrs_beat_hold%": 100 * (yr > yb + 1e-9).mean(), "vs_hold_mo%": 100 * mo.mean(), "t_vs_hold": newey_west_t_stat(mo.values, 3)}


for tk in ("SPY", "QQQ"):
    p = C[tk].dropna(); p = p[p > 0]
    ret = p.pct_change().fillna(0)
    cash = (irx.reindex(p.index).ffill().fillna(0) / 100 / 252)
    expo = {k: pd.Series(v, p.index).shift(1).fillna(1.0) for k, v in rules(p).items()}
    nets = {}
    for k, e in expo.items():
        e = e.iloc[200:]
        nets[k] = e * ret.loc[e.index] + (1 - e) * cash.loc[e.index] - e.diff().abs().fillna(0) * SIDE
    print(f"\n=== {tk} {nets['hold'].index[0].date()}..{nets['hold'].index[-1].date()} ===")
    for name, sl in (("all", slice(None)), ("2007-16", slice("2007", "2016")), ("2017-26", slice("2017", "2026"))):
        rows = {k: stats(n.loc[sl], nets["hold"].loc[sl], cash.loc[n.loc[sl].index]) for k, n in nets.items()}
        rows = pd.DataFrame(rows).T
        rows["switches/yr"] = [(expo[k].iloc[200:].loc[sl].diff().abs() > 0).sum() / (len(nets[k].loc[sl]) / 252) for k in rows.index]
        print(f"-- {name}"); print(rows.round(2).to_string())
    mon = pd.DataFrame({k: (1 + n).groupby(n.index.to_period("M")).prod() - 1 for k, n in nets.items()})
    exm = mon.sub(mon["hold"], axis=0).drop(columns="hold")
    best = exm.mean().idxmax()
    print("best vs hold:", best, "DSR", deflated_sharpe_ratio(exm[best].values, n_trials=exm.shape[1]).get("dsr"),
          "PBO", probability_of_backtest_overfitting(mon.drop(columns="hold").values))
