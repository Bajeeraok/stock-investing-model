"""Daily agent brief: what changed overnight on the owner's holdings and watchlist.

Same-for-everyone calls only (entry lock, stance, stop, earnings) — no personal sizing.
State is saved per signal date; each brief compares today's rows with the last earlier date.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

logger = logging.getLogger("signals.agent_brief")

ROOT = Path(__file__).resolve().parent.parent
_ET = ZoneInfo("America/New_York")
_KEEP_STATES = 10
NEAR_STOP_PCT = 3.0
EARNINGS_DAYS = 5


def _dir(data_root: Path | None = None) -> Path:
    d = (data_root or ROOT / "data") / "agent_brief"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _f(v: Any) -> float | None:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if x == x else None


def compact_state(rows: list[dict]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    for r in rows or []:
        if not isinstance(r, dict) or not r.get("ticker"):
            continue
        out[str(r["ticker"]).upper()] = {
            "entry_mode": r.get("entry_mode"),
            "tier": r.get("readiness_tier"),
            "short": r.get("short_suggestion"),
            "medium": r.get("medium_suggestion"),
            "long": r.get("long_suggestion"),
            "score": _f(r.get("composite_buy")),
            "price": _f(r.get("live_price")) or _f(r.get("price")) or _f(r.get("close")),
            "stop": _f(r.get("swing_stop")),
            "earnings_days": r.get("earnings_days_until"),
        }
    return out


def _item(t: str, kind: str, tone: str, title: str, detail: str, held: bool) -> dict:
    return {"ticker": t, "kind": kind, "tone": tone, "title": title, "detail": detail, "held": held}


def diff_states(prev: dict[str, dict], curr: dict[str, dict], watch: set[str], held: set[str]) -> list[dict]:
    items: list[dict] = []
    for t in sorted(watch):
        c = curr.get(t)
        if not c:
            continue
        p = prev.get(t) or {}
        h = t in held
        if p:
            was_locked, now_locked = p.get("entry_mode") == "hard_lock", c.get("entry_mode") == "hard_lock"
            if was_locked and not now_locked:
                items.append(_item(t, "unlock", "up", f"{t}: new entries unlocked",
                                   "The entry checks no longer block buying. See the ticker page for the zone and stop.", h))
            elif now_locked and not was_locked:
                items.append(_item(t, "lock", "down", f"{t}: new entries locked",
                                   "One or more entry checks now block buying." + (" Holders: see the holder action." if h else ""), h))
            if c.get("tier") == "go_ready" and p.get("tier") != "go_ready":
                items.append(_item(t, "go_ready", "up", f"{t}: all entry checks clear", "Ready on the model's checklist today.", h))
            for key, label in (("medium", "Medium-term"), ("long", "Long-term")):
                if p.get(key) and c.get(key) and p[key] != c[key]:
                    worse = "TRIM" in str(c[key]).upper() or "SELL" in str(c[key]).upper() or "AVOID" in str(c[key]).upper()
                    items.append(_item(t, "stance", "down" if worse else "up",
                                       f"{t}: {label} {str(p[key]).title()} → {str(c[key]).title()}", "", h))
        price, stop = c.get("price"), c.get("stop")
        if h and price and stop and stop > 0:
            gap = (price / stop - 1.0) * 100.0
            pgap = None
            if p.get("price") and p.get("stop"):
                pgap = (p["price"] / p["stop"] - 1.0) * 100.0
            if gap <= NEAR_STOP_PCT and (pgap is None or pgap > NEAR_STOP_PCT):
                txt = f"Price ${price:,.2f} is {gap:.1f}% above the short-term stop ${stop:,.2f}." if gap >= 0 else \
                      f"Price ${price:,.2f} is below the short-term stop ${stop:,.2f}. Long-term holders: see the holder action."
                items.append(_item(t, "near_stop", "down", f"{t}: {'near' if gap >= 0 else 'below'} its short-term stop", txt, h))
        ed, ped = c.get("earnings_days"), p.get("earnings_days")
        if isinstance(ed, (int, float)) and 0 <= ed <= EARNINGS_DAYS:
            if not isinstance(ped, (int, float)) or ped > EARNINGS_DAYS or ped < ed:
                when = "today" if ed == 0 else f"in {int(ed)} day{'s' if ed != 1 else ''}"
                items.append(_item(t, "earnings", "info", f"{t}: earnings {when}",
                                   "Prices can gap on the report; the model sizes down into it.", h))
    order = {"near_stop": 0, "lock": 1, "unlock": 2, "go_ready": 3, "stance": 4, "earnings": 5}
    items.sort(key=lambda i: (not i["held"], order.get(i["kind"], 9), i["ticker"]))
    return items


def _signal_date(rows: list[dict]) -> str:
    dates = [str(r.get("ohlcv_last_date"))[:10] for r in rows or [] if isinstance(r, dict) and r.get("ohlcv_last_date")]
    return max(dates) if dates else datetime.now(_ET).date().isoformat()


def _load_rows() -> list[dict]:
    from signals.cache import get_signals_panel, get_universe_signals

    sp = get_signals_panel() or {}
    if isinstance(sp.get("signals"), list) and sp["signals"]:
        return sp["signals"]
    uni = get_universe_signals() or {}
    return uni.get("rows") or []


def _watch_sets(config: dict) -> tuple[set[str], set[str]]:
    from scanner.dashboard_alerts import _watchlist_set

    return _watchlist_set(config)


def user_sets(user: dict) -> tuple[set[str], set[str]]:
    held = {str(h.get("ticker")).upper() for h in user.get("holdings") or [] if isinstance(h, dict) and h.get("ticker")}
    return {str(t).upper() for t in user.get("watchlist") or []} | held, held


def build_brief(config: dict, *, rows: list[dict] | None = None, data_root: Path | None = None,
                save: bool = True, watch: set[str] | None = None, held: set[str] | None = None) -> dict[str, Any]:
    rows = rows if rows is not None else _load_rows()
    if not rows:
        return {"as_of": None, "prev_as_of": None, "items": [], "watched": 0, "status": "no_signals"}
    if watch is None or held is None:
        watch, held = _watch_sets(config)
    as_of = _signal_date(rows)
    curr = compact_state(rows)
    d = _dir(data_root)
    if save:
        (d / f"state_{as_of}.json").write_text(json.dumps(curr), encoding="utf-8")
        for old in sorted(d.glob("state_*.json"))[:-_KEEP_STATES]:
            old.unlink(missing_ok=True)
    earlier = [p for p in sorted(d.glob("state_*.json")) if p.stem[6:] < as_of]
    prev, prev_as_of = {}, None
    if earlier:
        try:
            prev = json.loads(earlier[-1].read_text(encoding="utf-8"))
            prev_as_of = earlier[-1].stem[6:]
        except Exception:
            logger.warning("[agent-brief] unreadable state %s", earlier[-1])
    items = diff_states(prev, curr, watch & set(curr), held)
    return {"as_of": as_of, "prev_as_of": prev_as_of, "items": items,
            "watched": len(watch & set(curr)), "held": len(held & set(curr)), "status": "ok"}


def brief_text(brief: dict) -> str:
    lines = [f"Thrive Alpha agent brief · {brief.get('as_of')}"]
    for i in brief.get("items") or []:
        lines.append(f"• {i['title']}{' (you hold)' if i['held'] else ''}" + (f" — {i['detail']}" if i.get("detail") else ""))
    lines.append("Same call everyone sees. Education only, not advice.")
    return "\n".join(lines)


def send_brief(config: dict, *, data_root: Path | None = None) -> dict[str, Any]:
    """Send once per signal date through the configured channels and log to the Alerts feed."""
    brief = build_brief(config, data_root=data_root)
    as_of, items = brief.get("as_of"), brief.get("items") or []
    if not as_of or not items or not brief.get("prev_as_of"):
        return {"sent": False, "reason": "nothing_new", "count": len(items)}
    marker = _dir(data_root) / f"sent_{as_of}"
    if marker.exists():
        return {"sent": False, "reason": "already_sent", "count": len(items)}
    marker.write_text(datetime.now(_ET).isoformat(), encoding="utf-8")
    for old in sorted(_dir(data_root).glob("sent_*"))[:-_KEEP_STATES]:
        old.unlink(missing_ok=True)
    try:
        from alerts.events import AlertEvent, AlertEventStore

        AlertEventStore(data_root=data_root or ROOT / "data").append_events([
            AlertEvent.create(ticker=i["ticker"], alert_type=f"agent_{i['kind']}",
                              severity="warning" if i["tone"] == "down" else "info",
                              title=i["title"], message=i.get("detail") or "",
                              payload={"held": i["held"], "as_of": as_of},
                              dedupe_key=f"agent:{as_of}:{i['ticker']}:{i['kind']}")
            for i in items[:30]
        ])
    except Exception:
        logger.exception("[agent-brief] alert feed append failed")
    sent = False
    try:
        from alerts.notifier import _send_email, _send_telegram

        cfg = config.get("alerts") or {}
        body = brief_text(brief)
        title = f"{len(items)} update{'s' if len(items) != 1 else ''} on your stocks"
        sent = _send_telegram(cfg, body) or _send_push(title, items) or _send_email(cfg, body, subject=f"Thrive Alpha: {title}")
    except Exception:
        logger.exception("[agent-brief] send failed")
    return {"sent": bool(sent), "count": len(items), "as_of": as_of, "users": send_user_briefs(data_root=data_root)}


def send_user_briefs(*, rows: list[dict] | None = None, data_root: Path | None = None) -> dict[str, int]:
    """Email each signed-up user the changes on their own list, once per signal date."""
    out = {"users": 0, "sent": 0}
    try:
        from accounts.mailer import app_url, send_email
        from accounts.store import brief_recipients, mark_brief_sent
    except Exception:
        return out
    rows = rows if rows is not None else _load_rows()
    try:
        users = brief_recipients()
    except Exception:
        logger.exception("[agent-brief] user list failed")
        return out
    for u in users:
        out["users"] += 1
        watch, held = user_sets(u)
        if not watch:
            continue
        b = build_brief({}, rows=rows, data_root=data_root, save=False, watch=watch, held=held)
        if not b.get("prev_as_of") or not b.get("items") or u.get("last_brief") == b.get("as_of"):
            continue
        n = len(b["items"])
        body = brief_text(b) + f"\n\nOpen Thrive Alpha: {app_url()}/?tab=today\nStop these emails: {app_url()}/account"
        if send_email(u["email"], f"Thrive Alpha: {n} update{'s' if n != 1 else ''} on your stocks", body):
            mark_brief_sent(u["id"], b["as_of"])
            out["sent"] += 1
    return out


def _send_push(title: str, items: list[dict]) -> bool:
    try:
        from api.routers.push import broadcast_web_push

        body = "; ".join(i["title"] for i in items[:3]) + (" …" if len(items) > 3 else "")
        return int(broadcast_web_push(title, body, url="/?tab=today").get("sent") or 0) > 0
    except Exception:
        return False
