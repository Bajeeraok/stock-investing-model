import pandas as pd

from signals.forward_tracking_metrics import build_error_summary, build_prob_calibration
from signals.level_touch_odds import compact_level_odds, score_level_odds


def _rec(ret, target=110.0, stop=95.0, fwd=None, prob=None):
    return {
        "forward_status": "complete",
        "actual_return_pct": ret,
        "close_at_signal": 100.0,
        "st_target_at_signal": target,
        "st_stop_at_signal": stop,
        "close_at_forward": fwd if fwd is not None else 100.0 * (1 + ret / 100),
        "hit_st_target": ret >= 10,
        "hit_st_stop": ret <= -5,
        "ml_short_prob": prob,
        "ticker": "AAA",
    }


def test_error_summary_bias_and_range():
    s = build_error_summary([_rec(2.0), _rec(-6.0), _rec(12.0)])
    assert s["n"] == 3
    assert s["avg_expected_pct"] == 10.0
    assert s["mae_pp"] == round((8 + 16 + 2) / 3, 2)
    assert s["bias_pp"] == round((-8 - 16 + 2) / 3, 2)
    assert s["within_range_pct"] == round(100 / 3, 1)


def test_prob_calibration_scores_exact_threshold_not_any_gain():
    from signals.ml_models import get_target_gain

    g = get_target_gain("AAA", "short") * 100.0
    rows = [_rec(g + 1, prob=0.65), _rec(1.0, prob=65), _rec(g, prob=0.3), _rec(-1.0, prob=0.3)]
    c = build_prob_calibration(rows)
    assert c["n"] == 4 and c["rose_pct"] == 75.0
    b = {x["range"]: x for x in c["buckets"]}
    assert b["60–70%"]["actual_hit_pct"] == 50.0  # +1% rose but missed the +N% question
    assert b["0–40%"]["actual_hit_pct"] == 50.0
    assert c["verdict"] == "unproven"


def test_level_odds_log_and_score():
    closes = [100 + (i % 10) for i in range(400)]
    df = pd.DataFrame({"close": closes, "low": [c - 3 for c in closes]})
    lo = compact_level_odds(df, 100.0)
    assert lo and lo["levels"][0]["drop_pct"] == 2.0 and "w20" in lo["levels"][0]
    dates = [f"d{i:02d}" for i in range(30)]
    rows = {d: {"AAA": {"close": 100.0, "low": 99.0}} for d in dates}
    rows["d00"]["AAA"]["level_odds"] = {"levels": [{"price": 98.0, "w20": {"p": 70}, "w63": {"p": 90}}]}
    rows["d05"]["AAA"]["low"] = 97.5
    rows["d01"]["AAA"]["level_odds"] = {"levels": [{"price": 90.0, "w20": {"p": 40}}]}
    rows["d20"]["AAA"]["level_odds"] = {"levels": [{"price": 98.0, "w20": {"p": 70}}]}
    out = score_level_odds(dates, rows)
    # d00 touched, d01 missed; d00's 63d window and d20's 20d window haven't finished — even touched ones wait.
    assert out["pooled"]["20"]["n"] == 2 and out["pooled"]["20"]["actual_hit_pct"] == 50.0
    assert "63" not in out["pooled"]
    assert out["pending"] == 2


def test_error_summary_hold_share_and_sized_stop():
    a = {**_rec(-4.0), "our_signal": "HOLD", "sigma20_pct": 5.0, "max_gain_pct": 6.0, "max_drawdown_pct": -4.0}
    b = {**_rec(2.0), "our_signal": "BUY", "sigma20_pct": 5.0, "max_gain_pct": 2.0, "max_drawdown_pct": -7.0}
    s = build_error_summary([a, b, _rec(1.0)])
    assert s["hold_share_pct"] == round(100 / 3, 1)
    assert s["sized_n"] == 2 and s["avg_sigma20_pct"] == 5.0
    assert s["sized_stop_hit_pct"] == 50.0 and s["sized_target_hit_pct"] == 50.0
