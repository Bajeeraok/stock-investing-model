import numpy as np

from signals.outlook import build_outlook


def _walk(n, drift, seed=0):
    rng = np.random.default_rng(seed)
    return 100 * np.exp(np.cumsum(rng.normal(drift, 0.015, n)))


def test_short_history_unavailable():
    assert build_outlook(_walk(100, 0.0))["available"] is False


def test_ranges_ordered_and_prices_positive():
    o = build_outlook(_walk(2500, 0.0, seed=2) * 1.0)
    assert o["available"] and [h["days"] for h in o["horizons"]] == [5, 21, 63, 126, 252]
    for h in o["horizons"]:
        assert 0 < h["bad_case"] <= h["range_low"] <= h["target"] <= h["range_high"]


def test_own_past_trend_is_not_projected_forward():
    up = build_outlook(_walk(2500, 0.003))["horizons"][-1]
    down = build_outlook(_walk(2500, -0.003, seed=1))["horizons"][-1]
    assert abs(up["median_pct"] - down["median_pct"]) < 8
    assert -5 < up["median_pct"] < 20


def test_high_volatility_bad_case_stays_positive():
    rng = np.random.default_rng(3)
    c = 100 * np.exp(np.cumsum(rng.normal(0.003, 0.05, 2500)))
    assert all(h["bad_case"] > 0 for h in build_outlook(c)["horizons"])
