"""Out-of-sample check of the display-only outlook card: did its odds, ranges and bad cases hold?

Every 21 sessions from 2010 on, rebuild each tracked ticker's outlook from only the prior 10 years
of closes (what the live card would have shown that day), then compare with what happened.
Research only; writes data/research/outlook_calibration.json.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from config_loader import get_data_root, get_eod_signal_universe, load_config  # noqa: E402
from signals.outlook import build_outlook  # noqa: E402

LOOKBACK = 2520
STEP = 21
START = pd.Timestamp("2010-01-01")
BUCKETS = ((0, 40), (40, 50), (50, 58), (58, 65), (65, 75), (75, 101))


def _closes(tickers: list[str]) -> dict[str, pd.Series]:
    import yfinance as yf

    df = yf.download(tickers, start="2000-01-01", auto_adjust=True, progress=False, group_by="ticker", threads=True)
    out = {}
    for t in tickers:
        try:
            s = df[t]["Close"].dropna()
        except KeyError:
            continue
        if len(s) > 400:
            out[t] = s
    return out


def _score(rows: list[dict]) -> dict | None:
    if not rows:
        return None
    p = np.array([r["up_pct"] for r in rows]) / 100.0
    y = np.array([r["up"] for r in rows], dtype=float)
    base = float(y.mean())
    brier = float(np.mean((p - y) ** 2))
    brier_base = base * (1 - base)
    buckets = []
    for lo, hi in BUCKETS:
        m = (p * 100 >= lo) & (p * 100 < hi)
        if m.sum():
            buckets.append({"range": f"{lo}–{min(hi, 100)}%", "n": int(m.sum()),
                            "said_pct": round(float(p[m].mean() * 100), 1),
                            "happened_pct": round(float(y[m].mean() * 100), 1)})
    ret = np.array([r["ret"] for r in rows])
    return {
        "n": len(rows),
        "said_pct": round(float(p.mean() * 100), 1),
        "happened_pct": round(base * 100, 1),
        "skill_pct": round(100 * (1 - brier / brier_base), 1) if brier_base > 0 else None,
        "in_range_pct": round(100 * float(np.mean([r["in_range"] for r in rows])), 1),
        "below_bad_pct": round(100 * float(np.mean([r["below_bad"] for r in rows])), 1),
        "typical_pct": round(float(np.mean([r["median_pct"] for r in rows])), 2),
        "actual_median_pct": round(float(np.median(ret) * 100), 2),
        "buckets": buckets,
    }


def main() -> None:
    cfg = load_config()
    tickers = sorted({t for t in get_eod_signal_universe(cfg) if not t.endswith("-USD")})
    closes = _closes(tickers)
    rows: list[dict] = []
    for t, s in closes.items():
        c = s.to_numpy(float)
        idx = s.index
        first = max(260, int(np.searchsorted(idx, START)))
        for i in range(first, len(c) - 5, STEP):
            ol = build_outlook(c[max(0, i + 1 - LOOKBACK): i + 1])
            if not ol.get("available"):
                continue
            for h in ol["horizons"]:
                j = i + h["days"]
                if j >= len(c):
                    continue
                r = c[j] / c[i] - 1
                px = c[i]
                rows.append({
                    "ticker": t, "date": idx[i].date().isoformat(), "label": h["label"], "basis": h["basis"],
                    "up_pct": h["up_pct"], "up": bool(r > 0), "ret": float(r), "median_pct": h["median_pct"],
                    "in_range": bool(h["range_low"] <= px * (1 + r) <= h["range_high"]),
                    "below_bad": bool(px * (1 + r) < h["bad_case"]),
                })
    df = pd.DataFrame(rows)
    out: dict = {"tickers": len(closes), "step_sessions": STEP, "lookback_sessions": LOOKBACK, "horizons": {}}
    for label, g in df.groupby("label", sort=False):
        recs = g.to_dict("records")
        out["horizons"][label] = {
            "all": _score(recs),
            "by_basis": {b: _score(x.to_dict("records")) for b, x in g.groupby("basis")},
            "2010_2019": _score([r for r in recs if r["date"] < "2020-01-01"]),
            "2020_on": _score([r for r in recs if r["date"] >= "2020-01-01"]),
        }
    path = get_data_root() / "research" / "outlook_calibration.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(out, indent=1))
    for label, v in out["horizons"].items():
        a = v["all"]
        print(label, {k: a[k] for k in a if k != "buckets"})
        for b in a["buckets"]:
            print("    ", b)
        for k in ("2010_2019", "2020_on"):
            x = v[k]
            if x:
                print("   ", k, {kk: x[kk] for kk in ("n", "said_pct", "happened_pct", "skill_pct", "in_range_pct", "below_bad_pct")})
        for b, x in v["by_basis"].items():
            print("   ", b, {kk: x[kk] for kk in ("n", "said_pct", "happened_pct", "skill_pct", "in_range_pct")})


if __name__ == "__main__":
    main()
