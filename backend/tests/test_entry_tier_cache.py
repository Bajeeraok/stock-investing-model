from signals import entry_tier_cache as etc
from signals.retail_action_payload import enrich_dashboard_signal_row


def test_lookup_fresh_and_close_price():
    data = {"ABC": {"tranche": 0, "price": 100.0, "date": "2026-12-01"}}
    assert etc.lookup("abc", 102.0, "2026-12-02", data) == 0
    assert etc.lookup("ABC", 104.0, "2026-12-02", data) is None
    assert etc.lookup("ABC", 100.0, "2026-12-08", data) is None
    assert etc.lookup("XYZ", 100.0, "2026-12-02", data) is None


def _row():
    return {"ticker": "ABC", "close": 100.0, "ma200": 90.0, "lt_fair_value_mid": 121.0,
            "lt_band": {"low": 90.0, "high": 130.0}}


def _val_gate(row):
    out = enrich_dashboard_signal_row(row, regime_bull_pct=60.0)
    return next(g for g in out["retail_status"]["gates"] if g["id"] == "valuation")


def test_list_uses_page_tranche(monkeypatch):
    monkeypatch.setattr(etc, "_load", lambda: {})
    guessed = _val_gate(_row())
    monkeypatch.setattr(etc, "_load", lambda: {"ABC": {"tranche": 0, "price": 100.0,
                                                       "date": __import__("datetime").date.today().isoformat()}})
    page = _val_gate(_row())
    assert "T2" in guessed["detail"] and "T1" in page["detail"]
