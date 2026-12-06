"""Primary-gate count and entry mode last resolved on the ticker page, for the Signal Universe list.

The list computes gates from a lighter row (no full investor summary) and could show 4/4 while the
page showed 3/4 for the same close (AMZN, Dec 4). The page records its result here; the list shows
it when it is no older than the list's own date, recent, and the price has not moved far since."""
from __future__ import annotations

import json
import logging
import threading
from datetime import date, timedelta
from typing import Any

logger = logging.getLogger(__name__)

_REDIS_KEY = "page_gate_cache:v1"
MAX_AGE_DAYS = 4
MAX_PRICE_MOVE_PCT = 3.0
_lock = threading.Lock()


def _path():
    from config_loader import get_data_root

    return get_data_root() / "page_gate_cache.json"


def load() -> dict[str, Any]:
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
        logger.debug("page_gate_cache save failed: %s", exc)


def record(ticker: str, *, passed: int, total: int, entry_mode: str | None, price: float | None,
           today: str | None = None) -> None:
    if not ticker or not price or price <= 0 or total <= 0:
        return
    with _lock:
        data = load()
        data[ticker.upper()] = {"passed": int(passed), "total": int(total), "mode": entry_mode,
                                "price": float(price), "date": today or date.today().isoformat()}
        _save(data)


def lookup(ticker: str, price: float | None, *, as_of_date: str | None = None, today: str | None = None,
           data: dict[str, Any] | None = None) -> dict[str, Any] | None:
    if not ticker or not price or price <= 0:
        return None
    e = (data if data is not None else load()).get(str(ticker).upper())
    if not isinstance(e, dict) or not e.get("price"):
        return None
    try:
        rec = date.fromisoformat(str(e["date"]))
        ref = date.fromisoformat(today) if today else date.today()
        if ref - rec > timedelta(days=MAX_AGE_DAYS):
            return None
        if as_of_date and rec < date.fromisoformat(str(as_of_date)[:10]):
            return None
        if abs(float(price) / float(e["price"]) - 1) * 100 > MAX_PRICE_MOVE_PCT:
            return None
        return e
    except (KeyError, TypeError, ValueError):
        return None
