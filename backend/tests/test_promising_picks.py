import pandas as pd

from signals.promising_picks import score
from signals.statistical_validation import evidence_tier


def test_evidence_tier_bands():
    assert evidence_tier(3.1, 0.4) == "proven"
    assert evidence_tier(2.2, 0.5) == "promising"
    assert evidence_tier(1.9, 0.5) == "fail"
    assert evidence_tier(2.5, -0.1) == "fail"
    assert evidence_tier(None, 0.5) == "fail"


def test_score_holds_each_list_until_the_next():
    idx = pd.bdate_range("2026-01-02", periods=6)
    closes = pd.DataFrame({"AAA": [10, 11, 12, 12, 12, 12], "BBB": [20, 20, 20, 22, 22, 22],
                           "SPY": [100, 101, 102, 103, 104, 105]}, index=idx, dtype=float)
    snaps = [
        {"as_of": str(idx[0].date()), "picks": [{"ticker": "AAA", "close": 10.0}], "spy_close": 100.0},
        {"as_of": str(idx[2].date()), "picks": [{"ticker": "BBB", "close": 20.0}], "spy_close": 102.0, "trend_ok": False},
    ]
    a, b = score(snaps, closes)
    assert a["status"] == "complete" and a["return_pct"] == 20.0 and a["spy_pct"] == 2.0 and a["excess_pct"] == 18.0
    assert b["status"] == "open" and b["return_pct"] == 10.0 and b["sessions"] == 3
    assert a["trend_ok"] and a["gated_return_pct"] == 20.0
    assert not b["trend_ok"] and b["gated_return_pct"] == 0.0
