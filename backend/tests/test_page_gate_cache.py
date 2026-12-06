from signals import page_gate_cache as pgc


def _data():
    return {"AMZN": {"passed": 3, "total": 4, "mode": "hard_lock", "price": 254.5, "date": "2026-12-06"}}


def test_lookup_fresh_and_close_price():
    e = pgc.lookup("amzn", 253.97, as_of_date="2026-12-04T15:22:48-05:00", today="2026-12-06", data=_data())
    assert e and e["passed"] == 3


def test_lookup_rejects_older_than_list_far_price_or_stale():
    d = _data()
    assert pgc.lookup("AMZN", 254, as_of_date="2026-12-07", today="2026-12-07", data=d) is None
    assert pgc.lookup("AMZN", 270, as_of_date="2026-12-04", today="2026-12-06", data=d) is None
    assert pgc.lookup("AMZN", 254, as_of_date="2026-12-04", today="2026-12-20", data=d) is None
    assert pgc.lookup("MSFT", 254, data=d) is None


def test_apply_page_gates_overrides_list_row(monkeypatch):
    from api.routers import dashboard

    monkeypatch.setattr(pgc, "load", _data)
    monkeypatch.setattr(pgc, "lookup", lambda t, p, as_of_date=None, data=None: data.get(t))
    out = dashboard._apply_page_gates({"as_of": "2026-12-04", "rows": [
        {"ticker": "AMZN", "close": 253.97, "gates_passed": 4, "gates_total": 4, "entry_mode": "hard_lock"},
        {"ticker": "NVDA", "close": 180, "gates_passed": 2, "gates_total": 4, "entry_mode": "hard_lock"}]})
    assert out["rows"][0]["gates_passed"] == 3 and out["rows"][0]["gates_source"] == "ticker_page"
    assert out["rows"][1]["gates_passed"] == 2
