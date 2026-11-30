from signals.storm_tracker import build, spells


def test_spells_end_after_five_closes_above():
    b = [False] * 3 + [True] * 6 + [False, True] + [False] * 6 + [True] * 4
    sp = spells(b)
    assert sp[0] == (3, 10) and sp[-1] == (17, 20)


def test_build_reports_open_spell_against_past():
    import math
    close = [100 * math.exp(0.001 * i + 0.08 * math.sin(i / 15)) for i in range(800)]
    dates = [f"d{i}" for i in range(800)]
    r = build(close, dates, [20.0] * 800, [21.0] * 800)
    assert r["past"]["n"] > 5 and 0 <= r["past"]["over_by_pct"][20] <= 100
    assert len(r["recent_spells"]) <= 12
    if r.get("spell"):
        assert r["spell"]["days"] >= 1 and 0 <= r["spell"]["past_ended_by_now_pct"] <= 100


def test_open_spell_counts_below_days_and_unbroken_run():
    import math
    base = [100 * math.exp(0.001 * i + 0.08 * math.sin(i / 15)) for i in range(800)]
    close = base + [base[-1] * 0.5] * 5 + [base[-1] * 2] * 3 + [base[-1] * 0.4] * 4
    dates = [f"d{i}" for i in range(len(close))]
    sp = build(close, dates, [20.0] * len(close), [21.0] * len(close))["spell"]
    assert sp["days"] >= 12 and sp["below_days"] == sp["days"] - 3
    assert sp["continuous_since"] == "d808" and sp["continuous_days"] == 4


def test_fear_score_reports_past_year_and_long_run():
    import numpy as np
    import pandas as pd
    from signals.storm_tracker import fear_score
    idx = pd.bdate_range("2010-01-01", periods=1500)
    rng = np.random.default_rng(0)
    d = pd.DataFrame({k: 100 * np.exp(np.cumsum(rng.normal(0, 0.01, len(idx)))) for k in ("SPY", "HYG", "IEF", "TLT")}, index=idx)
    d["^VIX"] = 20 + rng.normal(0, 2, len(idx))
    d["^VIX3M"] = 21 + rng.normal(0, 1, len(idx))
    f = fear_score(d)
    assert 0 <= f["score"] <= 100 and 0 <= f["long_score"] <= 100
    assert f["long_since"] < "2011-01-01" and set(f["long_parts"]) == set(f["parts"])
