"""Do options predict next-month stock returns? Free Polygon (2y end-of-day option aggregates, 5 calls/min).

Once a month (first session after the monthly expiry) for the 50 most-traded S&P 500 stocks we pull the next monthly
expiry's ATM call + ATM put (same strike) and a ~10% OTM put, then test against the following month's return:
  cpiv  = IV(ATM call) - IV(ATM put)                (Cremers & Weinbaum 2010: higher -> better returns)
  skew  = IV(OTM put)  - IV(ATM call)               (Xing, Zhang & Zhao 2010: higher -> worse returns)
  vrp   = realized vol 20d - IV(ATM avg)             (Bali & Hovakimian 2009: higher -> worse returns)
  python options_signals.py fetch      (resumable cache, ~12 h)
  python options_signals.py analyze
Return = adjusted close d+1 -> adjusted close at the next measurement date + 1, minus the universe mean, 10 bp cost.
"""
import json, math, os, sys, time, urllib.request, urllib.error
from datetime import date, timedelta
from pathlib import Path
import numpy as np, pandas as pd

ROOT = Path(os.path.expanduser(os.environ.get("ALPHA_DATA", "~/alpha_data")))
CACHE = ROOT / "polygon_opts"; CACHE.mkdir(parents=True, exist_ok=True)
PANEL = ROOT / "research"
PACE = 12.5
N_STOCKS = 50
FIRST_EXP, LAST_EXP = date(2025, 1, 17), date(2026, 11, 20)


def panel(f):
    return pd.read_pickle(PANEL / f"{f}.pkl.gz", compression="gzip").sort_index()


def universe():
    p = ROOT / "opt_universe.json"
    if p.exists():
        return json.loads(p.read_text())
    sys.path.insert(0, str(Path(__file__).resolve().parents[4] / "backend"))
    from research.panel import _etfs
    c, v = panel("close"), panel("volume")
    m = pd.read_csv(Path(__file__).resolve().parents[4] / "backend/data/universe/sp500_membership.csv")
    cur = set(m[m.end_date.isna()].ticker) - set(_etfs()) - {"GOOG"}  # one share class per company
    dv = (c * v).loc["2024-11-01":"2025-11-01"].mean()
    t = [x for x in dv.sort_values(ascending=False).index if x in cur][:N_STOCKS]
    p.write_text(json.dumps(t))
    return t


def _get(url):
    key = os.environ["POLYGON_API_KEY"].strip()
    for _ in range(4):
        try:
            r = json.loads(urllib.request.urlopen(urllib.request.Request(url, headers={"Authorization": f"Bearer {key}"}), timeout=30).read())
            time.sleep(PACE)
            return r
        except urllib.error.HTTPError as e:
            if e.code == 429:
                time.sleep(65); continue
            time.sleep(PACE)
            return {"http": e.code}
        except Exception:
            time.sleep(20)
    return None


def aggs(sym, a, b):
    f = CACHE / f"{sym.replace(':', '_')}_{a}_{b}.json"
    if f.exists():
        return json.loads(f.read_text())
    r = _get(f"https://api.polygon.io/v2/aggs/ticker/{sym}/range/1/day/{a}/{b}?adjusted=false&limit=50000")
    if r is None:
        return {}
    out = {str(pd.Timestamp(x["t"], unit="ms", tz="America/New_York").date()): x["c"] for x in r.get("results") or []}
    if r.get("http") in (None, 404, 403):
        f.write_text(json.dumps(out))
    return out


def sessions():
    return [d.date() for d in panel("close").index]


def expiries():
    days = set(sessions()); out = []
    y, mo = FIRST_EXP.year, FIRST_EXP.month
    while True:
        d = date(y, mo, 15)
        d += timedelta(days=(4 - d.weekday()) % 7)
        while d not in days and d > date(y, mo, 14):
            d -= timedelta(days=1)  # holiday Friday -> Thursday
        if d > LAST_EXP:
            return out
        out.append(d)
        y, mo = (y + 1, 1) if mo == 12 else (y, mo + 1)


def measure_dates():
    s = sessions(); ex = [date(2024, 12, 20)] + expiries()
    return [(next(x for x in s if x > ex[i - 1]), ex[i]) for i in range(1, len(ex))]


def occ(u, exp, cp, k):
    return f"O:{u.replace('-', '')}{exp:%y%m%d}{cp}{int(round(k * 1000)):08d}"


def strike_steps(s):
    return (50.0, 25.0, 10.0) if s > 1000 else (10.0, 5.0) if s > 400 else (5.0, 2.5, 1.0) if s > 30 else (1.0, 0.5)


def raw_close(t):
    return aggs(t.replace("-", "."), "2024-11-01", "2026-11-27")


def pick(u, exp, cp, target, d):
    for inc in strike_steps(target):
        k = round(target / inc) * inc
        a = aggs(occ(u, exp, cp, k), d, exp)
        if a:
            return k, a
    return None, {}


MANIFEST = ROOT / "opt_manifest.json"


