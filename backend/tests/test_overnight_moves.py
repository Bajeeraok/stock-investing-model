from datetime import datetime
from zoneinfo import ZoneInfo

from signals.overnight_moves import build_overnight_items, in_overnight_window, session_id

ET = ZoneInfo("America/New_York")


def _t(y, m, d, h, mi=0):
    return datetime(y, m, d, h, mi, tzinfo=ET)


def test_window_sun_night_to_fri_morning():
    assert in_overnight_window(_t(2026, 12, 6, 21))        # Sun 9 PM
    assert in_overnight_window(_t(2026, 12, 7, 3, 55))     # Mon 3:55 AM
    assert not in_overnight_window(_t(2026, 12, 7, 4))     # Mon 4 AM (pre-market)
    assert not in_overnight_window(_t(2026, 12, 7, 20, 30))  # 8–9 PM pause
    assert not in_overnight_window(_t(2026, 12, 11, 21))   # Fri night
    assert in_overnight_window(_t(2026, 12, 11, 2))        # Fri 2 AM
    assert not in_overnight_window(_t(2026, 12, 12, 2))    # Sat 2 AM


def test_session_id_is_next_trading_date():
    assert session_id(_t(2026, 12, 6, 22)) == "2026-12-07"
    assert session_id(_t(2026, 12, 7, 1)) == "2026-12-07"


def test_items_flag_five_percent():
    items = build_overnight_items(
        {"MU": {"price": 105.5, "at_et": "x"}, "AMZN": {"price": 101.0, "at_et": "x"}, "ZZZ": {"price": 5, "at_et": "x"}},
        {"MU": 100.0, "AMZN": 100.0},
    )
    by = {i["ticker"]: i for i in items}
    assert by["MU"]["heads_up"] and by["MU"]["change_pct"] == 5.5
    assert not by["AMZN"]["heads_up"] and "ZZZ" not in by


def test_alpaca_overnight_marks_maps_symbols(monkeypatch):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    import requests
    from signals import overnight_moves as om

    now = datetime(2026, 12, 7, 22, 0, tzinfo=ZoneInfo("America/New_York"))
    monkeypatch.setattr(om, "_et_now", lambda: now)
    monkeypatch.setenv("ALPACA_API_KEY", "k")
    monkeypatch.setenv("ALPACA_SECRET_KEY", "s")
    seen = {}

    class R:
        status_code = 200

        def json(self):
            return {"bars": {"BRK.B": {"t": "2026-12-08T02:45:00Z", "c": 500.5},
                             "AAPL": {"t": "2026-12-07T20:55:00Z", "c": 300.0}}}

    def fake_get(url, **kw):
        seen.update(kw["params"])
        return R()

    monkeypatch.setattr(requests, "get", fake_get)
    marks = om._alpaca_overnight_marks(["BRK-B", "AAPL"])
    assert seen["feed"] == "overnight" and "BRK.B" in seen["symbols"]
    assert marks == {"BRK-B": {"price": 500.5, "at_et": "2026-12-07T21:45:00-05:00"}}


def test_alpaca_overnight_marks_needs_keys(monkeypatch):
    from signals import overnight_moves as om

    monkeypatch.delenv("ALPACA_API_KEY", raising=False)
    assert om._alpaca_overnight_marks(["AAPL"]) == {}
