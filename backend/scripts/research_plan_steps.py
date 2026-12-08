"""Game-plan steps 1-3 on the 2008-2026 PIT S&P 500 panel (same costs/embargo as research_feature_set)."""
import json, sys
import numpy as np, pandas as pd
sys.path.insert(0, "/home/ubuntu/repos/stock-investing-model/backend")
import scripts.research_feature_set as rf
from signals.statistical_validation import promotion_check

N_TRIALS = 12  # 4 large-cap + 2 mid/small + these variants
COST = rf.COST_BPS / 1e4
cols = ["date", "ticker", "fwd", "spy_fwd", "y", "mkt_above_ma200"] + rf.BASELINE
p = pd.read_parquet("/home/ubuntu/model_exp/fs/panel.parquet", columns=sorted(set(cols)))
base = oos = pd.read_parquet("/home/ubuntu/model_exp/fs/oos_baseline.parquet")
gate = p.groupby("date")["mkt_above_ma200"].first()

def staggered(o, hold=3):
    d = o.dropna(subset=["fwd"])
    dates = sorted(d["date"].unique()); g = dict(tuple(d.groupby("date")))
    picks = {dt: set(g[dt].nlargest(max(1, int(len(g[dt]) * rf.TOP_Q)), "pred")["ticker"]) for dt in dates}
    rows, prev_w = [], {}
    for i, dt in enumerate(dates):
        fw = g[dt].set_index("ticker")["fwd"]
        tr = [picks[dates[j]] for j in range(max(0, i - hold + 1), i + 1)]
        w = {}
        for P in tr:
            live = [t for t in P if t in fw.index]
            for t in live:
                w[t] = w.get(t, 0) + 1 / (len(tr) * len(live))
        gross = sum(w[t] * fw[t] for t in w)
        turn = sum(max(0, w.get(t, 0) - prev_w.get(t, 0)) for t in set(w) | set(prev_w)) if prev_w else 1.0
        prev_w = w
        rows.append({"date": dt, "gross": gross, "net": gross - turn * COST, "spy": float(g[dt]["spy_fwd"].iloc[0]),
                     "all": float(g[dt]["fwd"].mean()), "turnover": turn,
                     "ic": float(g[dt]["pred"].rank().corr(g[dt]["fwd"].rank()))})
    r = pd.DataFrame(rows).set_index("date"); r["excess_net"] = r["net"] - r["spy"]; return r

def gated(r, to="cash"):
    r = r.copy(); off = gate.reindex(r.index).fillna(1) < 0.5
    alt = 0.0 if to == "cash" else r["spy"]
    sw = off.astype(int).diff().abs().fillna(0)  # switching cost in/out
    r.loc[off, "net"] = alt if to == "cash" else r.loc[off, "spy"]
    r["net"] = r["net"] - sw * COST
    r["excess_net"] = r["net"] - r["spy"]; r["off_months"] = off
    return r

def rolling_wf(years):
    import lightgbm as lgb
    d = p.dropna(subset=["y"]); dates = np.array(sorted(p["date"].unique())); out = []
    for yr in range(rf.TEST_START, pd.Timestamp(dates[-1]).year + 1):
        td = dates[pd.DatetimeIndex(dates).year == yr]
        if not len(td): continue
        cut = pd.Timestamp(td[0]) - pd.tseries.offsets.BDay(rf.EMBARGO) - pd.tseries.offsets.BDay(rf.H)
        tr = d[(d["date"] <= cut) & (d["date"] > cut - pd.DateOffset(years=years))]
        te = p[p["date"].isin(td)].copy()
        m = lgb.LGBMRegressor(**rf.PARAMS).fit(tr[rf.BASELINE].to_numpy(np.float32), tr["y"])
        te["pred"] = m.predict(te[rf.BASELINE].to_numpy(np.float32))
        out.append(te[["date", "ticker", "fwd", "spy_fwd", "pred"]])
    return pd.concat(out)

def S(r):
    s = rf.summarize(r, N_TRIALS)
    keep = ["cagr_net_pct", "spy_cagr_pct", "avg_month_excess_net_pct", "excess_t", "deflated_sharpe", "passes_bar",
            "worst_drawdown_pct", "spy_worst_drawdown_pct", "avg_turnover_pct", "beat_spy_months_pct", "by_period"]
    s = {k: s[k] for k in keep}
    if "off_months" in r: s["months_out_of_market_pct"] = round(100 * r["off_months"].mean(), 1)
    return s

res = {}
m1 = rf.portfolio(base); res["now_1m"] = S(m1)
m3 = staggered(base, 3); res["step1_hold3m"] = S(m3)
res["step2_gate_cash_1m"] = S(gated(m1, "cash")); res["step2_gate_spy_1m"] = S(gated(m1, "spy"))
res["step2_gate_cash_3m"] = S(gated(m3, "cash"))
print(json.dumps(res, indent=1), flush=True)
for yrs in (5, 8):
    o = rolling_wf(yrs); o.to_parquet(f"/home/ubuntu/model_exp/plan/oos_roll{yrs}.parquet")
    res[f"step3_roll{yrs}y_1m"] = S(rf.portfolio(o)); res[f"step3_roll{yrs}y_3m"] = S(staggered(o, 3))
    print(yrs, json.dumps({k: v for k, v in res.items() if k.startswith(f"step3_roll{yrs}")}, indent=1), flush=True)
json.dump(res, open("/home/ubuntu/model_exp/plan/result.json", "w"), indent=1, default=str)
