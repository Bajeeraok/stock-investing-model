"""
Manually-clipped articles (e.g. CNBC Investing Club analysis) fed into the same catalyst
pipeline FMP headlines already use — see docs/operations/ARTICLE_CLIPPER_BOOKMARKLET.md.

Persisted under DATA_ROOT/manual_catalysts.json, same read/write pattern as
behavior/trade_discipline.py. Advisory only — never mutates bands, gates, or scores,
same guarantee build_catalyst_note_cards() already makes for FMP-sourced cards.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime
from typing import Any

from config_loader import get_data_root
from signals.time_et import now_iso_et, parse_iso_to_et

logger = logging.getLogger(__name__)

MAX_ARTICLES_PER_TICKER = 20
MAX_CLUB_VIEWS_PER_TICKER = 200
MAX_TEXT_CHARS = 20_000


def _path():
    return get_data_root() / "manual_catalysts.json"


def _load() -> dict[str, list[dict[str, Any]]]:
    p = _path()
    if not p.exists():
        return {}
    try:
        with open(p, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception as e:
        logger.warning("manual_catalysts read failed: %s", e)
        return {}


def normalize_published(value: Any) -> str | None:
    """ISO timestamp (ET) for an article's publish time, or None when missing/unparseable/future."""
    raw = str(value or "").strip()
    if not raw:
        return None
    raw = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", raw)
    try:
        dt = parse_iso_to_et(raw)
    except (ValueError, TypeError, OSError):
        return None
    from signals.time_et import now_et

    if dt > now_et():
        return None
    return dt.isoformat()


_PUBLISHED_LINE = re.compile(
    r"Published\s+(?:[A-Z][a-z]{2},\s+)?([A-Z][a-z]{2})\s+(\d{1,2})\s+(\d{4})\s*(?:(\d{1,2}):(\d{2})\s*([AP]M))?"
)


def published_from_text(text: str) -> str | None:
    """CNBC body text carries a 'Published Fri, Nov 27 2026 10:15 AM EST' line; parse it (ET).

    A date without a time is taken as 4 PM ET, so the earliest entry is the next session's open.
    """
    m = _PUBLISHED_LINE.search(text or "")
    if not m:
        return None
    mon, day, year, hh, mm, ampm = m.groups()
    try:
        dt = datetime.strptime(f"{mon} {day} {year} {hh or 4}:{mm or '00'} {ampm or 'PM'}", "%b %d %Y %I:%M %p")
    except ValueError:
        return None
    return normalize_published(dt.isoformat())


def dated(row: dict[str, Any]) -> str | None:
    """When the article was published, falling back to when it was clipped."""
    return row.get("published_at") or row.get("submitted_at")


def _save(data: dict[str, list[dict[str, Any]]]) -> None:
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def add_manual_article(
    ticker: str,
    *,
    title: str,
    text: str,
    url: str | None = None,
    source: str | None = None,
    club: dict[str, Any] | None = None,
    summary: str | None = None,
    published_at: str | None = None,
) -> dict[str, Any]:
    """Store one clipped article, newest publish time first, capped per ticker.

    Re-clipping the same URL replaces the earlier copy, so backfilling never double-counts a call.
    """
    sym = (ticker or "").strip().upper()
    if not sym:
        raise ValueError("ticker is required")
    title = (title or "").strip()[:300]
    text = (text or "").strip()[:MAX_TEXT_CHARS]
    if not title or not text:
        raise ValueError("title and text are required")

    row = {
        "title": title,
        "text": text,
        "url": (url or "").strip() or None,
        "source": (source or "").strip() or None,
        "submitted_at": now_iso_et(),
        "published_at": normalize_published(published_at),
    }
    if club:
        # Structured Club view replaces the article text: keep facts + a short summary only.
        row["club"] = club
        row["summary"] = (summary or "").strip()[:400] or None
        row["text"] = row["summary"] or title
    data = _load()
    articles = [a for a in (data.get(sym) or []) if not _same_article(a, row)]
    articles.insert(0, row)
    articles.sort(key=lambda a: _sort_key(dated(a)), reverse=True)
    club_rows = [a for a in articles if isinstance(a.get("club"), dict)][:MAX_CLUB_VIEWS_PER_TICKER]
    other_rows = [a for a in articles if not isinstance(a.get("club"), dict)][:MAX_ARTICLES_PER_TICKER]
    keep = {id(a) for a in club_rows + other_rows}
    data[sym] = [a for a in articles if id(a) in keep]
    _save(data)
    return row


def _same_article(a: dict[str, Any], b: dict[str, Any]) -> bool:
    if a.get("url") and b.get("url"):
        return a["url"] == b["url"]
    return bool(b.get("published_at")) and a.get("published_at") == b["published_at"] and a.get("title") == b.get("title")


def club_call_kind(club: dict[str, Any]) -> str:
    """buy_trade / sell_trade / rating_1..3 / target_only / view_only: a trade or rating is a testable call."""
    action = club.get("action")
    if action in ("bought", "initiated"):
        return "buy_trade"
    if action in ("sold", "trimmed", "exited"):
        return "sell_trade"
    if club.get("rating") in (1, 2, 3):
        return f"rating_{club['rating']}"
    return "target_only" if club.get("price_target") else "view_only"


