"""Display-only multi-horizon outlook: what this ticker's own past did from setups like today's.

Each period gives a lean, a typical price, a 50%-odds range, odds of finishing higher, and a reason.
Never feeds BUY/SELL.
"""
from __future__ import annotations

import time
from typing import Any

import numpy as np

from signals.level_touch_odds import SIMILAR_MIN_N, _sma, similar_setup_mask

HORIZONS = (("1 week", 5), ("1 month", 21), ("3 months", 63), ("6 months", 126), ("1 year", 252))
MIN_INDEPENDENT = 10
# One stock's past trend doesn't reliably repeat, so its own average drift is swapped for a
# broad-market one (~8%/yr); its own swings and the setup effect are kept.
MARKET_DRIFT_YR = 0.08
_CACHE: dict[str, tuple[float, dict]] = {}
_TTL = 6 * 3600


def _lean(p_up: float) -> str:
    if p_up >= 58:
        return "Leans up"
    if p_up <= 42:
        return "Leans down"
    return "Even odds"


def _state(closes: np.ndarray) -> tuple[list[str], dict[str, Any]]:
    px = closes[-1]
    facts: dict[str, Any] = {}
    parts: list[str] = []
    ma50, ma200 = _sma(closes, 50)[-1], _sma(closes, 200)[-1]
    if np.isfinite(ma200):
        facts["vs_ma200_pct"] = round((px / ma200 - 1) * 100, 1)
        parts.append(f"{'above' if px > ma200 else 'below'} its 200-day average ({facts['vs_ma200_pct']:+.1f}%)")
    if np.isfinite(ma50):
        facts["vs_ma50_pct"] = round((px / ma50 - 1) * 100, 1)
    hi = float(np.max(closes[-252:]))
    facts["from_high_pct"] = round((px / hi - 1) * 100, 1)
    if facts["from_high_pct"] <= -5:
        parts.append(f"{abs(facts['from_high_pct']):.0f}% below its 1-year high")
    else:
        parts.append("near its 1-year high")
    r = np.diff(np.log(closes))
    if len(r) >= 300:
        now = float(np.std(r[-60:]))
        roll = np.array([np.std(r[i - 60:i]) for i in range(60, len(r), 20)])
        norm = float(np.median(roll))
        if norm > 0:
            facts["vol_vs_normal"] = round(now / norm, 2)
            if now / norm >= 1.3:
                parts.append(f"swinging {now / norm:.1f}× its normal amount")
            elif now / norm <= 0.75:
                parts.append("unusually calm")
    return parts, facts


def build_outlook(closes: np.ndarray) -> dict[str, Any]:
    closes = np.asarray(closes, dtype=float)
    closes = closes[np.isfinite(closes) & (closes > 0)]
    if len(closes) < 260:
        return {"available": False, "reason": "needs about a year of price history"}
    px = float(closes[-1])
    sim = similar_setup_mask(closes)
    state, facts = _state(closes)
    out = []
    for label, h in HORIZONS:
        n = len(closes) - h
        if n < 120:
            continue
        lr = np.log(closes[h:h + n] / closes[:n])
        fwd = np.exp(lr - float(np.mean(lr)) + np.log1p(MARKET_DRIFT_YR) * h / 252.0) - 1.0
        basis = "all days"
        if sim is not None:
            sel = np.asarray(sim[0][:n], dtype=bool)
            if int(sel.sum()) >= SIMILAR_MIN_N and int(sel.sum()) / h >= MIN_INDEPENDENT:
                fwd, basis = fwd[sel], "similar setups"
        p_up = float((fwd > 0).mean() * 100)
        q10, q25, q50, q75 = (float(np.quantile(fwd, q)) for q in (0.10, 0.25, 0.5, 0.75))
        indep = int(len(fwd) / h)
        out.append({
            "label": label,
            "days": h,
            "lean": _lean(p_up),
            "up_pct": round(p_up),
            "median_pct": round(q50 * 100, 1),
            "target": round(px * (1 + q50), 2),
            "range_low": round(px * (1 + q25), 2),
            "range_high": round(px * (1 + q75), 2),
            "bad_case": round(px * (1 + q10), 2),
            "bad_case_pct": round(q10 * 100, 1),
            "basis": basis,
            "n": int(len(fwd)),
            "independent_n": indep,
            "thin": indep < MIN_INDEPENDENT,
        })
    if not out:
        return {"available": False, "reason": "not enough price history"}
    setup = None
    if sim is not None:
        s = sim[1]
        setup = f"{s['stretch_vs_ma50_pct']:+.1f}% vs the 50-day average, {'above' if s['above_ma200'] else 'below'} the 200-day"
    return {
        "available": True,
        "price": round(px, 2),
        "history_years": round(len(closes) / 252.0, 1),
        "reason": "Now " + ", ".join(state) + "." if state else "",
        "setup": setup,
        "facts": facts,
        "horizons": out,
    }


def compute(ticker: str) -> dict[str, Any]:
    t = ticker.upper().strip()
    hit = _CACHE.get(t)
    if hit and time.time() - hit[0] < _TTL:
        return hit[1]
    from signals.fetcher import fetch_ohlcv_dataframe

    df = fetch_ohlcv_dataframe(t, "10y")
    if df is None:
        res = {"ticker": t, "available": False, "reason": "needs about a year of price history"}
    else:
        cols = {str(c).lower(): c for c in df.columns}
        res = {"ticker": t, **build_outlook(np.asarray(df[cols["close"]], dtype=float))}
    _CACHE[t] = (time.time(), res)
    return res
