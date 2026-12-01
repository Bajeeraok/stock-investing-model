"""Long-horizon entry tranche last resolved on the ticker page, for the Signals list valuation gate.

The list has no entry-tier ladder, so it guessed the tranche from price vs MA200 and disagreed with the
page (e.g. list T2 / 20% MOS vs page T1 / 14.5%). The page records its tranche here; the list uses it
while it is recent and the price has not moved far since, else falls back to the MA200 guess."""
from __future__ import annotations

import json
import logging
import threading
from datetime import date, timedelta
from typing import Any

logger = logging.getLogger(__name__)

_REDIS_KEY = "entry_tier_cache:v1"
MAX_AGE_DAYS = 4
MAX_PRICE_MOVE_PCT = 3.0
_lock = threading.Lock()


def _path():
    from config_loader import get_data_root

    return get_data_root() / "entry_tier_cache.json"


def _load() -> dict[str, Any]:
    try:
        from signals.cache import get_cached

        data = get_cached(_REDIS_KEY)
        if isinstance(data, dict) and data:
            return data
    except Exception:
        pass
    try:
        p = _path()
        return json.loads(p.read_text()) if p.exists() else {}
    except Exception:
        return {}


def _save(data: dict[str, Any]) -> None:
    try:
        from signals.cache import _set_persistent

        _set_persistent(_REDIS_KEY, data)
    except Exception:
        pass
    try:
        p = _path()
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(json.dumps(data))
        tmp.replace(p)
    except Exception as exc:
        logger.debug("entry_tier_cache save failed: %s", exc)


def record(ticker: str, tranche_idx: int, price: float | None, today: str | None = None) -> None:
    if not ticker or not price or price <= 0:
        return
    with _lock:
        data = _load()
        data[ticker.upper()] = {"tranche": int(tranche_idx), "price": float(price),
                                "date": today or date.today().isoformat()}
        _save(data)


def lookup(ticker: str, price: float | None, today: str | None = None,
           data: dict[str, Any] | None = None) -> int | None:
    """Recorded tranche when it is at most MAX_AGE_DAYS old and price moved <= MAX_PRICE_MOVE_PCT."""
    if not ticker or not price or price <= 0:
        return None
    e = (data if data is not None else _load()).get(ticker.upper())
    if not isinstance(e, dict) or not e.get("price"):
        return None
    try:
        ref = date.fromisoformat(today) if today else date.today()
        if ref - date.fromisoformat(str(e["date"])) > timedelta(days=MAX_AGE_DAYS):
            return None
        if abs(float(price) / float(e["price"]) - 1) * 100 > MAX_PRICE_MOVE_PCT:
            return None
        return int(e["tranche"])
    except (KeyError, TypeError, ValueError):
        return None
