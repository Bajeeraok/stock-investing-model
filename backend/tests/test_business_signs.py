import numpy as np
import pandas as pd

from signals.business_signs import signs_from


def _q(vals, start="2022-03-31"):
    ends = pd.date_range(start, periods=len(vals), freq="QE")
    return pd.DataFrame({"end": ends, "val": vals, "filed": ends + pd.Timedelta(days=30)})


def test_all_four_signs():
    eps = _q([1.0, 1.1, 0.9, 1.0, 1.05, 1.1, 0.95, 1.02, 1.1, 1.12, 1.0, 1.05, 2.0])
    rev = _q([100, 100, 100, 100, 101, 101, 101, 101, 103, 104, 106, 110, 120])
    idx = pd.bdate_range("2023-01-02", "2025-06-30")
    close = pd.Series(np.geomspace(30, 100, len(idx)), idx)
    vol = pd.Series(1e6, idx)
    filed = eps.filed.iloc[-1]
    day = idx[idx <= filed][-10]
    vol[day] = 5e6
    close[day:] *= 1.05
    spy = pd.Series(400.0, idx)
    out = signs_from({"eps": eps, "revenue": rev}, close, vol, spy, filed + pd.Timedelta(days=5))
    assert out["fresh"]
    assert out["signs"] == {"earnings_beat": True, "gap_up": True, "revenue_accel": True, "strength": True}


def test_stale_filing_turns_off_business_signs():
    eps = _q([1.0] * 12 + [2.0])
    idx = pd.bdate_range("2023-01-02", "2026-06-30")
    close = pd.Series(100.0, idx)
    out = signs_from({"eps": eps}, close, None, close, eps.filed.iloc[-1] + pd.Timedelta(days=200))
    assert not out["fresh"] and not out["signs"]["earnings_beat"]