def club_stats() -> dict[str, Any]:
    """How many Club views are stored (counts toward the ≥30-call backtest), with date span."""
    dates: list[str] = []
    tickers: set[str] = set()
    undated = 0
    kinds: dict[str, int] = {}
    articles: set[str] = set()
    for sym, rows in _load().items():
        for r in rows:
            if not isinstance(r.get("club"), dict):
                continue
            tickers.add(sym)
            kinds[club_call_kind(r["club"])] = kinds.get(club_call_kind(r["club"]), 0) + 1
            articles.add(r.get("url") or r.get("title") or "")
            if r.get("published_at"):
                dates.append(r["published_at"])
            else:
                undated += 1
    dates.sort()
    return {
        "club_views": len(dates) + undated,
        "dated": len(dates),
        "undated": undated,
        "tickers": len(tickers),
        "articles": len(articles),
        "by_kind": kinds,
        "first": dates[0] if dates else None,
        "last": dates[-1] if dates else None,
    }


def _sort_key(iso: str | None) -> float:
    try:
        return parse_iso_to_et(iso).timestamp() if iso else 0.0
    except (ValueError, TypeError, OSError):
        return 0.0


def _fallback_card(row: dict[str, Any], ticker: str) -> dict[str, Any]:
    """When build_catalyst_note_cards finds no matching event-type regex (likely for a
    long-form opinion/analysis piece rather than a hard-news wire item) — guarantee the
    user still sees their clip landed, instead of it silently vanishing."""
    from signals.catalyst_detector import _age_label, _article_age_hours, _extract_domain, _horizon_from_age

    sym = ticker.strip().upper()
    age_h = _article_age_hours(dated(row))
    age_l = _age_label(age_h)
    source = row.get("source") or _extract_domain(row.get("url"))
    source = source if source and source != "unknown" else ""
    title = row["title"]
    draft_bits = [f"{sym} · Analyst note (watch) — {title}"]
    meta = " · ".join(x for x in (source, age_l) if x)
    if meta:
        draft_bits.append(meta)
    draft_bits.append("Advisory only — does not change bands or gates.")
    return {
        "name": "Analyst Note",
        "event_type": "MANUAL_NOTE",
        "direction": "watch",
        "mechanism": title[:180],
        "watch": "price reaction vs your plan",
        "horizon": _horizon_from_age(age_h),
        "source": source or None,
        "age_hours": None if age_h >= 900 else age_h,
        "age_label": age_l or None,
        "url": row.get("url"),
        "headline_count": 1,
        "draft_note": " ".join(draft_bits)[:500],
    }


def latest_club_view(ticker: str, *, max_age_days: int = 120) -> dict[str, Any] | None:
    """Most recent extracted Club view for this ticker (with date, title, url), or None."""
    from signals.catalyst_detector import _article_age_hours

    sym = (ticker or "").strip().upper()
    for row in _load().get(sym) or []:
        club = row.get("club")
        if not isinstance(club, dict):
            continue
        if _article_age_hours(dated(row)) > max_age_days * 24:
            return None
        return {**club, "as_of": dated(row), "published_at": row.get("published_at"), "title": row.get("title"), "url": row.get("url"), "summary": row.get("summary")}
    return None


def _club_card(row: dict[str, Any], ticker: str) -> dict[str, Any]:
    card = _fallback_card(row, ticker)
    club = row.get("club") or {}
    from signals.club_extract import club_label

    label, bias = club_label(club)
    bits = [f"Club: {label}"]
    if club.get("rating"):
        bits.append(f"rated {club['rating']}")
    if club.get("price_target"):
        bits.append(f"PT ${club['price_target']:,.2f}")
    if club.get("action"):
        trade = club["action"]
        if club.get("shares"):
            trade += f" {club['shares']} sh"
        if club.get("trade_price"):
            trade += f" @ ${club['trade_price']:,.2f}"
        bits.append(trade)
    thesis = "; ".join(club.get("thesis") or [])
    card.update({
        "name": "CNBC Investing Club",
        "event_type": "CLUB_VIEW",
        "direction": {"bullish": "positive", "bearish": "negative"}.get(bias, "watch"),
        "mechanism": (" · ".join(bits) + (f". {thesis}" if thesis else ""))[:300],
        "watch": "; ".join(club.get("risks") or []) or card.get("watch"),
        "draft_note": (f"{ticker.upper()} · {' · '.join(bits)} — {row.get('summary') or row['title']} "
                       "Advisory only — does not change bands or gates.")[:500],
    })
    return card


def manual_cards_for_ticker(ticker: str, *, max_cards: int = 2) -> list[dict[str, Any]]:
    """Cards from manually-clipped articles for this ticker, most-recent first.

    Tries the real event classifier first (build_catalyst_note_cards) so a clip that does
    mention e.g. an FDA approval still gets properly categorized; falls back to a generic
    "Analyst Note" card when nothing matches rather than dropping the submission silently.
    """
    sym = (ticker or "").strip().upper()
    articles = _load().get(sym) or []
    if not articles:
        return []

    from signals.catalyst_detector import build_catalyst_note_cards

    cards: list[dict[str, Any]] = []
    for row in articles:
        if len(cards) >= max_cards:
            break
        headline = {
            "title": row.get("title"),
            "text": row.get("text"),
            "published": dated(row),
            "url": row.get("url"),
        }
        if isinstance(row.get("club"), dict):
            card = _club_card(row, sym)
        else:
            matched = build_catalyst_note_cards([headline], ticker=sym, max_cards=1)
            card = matched[0] if matched else _fallback_card(row, sym)
        card["origin"] = "manual"
        cards.append(card)
    return cards