def fetch():
    tick = universe(); md = measure_dates()
    man = json.loads(MANIFEST.read_text()) if MANIFEST.exists() else {}
    print(len(tick), "stocks", len(md), "months", flush=True)
    for d, exp in md:
        for u in tick:
            key = f"{u}|{d}|{exp}"
            if key in man:
                continue
            s = raw_close(u).get(str(d))
            if not s:
                continue
            k, ca = pick(u, exp, "C", s, d)
            rec = {"S": s, "kc": k}
            if k is not None:
                rec["p"] = aggs(occ(u, exp, "P", k), d, exp)
                rec["c"] = ca
                ko, po = pick(u, exp, "P", 0.9 * s, d)
                rec.update(ko=ko, po=po)
            man[key] = rec
            MANIFEST.write_text(json.dumps(man))
        print(d, exp, "done", flush=True)


def bs(S, K, T, r, sig, cp):
    if sig <= 0 or T <= 0:
        return max(0.0, (S - K) if cp == "C" else (K - S))
    d1 = (math.log(S / K) + (r + sig * sig / 2) * T) / (sig * math.sqrt(T)); d2 = d1 - sig * math.sqrt(T)
    N = lambda x: 0.5 * (1 + math.erf(x / math.sqrt(2)))
    return S * N(d1) - K * math.exp(-r * T) * N(d2) if cp == "C" else K * math.exp(-r * T) * N(-d2) - S * N(-d1)


def iv(price, S, K, T, r, cp):
    lo, hi = 1e-4, 5.0
    if price < bs(S, K, T, r, lo, cp) or price > bs(S, K, T, r, hi, cp):
        return np.nan
    for _ in range(80):
        m = (lo + hi) / 2
        lo, hi = (m, hi) if bs(S, K, T, r, m, cp) < price else (lo, m)
    return (lo + hi) / 2


def analyze():
    import yfinance as yf
    global MAN
    MAN = json.loads(MANIFEST.read_text())
    tick = universe(); md = measure_dates()
    irx = yf.download("^IRX", start="2024-11-01", progress=False, auto_adjust=False)["Close"].squeeze() / 100
    irx.index = pd.DatetimeIndex(irx.index).tz_localize(None).date
    C = panel("close"); C.index = C.index.date
    lr = np.log(C).diff()
    rows = []
    s_all = sessions(); ends = [x for x, _ in md[1:]] + [next(x for x in s_all if x > LAST_EXP)]
    for i, (d, exp) in enumerate(md):
        d_next = ends[i]
        s_list = sessions()
        e0 = s_list[s_list.index(d) + 1]; e1 = s_list[s_list.index(d_next) + 1] if d_next in s_list and s_list.index(d_next) + 1 < len(s_list) else None
        if e1 is None:
            continue
        r = float(irx.get(d, irx[irx.index <= d].iloc[-1]))
        T = (exp - d).days / 365
        for u in tick:
            S = raw_close(u).get(str(d))
            if not S:
                continue
            m = MAN.get(f"{u}|{d}|{exp}") or {}
            c0, p0, o0 = ((m.get(x) or {}).get(str(d)) for x in ("c", "p", "po"))
            if not c0 or not p0:
                continue
            got = {"C": (m["kc"], c0), "P": (m["kc"], p0)}
            if o0:
                got["Po"] = (m["ko"], o0)
            ivc = iv(got["C"][1], S, got["C"][0], T, r, "C"); ivp = iv(got["P"][1], S, got["P"][0], T, r, "P")
            ivo = iv(got["Po"][1], S, got["Po"][0], T, r, "P") if "Po" in got else np.nan
            rv = lr[u].loc[:d].tail(20).std() * math.sqrt(252) if u in lr else np.nan
            ret = C.at[e1, u] / C.at[e0, u] - 1 if u in C else np.nan
            rows.append({"d": d, "t": u, "cpiv": ivc - ivp, "skew": ivo - ivc, "vrp": rv - (ivc + ivp) / 2, "ret": ret})
    df = pd.DataFrame(rows).dropna(subset=["ret"])
    df["xret"] = df.ret - df.groupby("d").ret.transform("mean")
    df.to_pickle(ROOT / "options_signal_rows.pkl")
    print("rows", len(df), "months", df.d.nunique(), "stocks", df.t.nunique())
    out = []
    for sig, sign in (("cpiv", 1), ("skew", -1), ("vrp", -1)):
        g = df.dropna(subset=[sig])
        ic = g.groupby("d").apply(lambda x: x[sig].rank().corr(x.xret.rank()) if len(x) > 10 else np.nan, include_groups=False).dropna()
        def ls(x):
            q = x[sig].rank(pct=True) * sign
            top, bot = x[q >= q.quantile(0.8)], x[q <= q.quantile(0.2)]
            return top.xret.mean() - bot.xret.mean() - 0.002
        sp = g.groupby("d").apply(ls, include_groups=False).dropna()
        for lab, part in (("all", sp.index), ("first half", sp.index[: len(sp) // 2]), ("second half", sp.index[len(sp) // 2:])):
            s_ = sp.loc[part]; ic_ = ic.reindex(part).dropna()
            out.append({"signal": sig, "period": lab, "months": len(s_), "IC": ic_.mean() * sign, "IC_t": ic_.mean() / ic_.std() * math.sqrt(len(ic_)) * sign,
                        "top-bottom %/mo": s_.mean() * 100, "t": s_.mean() / s_.std() * math.sqrt(len(s_)), "hit": (s_ > 0).mean() * 100})
    pd.set_option("display.width", 200)
    print(pd.DataFrame(out).round(3).to_string(index=False))


if __name__ == "__main__":
    {"fetch": fetch, "analyze": analyze}[sys.argv[1]]()
