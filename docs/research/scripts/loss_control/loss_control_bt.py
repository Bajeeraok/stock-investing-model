"""Loss-control rules on short-term uptrend BUYs: earnings, trailing/time stops, market filters, sizing (research only).

Entries: every 5th session, point-in-time S&P 500 members with close > MA50 > MA200. Buy next open.
Base plan (SIGNAL_RULES): stop 2 x ATR14 below entry, target 3 x ATR14 above, max 20 sessions, 10 bp round trip.
Same-day stop and target -> stop first. Gaps fill at the open.
"""
import json, math, os, sys
import warnings
import numpy as np, pandas as pd
warnings.filterwarnings("ignore", category=RuntimeWarning)
TRADES = os.path.expanduser("~/alpha_data/loss_control_trades.pkl")

R = os.path.expanduser(os.environ.get("PANEL_DIR", "~/alpha_data/research"))
ER = os.path.expanduser(os.environ.get("ER_FILE", "~/alpha_data/earnings_dates.json"))
here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "../../../../backend"))
from signals.statistical_validation import deflated_sharpe_ratio

rd = lambda f: pd.read_pickle(f"{R}/{f}.pkl.gz", compression="gzip").sort_index()
C = rd("close"); O = rd("open").reindex_like(C); H = rd("high").reindex_like(C); L = rd("low").reindex_like(C)
C, O, H, L = (x.where(x > 0) for x in (C, O, H, L))
idx = C.index
memb = pd.read_csv(os.path.join(here, "../../../../backend/data/universe/sp500_membership.csv"))
memb["start_date"] = pd.to_datetime(memb["start_date"]); memb["end_date"] = pd.to_datetime(memb["end_date"])
er = json.load(open(ER)) if os.path.exists(ER) else {}

vix_p = os.path.expanduser("~/alpha_data/vix.pkl")
if not os.path.exists(vix_p):
    import yfinance as yf
    yf.download("^VIX", start="2005-01-01", progress=False, auto_adjust=False)["Close"].squeeze().to_pickle(vix_p)
vix = pd.read_pickle(vix_p); vix.index = pd.DatetimeIndex(vix.index).tz_localize(None).normalize()
vix = vix.reindex(idx).ffill()
spy = C["SPY"]; spy_ok = (spy > spy.rolling(200).mean()).values
spy_v = spy.values
COST = 0.001; HOLD = 20; STEP = 5

VARIANTS = {
    "base": {},
    "skip_if_earnings_in_window": {"er_skip": True},
    "exit_day_before_earnings": {"er_exit": True},
    "breakeven_after_1atr": {"be": 1.0},
    "trail_2atr_from_high": {"trail": 2.0},
    "time_stop_10d_if_red": {"time": 10},
    "skip_spy_below_200d": {"spy": True},
    "skip_vix_above_30": {"vix": 30},
    "combo_er_exit+spy": {"er_exit": True, "spy": True},
    "no_stop_no_target_hold20": {"no_stop": True, "no_tgt": True},
    "stop_only_no_target": {"no_tgt": True},
    "stop_3atr": {"stop_mult": 3.0},
    "stop_1.5atr_vix_4pct_floor": {"stop_rule": "vix"},
}
FILTERS = {"skip_if_earnings_in_window": "er_in", "skip_spy_below_200d": "spy_bad", "skip_vix_above_30": "vix_hi"}


def member_mask(t):
    m = np.zeros(len(idx), bool)
    for r in memb[memb.ticker == t].itertuples():
        end = r.end_date if pd.notna(r.end_date) else idx.max()
        m |= (idx >= r.start_date) & (idx <= end)
    return m


def simulate(o, h, l, c, j, stop, tgt, atr, er_idx, v):
    hi = o[j]; e = o[j]
    last = min(j + HOLD - 1, len(c) - 1)
    if v.get("er_exit") and er_idx is not None:
        nxt = er_idx[np.searchsorted(er_idx, j)] if np.searchsorted(er_idx, j) < len(er_idx) else None
        if nxt is not None and nxt <= last:
            last = nxt - 1
            if last < j:
                return None
    for k in range(j, last + 1):
        if k > j:
            if o[k] <= stop: return o[k] / e - 1, k - j
            if o[k] >= tgt: return o[k] / e - 1, k - j
        if l[k] <= stop: return stop / e - 1, k - j
        if h[k] >= tgt: return tgt / e - 1, k - j
        hi = max(hi, h[k])
        if "be" in v and hi >= e + v["be"] * atr: stop = max(stop, e)
        if "trail" in v: stop = max(stop, hi - v["trail"] * atr)
        if "time" in v and k - j + 1 == v["time"] and c[k] < e: return c[k] / e - 1, k - j
    return c[last] / e - 1, last - j


