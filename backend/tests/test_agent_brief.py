from signals.agent_brief import build_brief, compact_state, diff_states


def _row(t, **kw):
    base = {"ticker": t, "entry_mode": "hard_lock", "readiness_tier": "watch", "medium_suggestion": "HOLD",
            "long_suggestion": "HOLD", "composite_buy": 40, "price": 100.0, "swing_stop": 90.0,
            "earnings_days_until": 20, "ohlcv_last_date": "2026-12-04"}
    base.update(kw)
    return base


def test_diff_flags_unlock_stop_earnings_and_stance():
    prev = compact_state([_row("AMZN"), _row("META"), _row("TXN"), _row("KO")])
    curr = compact_state([
        _row("AMZN", entry_mode="staged"),
        _row("META", price=92.0),
        _row("TXN", earnings_days_until=3),
        _row("KO", medium_suggestion="CONSIDER TRIM"),
    ])
    items = diff_states(prev, curr, {"AMZN", "META", "TXN", "KO"}, {"META", "KO"})
    kinds = {(i["ticker"], i["kind"]) for i in items}
    assert ("AMZN", "unlock") in kinds
    assert ("META", "near_stop") in kinds
    assert ("TXN", "earnings") in kinds
    assert ("KO", "stance") in kinds
    assert items[0]["held"]


def test_no_repeat_alerts_when_nothing_changed():
    s = compact_state([_row("AMZN", price=92.0, earnings_days_until=3)])
    assert diff_states(s, s, {"AMZN"}, {"AMZN"}) == []


def test_unwatched_tickers_ignored():
    prev = compact_state([_row("NVDA")])
    curr = compact_state([_row("NVDA", entry_mode="staged")])
    assert diff_states(prev, curr, {"AMZN"}, set()) == []


def test_build_brief_compares_with_previous_date(tmp_path, monkeypatch):
    import signals.agent_brief as ab

    monkeypatch.setattr(ab, "_watch_sets", lambda cfg: ({"AMZN"}, set()))
    first = build_brief({}, rows=[_row("AMZN", ohlcv_last_date="2026-12-03")], data_root=tmp_path)
    assert first["prev_as_of"] is None and first["items"] == []
    second = build_brief({}, rows=[_row("AMZN", entry_mode="staged")], data_root=tmp_path)
    assert second["prev_as_of"] == "2026-12-03"
    assert [i["kind"] for i in second["items"]] == ["unlock"]
