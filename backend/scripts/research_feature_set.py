"""Research only: does a ~750-input pooled feature set beat the current ~20-input set?

Point-in-time S&P 500 members (delisted names included), monthly rebalance every 21 sessions,
target = next-21-session return rank. Each test year 2008+ is predicted by LightGBM trained only
on rows whose outcome was known 26 sessions (21 + 5 embargo) before that year starts.
Portfolio test: equal-weight top 10% each month vs SPY, 10 bps round trip on every name replaced.
Promotion bar (signals/statistical_validation.promotion_check): t >= 3, deflated Sharpe >= 0.95.
Never changes production; writes data/research/feature_set_research.json.

Usage: python scripts/research_feature_set.py OHLCV_PKL [--n-trials 4] [--cache DIR]
OHLCV_PKL: yfinance (field, ticker) frame with split/dividend-adjusted Close, incl. SPY and ^IRX.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config_loader import get_data_root  # noqa: E402
from signals.statistical_validation import newey_west_t_stat, promotion_check  # noqa: E402

H = 21
EMBARGO = H + 5
COST_BPS = 10.0
TEST_START = 2008
TOP_Q = 0.10
MEMBERSHIP = Path(__file__).resolve().parents[1] / "data" / "universe" / "sp500_membership.csv"
BASELINE = ["ret_5", "ret_21", "ret_63", "rsi_14", "dist_ma_50", "dist_ma_200", "ma_50_200", "vol_21",
            "vratio_5_21", "macd_12_26_hist", "dist_hi_252", "dist_lo_252", "bb_20_pctb", "atr_14",
            "mkt_ret_21", "mkt_ret_63", "mkt_above_ma200", "mkt_vol_21", "mkt_dd_252", "rs_21", "rs_63"]
PARAMS = dict(n_estimators=400, learning_rate=0.03, num_leaves=31, min_child_samples=1000, subsample=0.7,
              subsample_freq=1, colsample_bytree=0.5, reg_lambda=5.0, n_jobs=8, verbose=-1)


STATIC_MEMBERS: set[str] | None = None
BENCH = "SPY"


def membership(index: pd.DatetimeIndex, cols: pd.Index) -> pd.DataFrame:
    if STATIC_MEMBERS is not None:
        return pd.DataFrame({c: c in STATIC_MEMBERS for c in cols}, index=index)
    m = pd.read_csv(MEMBERSHIP)
    out = pd.DataFrame(False, index=index, columns=cols)
    for r in m.itertuples():
        if r.ticker not in out.columns:
            continue
        end = pd.Timestamp(r.end_date) if isinstance(r.end_date, str) and r.end_date else index[-1]
        out.loc[pd.Timestamp(r.start_date):end, r.ticker] = True
    return out


def _rsi(c: pd.DataFrame, n: int) -> pd.DataFrame:
    d = c.diff()
    up = d.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
    dn = (-d.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
    return 100 - 100 / (1 + up / dn.replace(0, np.nan))


def stock_features(C, Hi, Lo, O, V):
    """Yields (name, daily dates x tickers frame) using data up to each day only."""
    spy = C["SPY"]
    lr = np.log(C).diff()
    slr = np.log(spy).diff()
    r1 = C.pct_change(fill_method=None)
    for w in (1, 2, 3, 5, 10, 15, 21, 42, 63, 126, 189, 252):
        yield f"ret_{w}", C / C.shift(w) - 1
    for a, b in ((21, 252), (21, 126), (21, 63)):
        yield f"mom_{b}_{a}", C.shift(a) / C.shift(b) - 1
    for w in (5, 10, 21, 42, 63, 126, 252):
        yield f"vol_{w}", lr.rolling(w).std()
        yield f"downvol_{w}", lr.clip(upper=0).rolling(w).std()
        yield f"upvol_{w}", lr.clip(lower=0).rolling(w).std()
    for w in (21, 63, 126, 252):
        yield f"skew_{w}", lr.rolling(w).skew()
        yield f"kurt_{w}", lr.rolling(w).kurt()
    ma = {w: C.rolling(w).mean() for w in (5, 10, 20, 50, 100, 150, 200)}
    for w, m in ma.items():
        yield f"dist_ma_{w}", C / m - 1
        yield f"slope_ma_{w}", m / m.shift(5) - 1
    for a, b in ((5, 20), (10, 50), (20, 50), (20, 100), (50, 200), (100, 200)):
        yield f"ma_{a}_{b}", ma[a] / ma[b] - 1
    yield "trend_days_50", (C > ma[50]).astype(float).where(ma[50].notna()).rolling(63).mean()
    del ma
    for s in (12, 26, 50):
        yield f"dist_ema_{s}", C / C.ewm(span=s, adjust=False).mean() - 1
    for n in (2, 3, 5, 9, 14, 21, 28):
        yield f"rsi_{n}", _rsi(C, n)
    for n in (5, 9, 14, 21, 42, 63):
        lo, hi = Lo.rolling(n).min(), Hi.rolling(n).max()
        k = (C - lo) / (hi - lo).replace(0, np.nan)
        yield f"stoch_{n}", k
        if n == 14:
            yield "stoch_14_d", k.rolling(3).mean()
    tp = (Hi + Lo + C) / 3
    for n in (14, 20, 50):
        yield f"cci_{n}", (tp - tp.rolling(n).mean()) / (0.015 * tp.rolling(n).std())
    for n in (10, 20, 50):
        m, s = C.rolling(n).mean(), C.rolling(n).std()
        yield f"bb_{n}_pctb", (C - (m - 2 * s)) / (4 * s)
        yield f"bb_{n}_width", 4 * s / m
    for f, sl, sg in ((12, 26, 9), (5, 35, 5), (19, 39, 9)):
        macd = C.ewm(span=f, adjust=False).mean() - C.ewm(span=sl, adjust=False).mean()
        sig = macd.ewm(span=sg, adjust=False).mean()
        yield f"macd_{f}_{sl}", macd / C
        yield f"macd_{f}_{sl}_sig", sig / C
        yield f"macd_{f}_{sl}_hist", (macd - sig) / C
        yield f"macd_{f}_{sl}_hist_slope", ((macd - sig) - (macd - sig).shift(3)) / C
    pc = C.shift(1)
    tr = pd.concat([(Hi - Lo), (Hi - pc).abs(), (Lo - pc).abs()]).groupby(level=0).max()
    atr = {n: tr.rolling(n).mean() / C for n in (5, 14, 21, 63)}
    for n, a in atr.items():
        yield f"atr_{n}", a
    yield "atr_5_63", atr[5] / atr[63]
    del tr, atr
    for n in (10, 20, 55, 126, 252):
        lo, hi = Lo.rolling(n).min(), Hi.rolling(n).max()
        yield f"donch_{n}", (C - lo) / (hi - lo).replace(0, np.nan)
        yield f"dist_hi_{n}", C / hi - 1
        yield f"dist_lo_{n}", C / lo - 1
    dv = np.log((C * V).replace(0, np.nan))
    yield "dollar_vol_21", dv.rolling(21).mean()
    yield "dollar_vol_63", dv.rolling(63).mean()
    for a, b in ((5, 21), (5, 63), (10, 63), (21, 126), (21, 252)):
        yield f"vratio_{a}_{b}", V.rolling(a).mean() / V.rolling(b).mean().replace(0, np.nan)
    yield "vol_z_21", (V - V.rolling(21).mean()) / V.rolling(21).std().replace(0, np.nan)
    illiq = (r1.abs() / (C * V).replace(0, np.nan))
    yield "amihud_21", np.log(illiq.rolling(21).mean() + 1e-12)
    yield "amihud_63", np.log(illiq.rolling(63).mean() + 1e-12)
    del illiq
    obv = (np.sign(r1) * V).fillna(0).cumsum()
    yield "obv_21", (obv - obv.shift(21)) / V.rolling(21).sum().replace(0, np.nan)
    del obv
    up = (r1 > 0).astype(float).where(r1.notna())
    for w in (10, 21, 63, 126):
        yield f"updays_{w}", up.rolling(w).mean()
    for w in (21, 63):
        yield f"maxret_{w}", r1.rolling(w).max()
        yield f"minret_{w}", r1.rolling(w).min()
    gap = O / pc - 1
    yield "gap_21", gap.rolling(21).mean()
    yield "gap_63", gap.rolling(63).mean()
    yield "absgap_21", gap.abs().rolling(21).mean()
    yield "overnight_21", gap.rolling(21).sum()
    yield "intraday_21", (C / O - 1).rolling(21).sum()
    rng = (Hi - Lo) / C
    for w in (5, 21, 63):
        yield f"range_{w}", rng.rolling(w).mean()
    clv = ((C - Lo) - (Hi - C)) / (Hi - Lo).replace(0, np.nan)
    yield "clv_5", clv.rolling(5).mean()
    yield "clv_21", clv.rolling(21).mean()
    del gap, rng, clv
    for w in (63, 126, 252):
        cov = lr.rolling(w).cov(slr)
        var = slr.rolling(w).var()
        beta = cov.div(var, axis=0)
        yield f"beta_{w}", beta
        yield f"corr_{w}", lr.rolling(w).corr(slr)
        yield f"idio_{w}", np.sqrt((lr.rolling(w).var() - beta.pow(2).mul(var, axis=0)).clip(lower=0))
        sret = spy / spy.shift(w) - 1
        yield f"resmom_{w}", (C / C.shift(w) - 1) - beta.mul(sret, axis=0)
    for w in (5, 21, 63, 126, 252):
        yield f"rs_{w}", (C / C.shift(w) - 1).sub(spy / spy.shift(w) - 1, axis=0)
    yield "autocorr_63", r1.rolling(63).corr(r1.shift(1))
    yield "log_price", np.log(C)


def market_features(C: pd.DataFrame, M: pd.DataFrame) -> dict[str, pd.Series]:
    spy = C["SPY"]
    slr = np.log(spy).diff()
    out = {f"mkt_ret_{w}": spy / spy.shift(w) - 1 for w in (5, 21, 63, 126, 252)}
    out["mkt_vol_21"] = slr.rolling(21).std() * np.sqrt(252)
    out["mkt_vol_63"] = slr.rolling(63).std() * np.sqrt(252)
    out["mkt_dd_252"] = 1 - spy / spy.rolling(252, min_periods=60).max()
    out["mkt_above_ma200"] = (spy > spy.rolling(200).mean()).astype(float)
    if "^IRX" in C.columns:
        irx = C["^IRX"].ffill()
        out["rate_3m"] = irx
        out["rate_3m_chg_63"] = irx - irx.shift(63)
    mem = C.where(M)
    out["breadth_ma200"] = (mem > mem.rolling(200, min_periods=150).mean()).where(M).mean(axis=1)
    out["breadth_ma50"] = (mem > mem.rolling(50).mean()).where(M).mean(axis=1)
    r21 = (mem / mem.shift(21) - 1).where(M)
    out["xs_disp_21"] = r21.std(axis=1)
    out["xs_mean_21"] = r21.mean(axis=1)
    return out


def build_panel(path: str, cache: Path) -> pd.DataFrame:
    pf = cache / "panel.parquet"
    if pf.exists():
        return pd.read_parquet(pf)
    raw = pd.read_pickle(path)
    C, Hi, Lo, O, V = (raw[f].astype(float) for f in ("Close", "High", "Low", "Open", "Volume"))
    C = C.where(C > 0)
    M = membership(C.index, C.columns)
    R = C.index[260::H]
    MR = M.loc[R].to_numpy()
    rows = np.nonzero(MR)
    t0 = time.time()
    cols: dict[str, np.ndarray] = {}
    for name, frame in stock_features(C, Hi, Lo, O, V):
        s = frame.loc[R].replace([np.inf, -np.inf], np.nan).where(M.loc[R])
        rk = s.rank(axis=1, pct=True)
        z = (s - s.rolling(12, min_periods=6).mean()) / s.rolling(12, min_periods=6).std()
        for tag, arr in (("", s), ("_rk", rk), ("_tsz", z), ("_rkchg", rk - rk.shift(1))):
            cols[name + tag] = arr.to_numpy(np.float32)[rows]
        print(f"{name} {time.time() - t0:.0f}s", flush=True)
    for name, ser in market_features(C, M).items():
        cols[name] = np.broadcast_to(ser.loc[R].to_numpy(np.float32)[:, None], MR.shape)[rows]
    fwd = (C.shift(-H) / C - 1).loc[R]
    spy_fwd = fwd[BENCH].to_numpy()
    p = pd.DataFrame(cols)
    p.insert(0, "date", R[rows[0]])
    p.insert(1, "ticker", C.columns[rows[1]])
    p["fwd"] = fwd.to_numpy()[rows]
    p["spy_fwd"] = spy_fwd[rows[0]]
    p = p.replace([np.inf, -np.inf], np.nan)
    p["y"] = p.groupby("date")["fwd"].rank(pct=True)
    cache.mkdir(parents=True, exist_ok=True)
    p.to_parquet(pf)
    return p


def feature_screen(p: pd.DataFrame, feats: list[str]) -> list[dict]:
    """Per-date rank IC of each input vs next-month return, t-stat over months (one-at-a-time, in-sample)."""
    d = p.dropna(subset=["fwd"])
    ics = []
    for _, g in d.groupby("date"):
        if len(g) < 100:
            continue
        x = g[feats].rank(pct=True)
        y = g["fwd"].rank(pct=True)
        xc = x - x.mean()
        yc = y - y.mean()
        ics.append((xc.mul(yc, axis=0).sum() / np.sqrt((xc ** 2).sum() * (yc ** 2).sum())).to_numpy())
    a = np.array(ics)
    out = []
    for i, f in enumerate(feats):
        col = a[:, i]
        col = col[np.isfinite(col)]
        t = newey_west_t_stat(col, lags=0)
        out.append({"feature": f, "mean_ic": round(float(col.mean()), 4) if len(col) else None,
                    "t": round(t, 2) if t is not None else None, "months": int(len(col))})
    return sorted(out, key=lambda r: -abs(r["t"] or 0))


def walk_forward(p: pd.DataFrame, feats: list[str], tag: str) -> pd.DataFrame:
    import lightgbm as lgb

    d = p.dropna(subset=["y"])
    dates = np.array(sorted(p["date"].unique()))
    oos = []
    for yr in range(TEST_START, int(pd.Timestamp(dates[-1]).year) + 1):
        test_dates = dates[pd.DatetimeIndex(dates).year == yr]
        if not len(test_dates):
            continue
        cutoff = pd.Timestamp(test_dates[0]) - pd.tseries.offsets.BDay(EMBARGO)
        tr = d[d["date"] <= cutoff - pd.tseries.offsets.BDay(H)]
        te = p[p["date"].isin(test_dates)].copy()
        m = lgb.LGBMRegressor(**PARAMS).fit(tr[feats].to_numpy(np.float32), tr["y"])
        te["pred"] = m.predict(te[feats].to_numpy(np.float32))
        oos.append(te[["date", "ticker", "fwd", "spy_fwd", "pred"]])
        print(f"  {tag} {yr}: train {len(tr)} test {len(te)}", flush=True)
        last = m
    o = pd.concat(oos)
    imp = sorted(zip(feats, last.booster_.feature_importance("gain")), key=lambda x: -x[1])[:25]
    o.attrs["importance"] = [(f, round(float(g), 1)) for f, g in imp]
    return o


def portfolio(o: pd.DataFrame) -> pd.DataFrame:
    rows, prev = [], set()
    for dt, g in o.dropna(subset=["fwd"]).groupby("date"):
        k = max(1, int(len(g) * TOP_Q))
        top = g.nlargest(k, "pred")
        names = set(top["ticker"])
        turnover = 1.0 if not prev else len(names - prev) / k
        prev = names
        gross = float(top["fwd"].mean())
        cost = turnover * COST_BPS / 1e4
        ic = float(g["pred"].rank().corr(g["fwd"].rank()))
        rows.append({"date": dt, "gross": gross, "net": gross - cost, "spy": float(g["spy_fwd"].iloc[0]),
                     "all": float(g["fwd"].mean()), "turnover": turnover, "ic": ic})
    r = pd.DataFrame(rows).set_index("date")
    r["excess_net"] = r["net"] - r["spy"]
    return r


def summarize(r: pd.DataFrame, n_trials: int) -> dict:
    yrs = len(r) * H / 252
    pc = promotion_check(list(r["excess_net"] * 100), n_trials=n_trials, holding_bars=1, cost_bps=0.0)
    wealth = (1 + r["net"]).cumprod()
    spy_w = (1 + r["spy"]).cumprod()
    return {
        "months": len(r),
        "cagr_net_pct": round(100 * (wealth.iloc[-1] ** (1 / yrs) - 1), 2),
        "spy_cagr_pct": round(100 * (spy_w.iloc[-1] ** (1 / yrs) - 1), 2),
        "avg_month_excess_net_pct": round(100 * r["excess_net"].mean(), 3),
        "beat_spy_months_pct": round(100 * (r["excess_net"] > 0).mean(), 1),
        "lost_money_months_pct": round(100 * (r["net"] < 0).mean(), 1),
        "worst_drawdown_pct": round(100 * float((wealth / wealth.cummax() - 1).min()), 1),
        "spy_worst_drawdown_pct": round(100 * float((spy_w / spy_w.cummax() - 1).min()), 1),
        "avg_turnover_pct": round(100 * r["turnover"].mean(), 1),
        "mean_ic": round(float(r["ic"].mean()), 4),
        "ic_t": round(newey_west_t_stat(r["ic"].to_numpy(), lags=0) or 0, 2),
        "excess_t": pc["t_stat"],
        "deflated_sharpe": pc["deflated_sharpe"].get("dsr"),
        "passes_bar": pc["passes"],
        "fails": pc["fails"],
        "top_vs_universe_avg_month_pct": round(100 * float((r["net"] - r["all"]).mean()), 3),
        "top_vs_universe_t": round(newey_west_t_stat((r["net"] - r["all"]).to_numpy(), lags=0) or 0, 2),
        "by_period": {k: round(100 * float(g["excess_net"].mean()), 3) for k, g in
                      r.groupby(np.where(r.index < pd.Timestamp("2016-01-01"), "2008_2015",
                                         np.where(r.index < pd.Timestamp("2021-01-01"), "2016_2020", "2021_on")))},
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("ohlcv")
    ap.add_argument("--n-trials", type=int, default=4, help="every model variant tried so far; drives the deflation")
    ap.add_argument("--cache", default="/home/ubuntu/model_exp/fs")
    ap.add_argument("--members", help="JSON of today's members {group: [tickers]} instead of PIT S&P 500 (survivor-biased)")
    ap.add_argument("--bench", default="SPY")
    ap.add_argument("--out", default="feature_set_research.json")
    a = ap.parse_args()
    global STATIC_MEMBERS, BENCH
    BENCH = a.bench
    if a.members:
        STATIC_MEMBERS = {t for v in json.loads(Path(a.members).read_text()).values() for t in v}
    cache = Path(a.cache)
    p = build_panel(a.ohlcv, cache)
    feats = [c for c in p.columns if c not in ("date", "ticker", "fwd", "spy_fwd", "y")]
    base = [f for f in BASELINE if f in feats]
    print(f"panel {p.shape}, {len(feats)} inputs, baseline {len(base)}", flush=True)
    screen = feature_screen(p, feats)
    passed = [s for s in screen if s["t"] is not None and abs(s["t"]) >= 3]
    res: dict = {"inputs_tested": len(feats), "inputs_t3": len(passed),
                 "expected_false_t3": round(len(feats) * 0.0027, 1), "top_inputs": screen[:30],
                 "n_trials": a.n_trials, "cost_bps_round_trip": COST_BPS, "rebalance_sessions": H,
                 "embargo_sessions": EMBARGO, "models": {}}
    runs = {}
    for tag, cols in (("baseline", base), ("full", feats)):
        o = walk_forward(p, cols, tag)
        o.to_parquet(cache / f"oos_{tag}.parquet")
        r = portfolio(o)
        runs[tag] = r
        res["models"][tag] = {"inputs": len(cols), **summarize(r, a.n_trials), "top_importance": o.attrs["importance"]}
        print(tag, json.dumps({k: v for k, v in res["models"][tag].items() if k != "top_importance"}), flush=True)
    diff = (runs["full"]["net"] - runs["baseline"]["net"]).dropna()
    res["full_minus_baseline"] = {
        "avg_month_pct": round(100 * diff.mean(), 3),
        "t": round(newey_west_t_stat(diff.to_numpy(), lags=0) or 0, 2),
        "ic_diff_t": round(newey_west_t_stat((runs["full"]["ic"] - runs["baseline"]["ic"]).to_numpy(), lags=0) or 0, 2),
    }
    out = get_data_root() / "research" / a.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(res, indent=1, default=str))
    print(json.dumps({k: v for k, v in res.items() if k != "top_inputs"}, indent=1, default=str))
    print("top inputs", json.dumps(screen[:15]))


if __name__ == "__main__":
    main()
