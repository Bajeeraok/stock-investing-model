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
