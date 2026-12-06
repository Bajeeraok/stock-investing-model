from __future__ import annotations

import logging
from pathlib import Path

from fastapi import APIRouter, Query

logger = logging.getLogger("api.alerts")
router = APIRouter()

ROOT = Path(__file__).resolve().parent.parent.parent


@router.get("/alerts/status")
def alerts_status():
    """Worker status (last scan time, duration, etc.)."""
    try:
        from alerts.events import AlertEventStore
        store = AlertEventStore(data_root=ROOT / "data")
        return store.read_status() or {"status": "no_status"}
    except Exception as e:
        return {"status": "error", "error": str(e)}


@router.get("/alerts/feed")
def alerts_feed(limit: int = Query(200, ge=1, le=1000)):
    """Recent alerts feed (most recent first)."""
    try:
        from alerts.events import AlertEventStore
        store = AlertEventStore(data_root=ROOT / "data")
        return {"events": store.read_events(limit=limit)}
    except Exception as e:
        return {"events": [], "error": str(e)}


@router.get("/alerts/latest")
def alerts_latest():
    """Latest watchlist scan snapshot (macro + per-symbol signals)."""
    try:
        from alerts.events import AlertEventStore
        store = AlertEventStore(data_root=ROOT / "data")
        return store.read_latest() or {"status": "no_latest"}
    except Exception as e:
        return {"status": "error", "error": str(e)}



@router.get("/agent-brief")
def agent_brief():
    """Today's changes on holdings + watchlist vs the previous signal date (same call for everyone)."""
    try:
        from config_loader import load_config
        from signals.agent_brief import build_brief

        return build_brief(load_config())
    except Exception as e:
        logger.exception("agent-brief failed")
        return {"as_of": None, "items": [], "status": "error", "error": str(e)}


@router.get("/ticker-rank/{ticker}")
def ticker_rank(ticker: str):
    """Where this ticker's score sits in the tracked list, overall and within its sector."""
    try:
        from signals.agent_brief import _load_rows

        rows = [r for r in _load_rows() if isinstance(r, dict) and r.get("ticker") and r.get("composite_buy") is not None]
        t = ticker.upper()
        ranked = sorted(rows, key=lambda r: -float(r["composite_buy"]))
        pos = next((i for i, r in enumerate(ranked) if str(r["ticker"]).upper() == t), None)
        if pos is None:
            return {"rank": None, "of": len(ranked)}
        sectors = _sector_map([str(r["ticker"]).upper() for r in ranked])
        mine = sectors.get(t)
        out = {"rank": pos + 1, "of": len(ranked), "sector": None, "sector_rank": None, "sector_of": None}
        if mine:
            peers = [r for r in ranked if sectors.get(str(r["ticker"]).upper()) == mine]
            if len(peers) >= 3:
                out.update(sector=mine, sector_of=len(peers),
                           sector_rank=1 + next(i for i, r in enumerate(peers) if str(r["ticker"]).upper() == t))
        return out
    except Exception as e:
        logger.exception("ticker-rank failed")
        return {"rank": None, "error": str(e)}


_NO_SECTOR = {"Unknown", "Market", "Commodities", "Small Caps", ""}


def _sector_map(tickers: list[str]) -> dict[str, str]:
    """Sector per tracked ticker, cached on disk; missing names are looked up once (FMP/yfinance)."""
    import json
    from concurrent.futures import ThreadPoolExecutor

    from config_loader import load_config
    from signals.providers import get_sector_and_industry
    from config_loader import get_data_root

    path = get_data_root() / "agent_brief" / "sector_cache.json"
    try:
        cache = json.loads(path.read_text()) if path.exists() else {}
    except Exception:
        cache = {}
    missing = [t for t in tickers if t not in cache]
    if missing:
        cfg = load_config()

        def look(t: str) -> tuple[str, str]:
            try:
                return t, str((get_sector_and_industry(t, cfg) or {}).get("sector") or "")
            except Exception:
                return t, ""

        with ThreadPoolExecutor(max_workers=12) as ex:
            for t, sec in ex.map(look, missing):
                cache[t] = sec
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(cache, indent=0, sort_keys=True))
    return {t: s for t, s in cache.items() if s not in _NO_SECTOR}
