from api.ticker_detail import cap_buy_verdicts_when_locked


def _out(mode, ov="BUY", lv="BUY"):
    return {"retail_action": {"entry_mode": mode}, "overall_verdict": ov,
            "horizons": {"short": {"verdict": "WAIT"}, "medium": {"verdict": "WATCH"}, "long": {"verdict": lv}}}


def test_locked_buy_becomes_watch():
    o = _out("hard_lock")
    cap_buy_verdicts_when_locked(o)
    assert o["overall_verdict"] == "WATCH" and o["model_overall_verdict"] == "BUY"
    assert o["horizons"]["long"]["verdict"] == "WATCH" and o["horizons"]["long"]["model_verdict"] == "BUY"
    assert o["horizons"]["short"]["verdict"] == "WAIT"


def test_unlocked_or_missing_mode_unchanged():
    for mode in ("full_go", "starter_only", None):
        o = _out(mode, "STRONG BUY")
        cap_buy_verdicts_when_locked(o)
        assert o["overall_verdict"] == "STRONG BUY" and "model_overall_verdict" not in o


def test_no_retail_action_is_safe():
    o = {"overall_verdict": "BUY"}
    cap_buy_verdicts_when_locked(o)
    assert o["overall_verdict"] == "BUY"


def _locked_full():
    o = _out("hard_lock")
    o["retail_action"]["gates"] = [{"id": "valuation", "pass": True}, {"id": "regime", "pass": True},
                                   {"id": "momentum", "pass": False}, {"id": "ml", "pass": True}]
    o["horizons"]["short"]["entry_zone"] = {"low": 250.7, "high": 254.52}
    o["one_answer"] = {"verdict": "BUY", "action_today": "wait_for_pullback", "headline": "BUY: Above the zone. Buy part now"}
    o["trade_roadmap"] = {"display_verdict": "BUY"}
    o["investor_roadmap"] = {"action_today": "add"}
    return o


def test_locked_headline_and_roadmaps_become_watch():
    o = _locked_full()
    cap_buy_verdicts_when_locked(o)
    oa = o["one_answer"]
    assert oa["headline"] == "WATCH: entries locked until momentum clears. Buy zone once it does: $250.70–$254.52."
    assert oa["verdict"] == "WATCH" and oa["action_today"] == "hold" and oa["model_verdict"] == "BUY"
    assert o["trade_roadmap"]["display_verdict"] == "WATCH"
    assert o["investor_roadmap"]["action_today"] == "hold"


def test_unlocked_headline_unchanged():
    o = _locked_full()
    o["retail_action"]["entry_mode"] = "full_go"
    cap_buy_verdicts_when_locked(o)
    assert o["one_answer"]["headline"].startswith("BUY:")


def test_preflight_deploy_capped_when_locked():
    from api.ticker_detail import cap_preflight_when_locked

    o = _locked_full()
    pf = {"current_action": "ML/Pattern confirming. Deploy Stage 2 (additional 35%).", "position_size": "35%"}
    conf = {"pre_flight": pf}
    resp = {"investor_summary": o, "confidence": conf}
    cap_preflight_when_locked(resp)
    assert resp["confidence"]["pre_flight"]["current_action"].startswith("Stage 0 — wait. Entries locked until momentum clears")
    assert resp["confidence"]["pre_flight"]["position_size"] == "0%"
    assert pf["position_size"] == "35%"  # shared snapshot not mutated


def test_locked_roadmap_text_tiers_and_bottom_line_capped():
    from api.ticker_detail import apply_entry_lock_wording
    from signals.ticker_consistency_audit import audit_ticker_detail

    o = _locked_full()
    o["investor_roadmap"]["verdict"] = "BUY"
    o["trader_roadmap"] = {"verdict": "BUY", "action_today": "wait_for_pullback"}
    o["one_answer"]["bottom_line"] = "Bottom line: Short-term add OK (staged) in $250.70-$254.52"
    o["trade_roadmap"]["you_are_here"] = {"note": "Price is above all staged buy zones — trend intact. Buy part now if you want."}
    o["trade_roadmap"]["tldr"] = {"strategy": "Split entry: starter now, optional limits in core / MA200 zones"}
    o["horizons"]["long"]["entry_tiers"] = {"current_assessment": {"verdict": "BUY", "label": "Sufficient MOS (27.9%) vs fair value — entry justified"}}
    resp = {"ticker": "AMZN", "investor_summary": o, "confidence": {"pre_flight": {"current_action": "Deploy Stage 2", "position_size": "35%"}}}
    before = [f["rule"] for f in audit_ticker_detail(resp) if f["rule"] == "buy_text_while_locked"]
    assert before
    apply_entry_lock_wording(resp)
    apply_entry_lock_wording(resp)  # idempotent
    assert o["investor_roadmap"]["verdict"] == "WATCH" and o["investor_roadmap"]["model_verdict"] == "BUY"
    assert o["trader_roadmap"]["verdict"] == "WATCH" and o["trader_roadmap"]["action_today"] == "wait"
    assert o["one_answer"]["bottom_line"].startswith("Bottom line: no new entries until momentum clears.")
    assert "until momentum clears" in o["trade_roadmap"]["you_are_here"]["note"]
    assert o["trade_roadmap"]["tldr"]["strategy"].startswith("Split entry once momentum clears")
    ca = o["horizons"]["long"]["entry_tiers"]["current_assessment"]
    assert ca["verdict"] == "WATCH" and ca["label"].endswith("valuation OK; entry waits until momentum clears")
    assert not [f for f in audit_ticker_detail(resp) if f["rule"] == "buy_text_while_locked"]


def test_unlocked_text_untouched():
    from api.ticker_detail import apply_entry_lock_wording

    o = _locked_full()
    o["retail_action"]["entry_mode"] = "full_go"
    o["trade_roadmap"]["you_are_here"] = {"note": "Buy part now if you want the position."}
    apply_entry_lock_wording({"investor_summary": o})
    assert o["trade_roadmap"]["you_are_here"]["note"].startswith("Buy part now")
