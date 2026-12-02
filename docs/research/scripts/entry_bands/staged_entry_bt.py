"""Staged entry vs buy-at-close vs limit-at-band, on saved production EOD snapshots (what the model said that night).
Episode = ticker newly enters an entry_mode. Limit L = suggested_buy_price, else swing_entry_low.
Book return per $ allotted (unfilled cash earns 0), 0.2% round-trip cost on the deployed part, exit at close d+H.
Also checks how often price reaches each band within N sessions (band calibration)."""
import glob, json, os, pickle
import numpy as np, pandas as pd

C = os.environ.get("RESEARCH_CACHE", os.path.expanduser("~/research_data"))
COST, WAIT = 0.2, 10
snaps = {}
for p in sorted(glob.glob(f"{C}/snaps/*.json")):
    try: rows = json.load(open(p)).get("run_results") or []
    except Exception: continue
    if rows: snaps[os.path.basename(p)[:10]] = {r["ticker"]: r for r in rows if r.get("ticker")}
dates = [d for d in sorted(snaps) if os.environ.get("MIN_DATE", "") <= d <= os.environ.get("MAX_DATE", "9999")]
tick = sorted({t for d in dates for t in snaps[d] if not t.endswith("-USD")})
pk = f"{C}/ohlc_px.pkl"
if os.path.exists(pk): px = pickle.load(open(pk, "rb"))
else:
    import yfinance as yf
    px = yf.download(tick + ["SPY"], start="2026-02-01", auto_adjust=True, progress=False, threads=True)
    pickle.dump(px, open(pk, "wb"))
cl, op, lo = px["Close"], px["Open"], px["Low"]
pos = {d.date().isoformat(): i for i, d in enumerate(cl.index)}
N = len(cl)


def f(v):
    try: v = float(v); return v if v > 0 else None
    except Exception: return None


def limit_fill(t, i, L, k=WAIT):
    for j in range(i + 1, min(i + k, N - 1) + 1):
        if lo[t].iloc[j] <= L:
            o = op[t].iloc[j]
            return j, min(L, o) if o > 0 else L
    return None, None


def episode(t, d, r, H):
    if d not in pos or t not in cl: return None
    i = pos[d]
    if i + H >= N: return None
    c0, cH = cl[t].iloc[i], cl[t].iloc[i + H]
    if not (c0 > 0 and cH > 0): return None
    L = f(r.get("suggested_buy_price")) or f(r.get("swing_entry_low"))
    if not L or L >= c0: L = None
    spy = (cl["SPY"].iloc[i + H] / cl["SPY"].iloc[i] - 1) * 100
    ret = lambda e: (cH / e - 1) * 100 - COST
    full = ret(c0)
    j, fp = limit_fill(t, i, L) if L else (None, None)
    lim = ret(fp) if fp else 0.0
    late = ret(cl[t].iloc[min(i + WAIT, N - 1)])
    return dict(d=d, t=t, spy=spy, filled=fp is not None, has_limit=L is not None,
                close=full, limit=lim, staged=0.5 * full + 0.5 * (ret(fp) if fp else late),
                half_cash=0.5 * full + 0.5 * (ret(fp) if fp else 0.0))


def nw_t(x, lag):
    x = np.asarray(x, float); n = len(x)
    if n < 3: return np.nan
    e = x - x.mean(); v = e @ e / n
    for k in range(1, min(lag, n - 1) + 1): v += 2 * (1 - k / (lag + 1)) * (e[k:] @ e[:-k]) / n
    return x.mean() / np.sqrt(v / n) if v > 0 else np.nan


GROUPS = {"full_go": "full_go", "starter_only": "starter_only", "hard_lock": "hard_lock"}
for H in (20, 60):
    print(f"\n=== exit at {H} sessions; limit waits {WAIT}; cost {COST}% ===")
    out = []
    for g, mode in GROUPS.items():
        prev, rows = set(), []
        for d in dates:
            cur = {t for t, r in snaps[d].items() if r.get("entry_mode") == mode}
            for t in cur - prev:
                e = episode(t, d, snaps[d][t], H)
                if e: rows.append(e)
            prev = cur
        if not rows: continue
        df = pd.DataFrame(rows)
        lim = df[df.has_limit]
        rec = {"group": g, "episodes": len(df), "with_limit": len(lim), "fill_pct": round(100 * lim.filled.mean(), 1) if len(lim) else np.nan}
        for s in ("close", "limit", "staged", "half_cash"):
            sub = lim if s != "close" else df
            x = sub[s] - sub.spy
            rec[f"{s}_ret"] = round(sub[s].mean(), 2)
            rec[f"{s}_vsSPY"] = round(x.mean(), 2)
            rec[f"{s}_t"] = round(nw_t(x.groupby(sub.d).mean().values, H // 5), 2)
        rec["staged_minus_close_on_limit_rows"] = round((lim.staged - lim.close).mean(), 2)
        rec["worst5pct_close"] = round(np.percentile(df.close, 5), 1)
        rec["worst5pct_staged"] = round(np.percentile(lim.staged, 5), 1) if len(lim) else np.nan
        out.append(rec)
    print(pd.DataFrame(out).set_index("group").T.to_string() if out else "no complete windows")

print("\n=== Band calibration: share of ticker-days where low reaches the level within k sessions ===")
cal = []
for d in dates[::5]:
    i = pos.get(d)
    if i is None or i + WAIT >= N: continue
    for t, r in snaps[d].items():
        if t not in cl or not cl[t].iloc[i] > 0: continue
        mn = lo[t].iloc[i + 1:i + 1 + WAIT]
        for name, lvl in (("swing_entry_low", f(r.get("swing_entry_low"))), ("suggested_buy_price", f(r.get("suggested_buy_price"))),
                          ("st_band.low", f((r.get("st_band") or {}).get("low")))):
            if lvl and lvl < cl[t].iloc[i]:
                gap = (cl[t].iloc[i] / lvl - 1) * 100
                cal.append((name, r.get("entry_mode"), gap, (mn.iloc[:5] <= lvl).any(), (mn <= lvl).any()))
cal = pd.DataFrame(cal, columns=["level", "mode", "gap_pct", "hit5", "hit10"])
cal["gap"] = pd.cut(cal.gap_pct, [0, 1, 2, 4, 8, 100])
print(cal.groupby("level").agg(n=("hit5", "size"), median_gap=("gap_pct", "median"), hit5=("hit5", "mean"), hit10=("hit10", "mean")).round(2).to_string())
print(cal.groupby(["level", "gap"], observed=True).agg(n=("hit10", "size"), hit10=("hit10", "mean")).round(2).to_string())
