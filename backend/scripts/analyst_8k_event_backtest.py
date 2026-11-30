"""Event study: FMP analyst upgrades/downgrades and SEC 8-K items vs 20/60-session excess returns (research only)."""
import json, math, os, sys, time, urllib.request
from concurrent.futures import ThreadPoolExecutor
import numpy as np, pandas as pd
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from signals.statistical_validation import deflated_sharpe_ratio

R = os.environ.get("PANEL_DIR", "data/research")
C = pd.read_pickle(f"{R}/close.pkl.gz", compression="gzip").sort_index()
O = pd.read_pickle(f"{R}/open.pkl.gz", compression="gzip").reindex_like(C)
C = C.where(C > 0); O = O.where(O > 0)
tickers = [t for t in C.columns if t != "SPY"]
CACHE = os.path.expanduser("~/.cache/analyst_8k_study"); os.makedirs(CACHE, exist_ok=True)
KEY = os.environ["FMP_API_KEY"]; UA = {"User-Agent": "ThriveAlpha research bajirao.kolisetty@gmail.com"}

def get(url, path, delay=0.0):
    if os.path.exists(path):
        return json.load(open(path))
    for _ in range(3):
        try:
            time.sleep(delay)
            d = json.loads(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read())
            json.dump(d, open(path, "w")); return d
        except Exception as e:
            err = e; time.sleep(2)
    return None

def grades(t):
    return t, get(f"https://financialmodelingprep.com/stable/grades?symbol={t}&limit=5000&apikey={KEY}", f"{CACHE}/g_{t}.json", 0.05) or []

with ThreadPoolExecutor(6) as ex:
    G = dict(ex.map(grades, tickers))
cik = {r["ticker"]: str(r["cik_str"]).zfill(10) for r in get("https://www.sec.gov/files/company_tickers.json", f"{CACHE}/ciks.json").values()}
E8 = {}
for t in tickers:
    c = cik.get(t.replace("-", "."), cik.get(t))
    if not c: continue
    d = get(f"https://data.sec.gov/submissions/CIK{c}.json", f"{CACHE}/s_{t}.json", 0.15)
    rec = ((d or {}).get("filings") or {}).get("recent") or {}
    E8[t] = [(f, dt, it) for f, dt, it in zip(rec.get("form", []), rec.get("filingDate", []), rec.get("items", [])) if f == "8-K"]

dates = C.index; spy = C["SPY"]
POS = ("buy", "outperform", "overweight", "strong buy", "positive", "accumulate", "sector outperform", "market outperform")
def positive(g): return any(p == (g or "").strip().lower() for p in POS)

events = {}
def add(name, t, d):
    events.setdefault(name, []).append((t, pd.Timestamp(d)))
for t, rows in G.items():
    for r in rows:
        a, d = r.get("action"), r.get("date")
        if a == "upgrade":
            add("Analyst upgrade", t, d)
            if positive(r.get("newGrade")) and not positive(r.get("previousGrade")): add("Upgrade to Buy", t, d)
        elif a == "downgrade":
            add("Analyst downgrade", t, d)
            if positive(r.get("previousGrade")) and not positive(r.get("newGrade")): add("Downgrade from Buy", t, d)
ITEMS = {"5.02": "8-K 5.02 officer/director change", "2.05": "8-K 2.05 restructuring", "2.06": "8-K 2.06 impairment",
         "4.02": "8-K 4.02 restatement", "1.01": "8-K 1.01 material agreement", "3.01": "8-K 3.01 listing notice"}
for t, rows in E8.items():
    for f, d, it in rows:
        codes = {x.strip() for x in (it or "").split(",")}
        for k, name in ITEMS.items():
            if k in codes: add(name, t, d)

COST = 0.2
def study(evs, h):
    out = []
    for t, d in evs:
        if t not in C.columns: continue
        i = dates.searchsorted(d, side="right")  # first session after the event date
        if i + h >= len(dates): continue
        e0, e1 = C[t].iat[i], C[t].iat[i + h]  # enter at the day+1 close (reaction day skipped)
        s0, s1 = spy.iat[i], spy.iat[i + h]
        if not all(np.isfinite([e0, e1, s0, s1])): continue
        out.append((dates[i], (e1 / e0 - 1) * 100 - (s1 / s0 - 1) * 100 - COST))
    return pd.DataFrame(out, columns=["d", "x"])

def nw_t(m, lags):
    x = m.values - m.values.mean(); n = len(x)
    if n < 6: return float("nan")
    v = (x @ x) / n
    for L in range(1, lags + 1):
        v += 2 * (1 - L / (lags + 1)) * (x[L:] @ x[:-L]) / n
    return m.values.mean() / math.sqrt(v / n)

rows = []
names = sorted(events)
for name in names:
    for h in (20, 60):
        df = study(events[name], h)
        if df.empty: continue
        df = df[df.d >= "2012-01-01"]
        res = {"signal": name, "h": h, "n": len(df)}
        for lab, part in (("all", df), ("2012-18", df[df.d < "2019-01-01"]), ("2019-26", df[df.d >= "2019-01-01"])):
            m = part.groupby(part.d.dt.to_period("M")).x.mean()
            res[f"{lab}_mean"] = round(part.x.mean(), 2); res[f"{lab}_n"] = len(part)
            res[f"{lab}_t"] = round(nw_t(m, max(1, math.ceil(h / 21))), 2)
            res[f"{lab}_months"] = len(m)
        m = df.groupby(df.d.dt.to_period("M")).x.mean()
        res["dsr"] = deflated_sharpe_ratio(m.values, n_trials=len(names) * 2).get("dsr")
        res["pct_pos"] = round((df.x > 0).mean() * 100, 1)
        rows.append(res)
out = pd.DataFrame(rows)
pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30)
print(out.to_string(index=False))
out.to_csv(os.path.expanduser("~/.cache/analyst_8k_study/results.csv"), index=False)
print("tickers with grades:", sum(1 for v in G.values() if v), "with 8-K:", len(E8), "first 8-K:", min((r[1] for v in E8.values() for r in v), default=None))
