from signals.forward_tracking_metrics import build_after_calls_table


def _r(sig, h, ret, ex, d="2026-10-01"):
    return {"our_signal": sig, "horizon_days": h, "forward_status": "complete",
            "actual_return_pct": ret, "excess_return_pct": ex, "as_of_date": d}


def test_groups_calls_and_horizons():
    rows = [_r("ADD", 20, 5.0, 2.0), _r("BUY", 20, -1.0, -3.0, "2026-09-01"), _r("HOLD", 20, 1.0, 0.5),
            _r("TRIM", 5, -2.0, -1.0), _r("ADD", 1, 9.0, 9.0)]
    t = build_after_calls_table(rows)
    b = t["by_call"]["buy"]["20"]
    assert b["n"] == 2 and b["avg_return_pct"] == 2.0 and b["rose_pct"] == 50.0
    assert b["avg_vs_spy_pct"] == -0.5 and b["beat_spy_pct"] == 50.0 and b["first_date"] == "2026-09-01"
    assert t["by_call"]["sell"]["5"]["n"] == 1
    assert "1" not in t["by_call"]["buy"]


def test_skips_incomplete():
    r = _r("ADD", 20, 5.0, 2.0); r["forward_status"] = "pending"
    assert build_after_calls_table([r])["by_call"] == {}
