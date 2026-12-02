""""Business signs" tag (display only, never a gate).

Four signs from the 2009-25 research (docs/research/findings/2026-12-02-business-signs-and-sectors.md):
  earnings_beat   SUE >= 1.1 (latest quarter EPS minus same quarter last year, / std of the prior 8 changes;
                  1.1 = the S&P 500 top-20% cutoff in the test)
  gap_up          stock beat SPY on the highest-volume day in the 50 days before the latest 10-Q/10-K filing
  revenue_accel   YoY revenue growth positive and rising two quarters running
  strength        12-1 month return >= 29% (median S&P 500 top-20% cutoff in the test)
Facts count only if filed <= today, and only when the latest filing is <= 95 days old.
"""
from __future__ import annotations

import json
import logging
import os
import time
from datetime import date
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

logger = logging.getLogger(__name__)

SUE_MIN = 1.1
MOM_MIN = 0.29
FRESH_DAYS = 95
MEASURED = {
    "all4_winner_pct": 9.7, "base_winner_pct": 5.1, "all4_beat_spy_pct": 53.0,
    "all4_vs_spy_pts_yr": 6.7, "t": 2.2, "recent_t": 0.8, "passes_bar": False,
    "period": "2009-25, S&P 500, 12-month holds after costs",
}
_CACHE: dict[str, tuple[float, dict]] = {}
_TTL = 12 * 3600


def _cache_dir() -> Path:
    env = os.getenv("EDGAR_CACHE")
    if env:
        p = Path(os.path.expanduser(env))
    else:
        from config_loader import get_data_root

        p = get_data_root() / "edgar_cache"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _yoy(q: pd.DataFrame) -> pd.DataFrame:
    q = q.sort_values("end").reset_index(drop=True)
    prev = q.shift(4)
    ok = (q.end - prev.end).dt.days.between(340, 390)
    q["yoy_diff"] = np.where(ok, q.val - prev.val, np.nan)
    q["yoy_g"] = np.where(ok & (prev.val > 0), q.val / prev.val - 1, np.nan)
    return q


def _naive(s: pd.Series | None) -> pd.Series | None:
    if s is None or s.empty:
        return None
    s = s.copy()
    idx = pd.DatetimeIndex(s.index)
    s.index = (idx.tz_localize(None) if idx.tz is not None else idx).normalize()
    return s[~s.index.duplicated(keep="last")].sort_index()


def signs_from(parsed: dict, close: pd.Series, volume: pd.Series | None, spy: pd.Series, as_of: Any) -> dict:
    d = pd.Timestamp(as_of).normalize()
    close, volume, spy = _naive(close), _naive(volume), _naive(spy)
    out: dict[str, Any] = {"signs": {}, "values": {}, "fresh": False, "latest_filing": None}
    eps = parsed.get("eps")
    if eps is None or eps.empty or close is None or spy is None:
        return out
    eps = _yoy(eps)
    k = eps[eps.filed <= d]
    if len(k) < 10:
        return out
    filed = pd.Timestamp(k.filed.max())
    out["latest_filing"] = str(filed.date())
    out["fresh"] = (d - filed).days <= FRESH_DAYS
    diffs = k.yoy_diff.dropna()
    sue = None
    if len(diffs) >= 7 and np.isfinite(k.yoy_diff.iloc[-1]):
        sd = diffs.iloc[-9:-1].std()
        if sd and sd > 0:
            sue = float(k.yoy_diff.iloc[-1] / sd)
    gap = None
    if volume is not None:
        vr = (volume / volume.rolling(20).median().shift(1)).loc[filed - pd.Timedelta(days=50):filed].dropna()
        if len(vr):
            day = vr.idxmax()
            r, rs = close.pct_change(), spy.pct_change()
            if day in r.index and day in rs.index and np.isfinite(r[day]) and np.isfinite(rs[day]):
                gap = float(r[day] - rs[day])
                out["values"]["gap_day"] = str(day.date())
    rev_accel, rev_g = False, None
    rev = parsed.get("revenue")
    if rev is not None and not rev.empty:
        rk = _yoy(rev)
        rk = rk[rk.filed <= d].yoy_g.dropna()
        if len(rk) >= 3:
            rev_g = [float(x) for x in rk.iloc[-3:]]
            rev_accel = bool(rk.iloc[-1] > rk.iloc[-2] > rk.iloc[-3] and rk.iloc[-1] > 0)
    c = close.loc[:d]
    mom = float(c.iloc[-22] / c.iloc[-253] - 1) if len(c) >= 253 and c.iloc[-253] > 0 else None
    fresh = out["fresh"]
    out["signs"] = {
        "earnings_beat": bool(fresh and sue is not None and sue >= SUE_MIN),
        "gap_up": bool(fresh and gap is not None and gap > 0),
        "revenue_accel": bool(fresh and rev_accel),
        "strength": bool(mom is not None and mom >= MOM_MIN),
    }
    out["values"].update({
        "sue": None if sue is None else round(sue, 2),
        "gap_vs_spy_pct": None if gap is None else round(100 * gap, 2),
        "revenue_yoy_pct_last3": None if rev_g is None else [round(100 * x, 1) for x in rev_g],
        "mom_12_1_pct": None if mom is None else round(100 * mom, 1),
    })
    return out


def compute(ticker: str, as_of: Any = None) -> dict:
    t = ticker.upper().strip()
    hit = _CACHE.get(t)
    if hit and time.time() - hit[0] < _TTL:
        return hit[1]
    res: dict[str, Any] = {"ticker": t, "available": False, "measured": MEASURED}
    try:
        from signals.alpha.fundamental_factors import fetch_companyfacts, load_cik_map, parse_companyfacts
        from signals.fetcher import fetch_ohlcv, fetch_ohlcv_with_volume

        from signals.edgar_insider import USER_AGENT

        ua = os.getenv("SEC_USER_AGENT") or USER_AGENT
        cd = _cache_dir()
        cik = load_cik_map(cd, ua).get(t)
        facts = fetch_companyfacts(cik, cd, ua) if cik else None
        if not facts:
            res["reason"] = "no SEC filings (ETF, fund or non-US filer)"
        else:
            close, vol = fetch_ohlcv_with_volume(t, "2y")
            spy = fetch_ohlcv("SPY", "2y")
            s = signs_from(parse_companyfacts(facts), close, vol, spy, as_of or date.today())
            res.update(s)
            res["available"] = bool(s["signs"])
            res["count"] = sum(s["signs"].values())
            res["all4"] = res["count"] == 4
            if not res["available"]:
                res["reason"] = "not enough quarterly history"
    except Exception as e:
        logger.warning("[business_signs] %s: %s", t, e)
        res["reason"] = "unavailable"
    if res.get("reason") != "unavailable":
        _CACHE[t] = (time.time(), res)
    return res


def log_nightly(tickers: list[str], date_str: str) -> int:
    """Append one row per ticker for forward tracking of the 4/4 tag."""
    from config_loader import get_data_root

    p = get_data_root() / "business_signs" / "log.jsonl"
    p.parent.mkdir(parents=True, exist_ok=True)
    n = 0
    with p.open("a") as f:
        for t in tickers:
            r = compute(t)
            if not r.get("available"):
                continue
            f.write(json.dumps({"date": date_str, "ticker": r["ticker"], "count": r["count"], "all4": r["all4"],
                                "signs": r["signs"], "values": r.get("values")}) + "\n")
            n += 1
    return n