rows = []
for t in ([] if os.path.exists(TRADES) and not os.environ.get("REBUILD") else C.columns):
    if t == "SPY" or t not in set(memb.ticker): continue
    c = C[t].values.astype(float); o = O[t].values.astype(float); h = H[t].values.astype(float); l = L[t].values.astype(float)
    if np.isnan(c).all(): continue
    s = pd.Series(c)
    ma50 = s.rolling(50).mean().values; ma200 = s.rolling(200).mean().values
    pc = np.roll(c, 1); pc[0] = np.nan
    tr = np.nanmax(np.vstack([h - l, np.abs(h - pc), np.abs(l - pc)]), axis=0)
    atr = pd.Series(tr).rolling(14).mean().values
    mm = member_mask(t)
    ed = er.get(t) or []
    er_idx = np.unique(np.searchsorted(idx.values, pd.to_datetime(ed).values)) if ed else None
    if er_idx is not None: er_idx = er_idx[er_idx < len(idx)]
    for i in range(200, len(c) - HOLD - 1, STEP):
        j = i + 1
        if not mm[i] or np.isnan(o[j]) or np.isnan(atr[i]) or not (c[i] > ma50[i] > ma200[i]): continue
        if np.isnan(c[j:j + HOLD]).any(): continue
        e = o[j]; a = atr[i]
        er_in = er_idx is not None and bool(((er_idx >= j) & (er_idx <= j + HOLD - 1)).any())
        spy_ret = spy_v[min(j + HOLD - 1, len(spy_v) - 1)] / spy_v[j] - 1 if not np.isnan(spy_v[j]) else np.nan
        rec = {"d": idx[i], "t": t, "atr_pct": a / e, "er_in": er_in, "spy20": spy_ret, "has_er": er_idx is not None,
               "spy_bad": not spy_ok[i], "vix_hi": bool(vix.iloc[i] > 30)}
        for name, v in VARIANTS.items():
            if v.get("er_skip") and er_in: continue
            if v.get("spy") and not spy_ok[i]: continue
            if v.get("vix") and vix.iloc[i] > v["vix"]: continue
            sd = max(1.5 * a * vix.iloc[i] / 20, 0.04 * e) if v.get("stop_rule") == "vix" else v.get("stop_mult", 2.0) * a
            stop = -np.inf if v.get("no_stop") else e - sd
            tgt = np.inf if v.get("no_tgt") else e + 3 * a
            r = simulate(o, h, l, c, j, stop, tgt, a, er_idx, v)
            if r is None: continue
            rec[name] = r[0] - COST; rec[name + "_days"] = r[1] + 1
        rows.append(rec)

if rows:
    pd.DataFrame(rows).to_pickle(TRADES)
df = pd.read_pickle(TRADES)
print("trades:", len(df), "tickers:", df.t.nunique(), "with earnings dates:", df[df.has_er].t.nunique())


def nw_t(m, lags=1):
    m = m - m.mean() if False else m
    x = m.values - m.values.mean(); n = len(x)
    v = (x @ x) / n
    for k in range(1, lags + 1):
        v += 2 * (1 - k / (lags + 1)) * (x[k:] @ x[:-k]) / n
    return m.values.mean() / math.sqrt(v / n) if v > 0 else float("nan")


def stats(x):
    x = x.dropna()
    g, b = x[x > 0], x[x <= 0]
    q = np.sort(x.values)
    return {"n": len(x), "mean%": x.mean() * 100, "loss%": len(b) / len(x) * 100, "avg_gain%": g.mean() * 100,
            "avg_loss%": b.mean() * 100, "worst1%": np.percentile(q, 1) * 100, "cvar5%": q[: max(1, len(q) // 20)].mean() * 100}


out = []
d0 = df[df.has_er]
for per, part in (("2006-15", d0[d0.d < "2016-01-01"]), ("2016-26", d0[d0.d >= "2016-01-01"]), ("all", d0)):
    for name in VARIANTS:
        s = stats(part[name]); s.update(variant=name, period=per)
        # each variant vs base on the same entry cohort, monthly mean, per-dollar-day return
        both = part[list(dict.fromkeys([name, "base"]))].dropna()
        diff = (both[name] - both["base"]).groupby(part.loc[both.index, "d"].dt.to_period("M")).mean()
        s["vs_base_mean%"] = diff.mean() * 100; s["vs_base_t"] = nw_t(diff, 1)
        s["avg_days"] = part[name + "_days"].mean()
        s["t_own"] = nw_t(part[name].dropna().groupby(part["d"].dt.to_period("M")).mean(), 1)
        if name in FILTERS:  # what the filter throws away: base trades it skips vs base trades it keeps
            f = part[FILTERS[name]].astype(bool); g = part["d"].dt.to_period("M")
            sk = part["base"][f].groupby(g[f]).mean(); kp = part["base"][~f].groupby(g[~f]).mean()
            dd = (kp - sk).dropna()
            s["vs_base_mean%"] = part["base"][f].mean() * 100  # mean of skipped trades
            s["vs_base_t"] = nw_t(dd, 1) if len(dd) > 3 else float("nan")  # kept minus skipped
        out.append(s)
res = pd.DataFrame(out)[["period", "variant", "n", "mean%", "loss%", "avg_gain%", "avg_loss%", "worst1%", "cvar5%", "avg_days", "t_own", "vs_base_mean%", "vs_base_t"]]
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
print(res.round(2).to_string(index=False))

# sizing: equal dollars vs equal risk (size ~ 1/ATR%), monthly cohort portfolio of base trades
d1 = df.dropna(subset=["base"]).copy()
d1["w_risk"] = (1 / d1.atr_pct); d1["m"] = d1.d.dt.to_period("M")
eq = d1.groupby("m").base.mean()
rk = (d1.base * d1.w_risk).groupby(d1.m).sum() / d1.w_risk.groupby(d1.m).sum()
print("base trade mean %.2f%% vs SPY same 20 sessions %.2f%%" % (d1.base.mean() * 100, d1.spy20.mean() * 100))
for lab, s in (("equal $", eq), ("equal risk (1/ATR)", rk)):
    cum = (1 + s).cumprod(); dd = (cum / cum.cummax() - 1).min()
    print(f"{lab:20s} monthly mean {s.mean()*100:.2f}%  sd {s.std()*100:.2f}%  worst month {s.min()*100:.1f}%  "
          f"Sharpe {s.mean()/s.std()*math.sqrt(12):.2f}  max DD of cohort chain {dd*100:.1f}%")
res.to_csv(os.path.expanduser("~/alpha_data/loss_control_results.csv"), index=False)
