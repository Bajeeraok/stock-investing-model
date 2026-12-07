"""Overnight session (9 PM–4 AM ET, Sun night–Fri) marks for holdings and watchlist.

Display and heads-up only: nothing here feeds BUY/SELL gates, stops, fair value or scoring, which stay
on regular-session prices. Marks count only when the feed returns bars stamped inside the overnight
window, so if the feed has no overnight trades the payload says so and the UI hides the line."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from typing import Any

logger = logging.getLogger("signals.overnight_moves")

HEADS_UP_PCT = 5.0
_FILE = "overnight_latest.json"


def _et_now() -> datetime:
    from zoneinfo import ZoneInfo

    return datetime.now(ZoneInfo("America/New_York"))


def in_overnight_window(dt_et: datetime) -> bool:
    """Sun–Thu from 21:00, or Mon–Fri before 04:00 (ET)."""
    wd = dt_et.weekday()  # Mon=0 … Sun=6
    if dt_et.hour >= 21:
        return wd in (6, 0, 1, 2, 3)
    if dt_et.hour < 4:
        return wd in (0, 1, 2, 3, 4)
    return False


def session_id(dt_et: datetime) -> str:
    """The trading date an overnight session leads into."""
    d = dt_et + timedelta(days=1) if dt_et.hour >= 21 else dt_et
    return d.strftime("%Y-%m-%d")


ALPACA_LATEST_BARS = "https://data.alpaca.markets/v2/stocks/bars/latest"


def _alpaca_overnight_marks(tickers: list[str]) -> dict[str, dict[str, Any]]:
    """Latest bars from Alpaca's free `overnight` feed (derived from Blue Ocean ATS, trades 15 min delayed).
    Needs ALPACA_API_KEY / ALPACA_SECRET_KEY; returns {} when unset or on any error."""
    import os

    key, secret = os.getenv("ALPACA_API_KEY", "").strip(), os.getenv("ALPACA_SECRET_KEY", "").strip()
    if not key or not secret or not tickers:
        return {}
    import requests
    from zoneinfo import ZoneInfo

    sym = {t.upper().replace("-", "."): t.upper() for t in tickers}
    names = list(sym)
    bars: dict[str, Any] = {}
    try:
        for i in range(0, len(names), 100):
            r = requests.get(ALPACA_LATEST_BARS, timeout=20,
                             headers={"APCA-API-KEY-ID": key, "APCA-API-SECRET-KEY": secret},
                             params={"symbols": ",".join(names[i:i + 100]), "feed": "overnight"})
            if r.status_code >= 300:
                logger.warning("[overnight] Alpaca %s: %s", r.status_code, r.text[:200])
                return {}
            bars.update((r.json() or {}).get("bars") or {})
    except Exception as exc:
        logger.warning("[overnight] Alpaca request failed: %s", exc)
        return {}
    out: dict[str, dict[str, Any]] = {}
    now = _et_now()
    for s, b in bars.items():
        try:
            ts = datetime.fromisoformat(str(b["t"]).replace("Z", "+00:00")).astimezone(ZoneInfo("America/New_York"))
            if not in_overnight_window(ts) or now - ts > timedelta(hours=1) or not b.get("c"):
                continue
            out[sym.get(s, s)] = {"price": round(float(b["c"]), 4), "at_et": ts.isoformat()}
        except Exception:
            continue
    return out


def _overnight_marks(tickers: list[str]) -> dict[str, dict[str, Any]]:
    """ticker -> {price, at_et}: Alpaca overnight feed when keyed, else the last yfinance 5-minute bar
    stamped inside the overnight window."""
    marks = _alpaca_overnight_marks(tickers)
    if marks:
        return marks
    try:
        import yfinance as yf
    except ImportError:
        return {}
    if not tickers:
        return {}
    try:
        df = yf.download(tickers=tickers, period="2d", interval="5m", prepost=True,
                         group_by="ticker", progress=False, threads=True, auto_adjust=False)
    except Exception as exc:
        logger.warning("[overnight] download failed: %s", exc)
        return {}
    if df is None or df.empty:
        return {}
    out: dict[str, dict[str, Any]] = {}
    for t in tickers:
        try:
            sub = df[t] if len(tickers) > 1 else df
            closes = sub["Close"].dropna()
            if closes.empty:
                continue
            idx = closes.index.tz_convert("America/New_York") if closes.index.tz is not None else closes.index.tz_localize("UTC").tz_convert("America/New_York")
            closes.index = idx
            on = closes[[in_overnight_window(ts.to_pydatetime()) for ts in idx]]
            if on.empty:
                continue
            ts = on.index[-1].to_pydatetime()
            if _et_now() - ts > timedelta(hours=1):
                continue
            out[t.upper()] = {"price": round(float(on.iloc[-1]), 4), "at_et": ts.isoformat()}
        except Exception:
            continue
    return out


def _load(path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text()) if path.exists() else {}
    except Exception:
        return {}


def build_overnight_items(marks: dict[str, dict[str, Any]], prior: dict[str, float]) -> list[dict[str, Any]]:
    items = []
    for t, m in sorted(marks.items()):
        prev = prior.get(t)
        if not prev or prev <= 0:
            continue
        chg = round((m["price"] - prev) / prev * 100.0, 2)
        items.append({"ticker": t, "previous_close": prev, "mark_price": m["price"], "at_et": m["at_et"],
                      "change_pct": chg, "heads_up": abs(chg) >= HEADS_UP_PCT})
    return items


def run_overnight_snapshot(*, config: dict | None = None, now_et: datetime | None = None) -> dict[str, Any]:
    from config_loader import get_data_root, load_config
    from signals.after_hours_earnings import _prior_closes_from_dashboard_cache, signal_universe_tickers

    now = now_et or _et_now()
    if not in_overnight_window(now):
        return {"skipped": True, "skip_reason": "outside_overnight_window"}
    config = config or load_config()
    tickers = signal_universe_tickers(config)
    marks = _overnight_marks(tickers)
    items = build_overnight_items(marks, _prior_closes_from_dashboard_cache())

    path = get_data_root() / _FILE
    sid = session_id(now)
    prev = _load(path)
    alerted = set(prev.get("alerted") or []) if prev.get("session") == sid else set()
    fresh = [i for i in items if i["heads_up"] and i["ticker"] not in alerted]
    if fresh:
        try:
            from alerts.notifier import send_overnight_heads_up

            if send_overnight_heads_up(config, fresh):
                alerted.update(i["ticker"] for i in fresh)
        except Exception as exc:
            logger.warning("[overnight] heads-up send failed: %s", exc)

    payload = {
        "as_of_et": now.isoformat(),
        "session": sid,
        "feed_available": bool(marks),
        "tickers_checked": len(tickers),
        "items": items,
        "alerted": sorted(alerted),
        "disclaimer": "Overnight trades are thin and capped at ±20% bands. Display only; "
                      "stops and BUY/SELL use regular-session prices.",
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(payload))
    except Exception as exc:
        logger.warning("[overnight] file write failed: %s", exc)
    try:
        from signals.cache import merge_dashboard_cache_updates

        merge_dashboard_cache_updates({"overnight_moves": payload})
    except Exception as exc:
        logger.debug("[overnight] cache merge skipped: %s", exc)
    logger.info("[overnight] session=%s checked=%d marks=%d heads_up=%d", sid, len(tickers), len(marks), len(fresh))
    return payload


def load_overnight_snapshot(max_age_hours: float = 8.0) -> dict[str, Any] | None:
    """Latest snapshot if it is from the current or just-ended overnight session; else None."""
    try:
        from config_loader import get_data_root

        p = _load(get_data_root() / _FILE)
        if not p.get("as_of_et"):
            return None
        if _et_now() - datetime.fromisoformat(p["as_of_et"]) > timedelta(hours=max_age_hours):
            return None
        return p
    except Exception:
        return None
