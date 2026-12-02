"""Did the model's REDUCE / trim / AVOID-style calls avoid losses? (research only)

Saved production EOD snapshots ($RESEARCH_CACHE/snaps/<date>.json, from GET /api/eod/snapshots/{date}):
what the model said each night. A call "episode" starts the first night a ticker gets a label it didn't
have the night before (each run counted once). Outcome: close d -> close d+h (h = 20, 60 sessions),
stock minus SPY. A sell-side call is right when the stock then lags SPY. No trade costs: these calls
mean not buying / selling, so the comparison is the stock you'd have kept vs SPY.
"""
import glob, json, os, pickle, sys
import numpy as np, pandas as pd

here = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(here, "../../../../backend"))
from signals.statistical_validation import newey_west_t_stat

CACHE = os.path.expanduser(os.environ.get("RESEARCH_CACHE", "~/research_data"))
snaps = {}
for p in sorted(glob.glob(f"{CACHE}/snaps/*.json")):
    try:
        rows = json.load(open(p)).get("run_results") or []
    except Exception:
        continue
    if rows:
        snaps[os.path.basename(p)[:10]] = {r["ticker"]: r for r in rows if r.get("ticker") and not r["ticker"].endswith("-USD")}
dates = [d for d in sorted(snaps) if d >= os.environ.get("MIN_DATE", "")]
snaps = {d: snaps[d] for d in dates}
tick = sorted({t for rs in snaps.values() for t in rs})
pk = f"{CACHE}/sell_px.pkl"
if os.path.exists(pk):
    cl = pickle.load(open(pk, "rb"))
else:
    import yfinance as yf
    cl = yf.download(tick + ["SPY"], start="2026-02-01", auto_adjust=True, progress=False, threads=True)["Close"]
    pickle.dump(cl, open(pk, "wb"))
cl.index = [d.date().isoformat() for d in cl.index]
pos = {d: i for i, d in enumerate(cl.index)}

LABELS = {
    "signal=REDUCE": lambda r: r.get("signal") == "REDUCE",
    "trim=consider_trim": lambda r: r.get("trim_recommendation") == "consider_trim",
    "trim=watch": lambda r: r.get("trim_recommendation") == "watch",
    "long=CONSIDER TRIM": lambda r: r.get("long_suggestion") == "CONSIDER TRIM",
    "medium=CONSIDER TRIM": lambda r: r.get("medium_suggestion") == "CONSIDER TRIM",
    "entry=hard_lock (no new buys)": lambda r: r.get("entry_mode") == "hard_lock",
    "falling_knife": lambda r: bool(r.get("falling_knife")),
    "--- control: long=HOLD/ADD": lambda r: r.get("long_suggestion") == "HOLD/ADD",
    "--- control: entry=full_go": lambda r: r.get("entry_mode") == "full_go",
}


def univ(d, h):
    i = pos.get(d)
    if i is None or i + h >= len(cl.index):
        return None
    cols = [t for t in snaps[d] if t in cl]
    r = cl[cols].iloc[i + h] / cl[cols].iloc[i] - 1
    return float(r.mean()) * 100


UNIV = {(d, h): univ(d, h) for d in dates for h in (20, 60)}


def fwd(t, d, h):
    if d not in pos or t not in cl:
        return None
    i = pos[d]; j = i + h
    if j >= len(cl.index):
        return None
    a, b, s0, s1 = cl[t].iloc[i], cl[t].iloc[j], cl["SPY"].iloc[i], cl["SPY"].iloc[j]
    if not (a > 0 and b > 0):
        return None
    return (b / a - 1) * 100, (b / a - 1 - (s1 / s0 - 1)) * 100


out = []
for name, f in LABELS.items():
    for h in (20, 60):
        ev, had = [], set()
        for d in dates:
            now = {t for t, r in snaps[d].items() if f(r)}
            for t in now - had:
                x = fwd(t, d, h)
                if x:
                    ev.append((d, t) + x)
            had = now
        if not ev:
            continue
        e = pd.DataFrame(ev, columns=["d", "t", "ret", "exc"])
        e["vs_u"] = e.ret - e.d.map(lambda d: UNIV[(d, h)])
        wk = e.groupby(pd.to_datetime(e.d).dt.to_period("W")).vs_u.mean()
        first = e.d < "2026-08-01"
        out.append({"label": name, "h": h, "episodes": len(e), "tickers": e.t.nunique(),
                    "stock_pct": e.ret.mean(), "vs_spy_pts": e.exc.mean(),
                    "t": newey_west_t_stat(e.exc.values), "lagged_spy_pct": (e.exc < 0).mean() * 100,
                    "fell_10pct+_pct": (e.ret <= -10).mean() * 100,
                    "vs_univ_pts": e.vs_u.mean(), "t_weekly": newey_west_t_stat(wk.values, lags=h // 5),
                    "weeks": len(wk), "vs_u_Mar-Jul": e.vs_u[first].mean(), "vs_u_Aug-Dec": e.vs_u[~first].mean()})
res = pd.DataFrame(out).round(2)
print(f"snapshots {len(dates)} ({dates[0]} .. {dates[-1]}), tickers {len(tick)}")
pd.set_option("display.width", 250)
print(res.to_string(index=False))
