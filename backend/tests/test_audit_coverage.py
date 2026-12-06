from signals.ticker_consistency_audit import (
    audit_best_setups, audit_served_copy, error_alert_text, mark_repeats, rule_list_vs_detail_score, _Collector,
)


def _locked(t="AMZN", **kw):
    return {"ticker": t, "investor_summary": {"retail_action": {"entry_mode": "hard_lock"}}, **kw}


def test_score_and_go_ready_vs_lock():
    c = _Collector("AMZN")
    rule_list_vs_detail_score(_locked(score=11.0), c, {"score": 22.3, "readiness_tier": "go_ready"})
    assert {f["rule"] for f in c.findings} == {"list_vs_detail_score", "go_ready_while_locked"}
    c = _Collector("AMZN")
    rule_list_vs_detail_score(_locked(score=22.0), c, {"score": 22.3, "readiness_tier": "warming"})
    assert c.findings == []


def test_best_setup_pick_must_be_enterable():
    rep = {"modes": {"swing": {"picks": [{"ticker": "AMZN"}, {"ticker": "CSCO"}]}}}
    details = [_locked("AMZN"), {"ticker": "CSCO", "investor_summary": {"retail_action": {"entry_mode": "full_go"}}}]
    out = audit_best_setups(rep, details)
    assert [f["ticker"] for f in out] == ["AMZN"] and out[0]["severity"] == "error"


def test_served_copy_only_when_stale_and_new():
    served = {"ticker": "X", "error": "boom", "served_stale": True}
    assert audit_served_copy({**served, "served_stale": False}, [], None) == []
    out = audit_served_copy(served, [], None)
    assert out and out[0]["rule"] == "served_copy_detail_error"
    assert audit_served_copy(served, [{"rule": "detail_error"}], None) == []


def test_repeats_counted_and_escalated():
    prev = {"findings": [{"ticker": "SOFI", "rule": "fair_value_jump", "nights": 2}]}
    f = [{"ticker": "SOFI", "rule": "fair_value_jump", "severity": "error", "message": ""},
         {"ticker": "WFC", "rule": "x", "severity": "error", "message": ""}]
    mark_repeats(f, prev)
    assert [x["nights"] for x in f] == [3, 1]
    title, msg = error_alert_text({"findings": f})
    assert "1 unfixed from earlier nights (longest 3 nights)" in msg
