"""Tests for signals.manual_catalysts — bookmarklet-clipped articles feeding the catalyst pipeline."""
from __future__ import annotations

import pytest

from signals import manual_catalysts as mc


@pytest.fixture
def catalysts_file(tmp_path, monkeypatch):
    p = tmp_path / "manual_catalysts.json"
    monkeypatch.setattr(mc, "_path", lambda: p)
    return p


def test_add_and_read_back_round_trip(catalysts_file):
    row = mc.add_manual_article(
        "amzn", title="Is Amazon a Buy?", text="Some long analysis about Amazon.", url="https://example.com/a"
    )
    assert row["title"] == "Is Amazon a Buy?"
    data = mc._load()
    assert "AMZN" in data
    assert data["AMZN"][0]["text"] == "Some long analysis about Amazon."


def test_missing_title_or_text_raises(catalysts_file):
    with pytest.raises(ValueError):
        mc.add_manual_article("AMZN", title="", text="body")
    with pytest.raises(ValueError):
        mc.add_manual_article("AMZN", title="title", text="")


def test_missing_ticker_raises(catalysts_file):
    with pytest.raises(ValueError):
        mc.add_manual_article("", title="t", text="b")


def test_caps_articles_per_ticker(catalysts_file):
    for i in range(mc.MAX_ARTICLES_PER_TICKER + 5):
        mc.add_manual_article("AMZN", title=f"Article {i}", text=f"body {i}")
    data = mc._load()
    assert len(data["AMZN"]) == mc.MAX_ARTICLES_PER_TICKER
    # most-recent-first: the last one added should be at index 0
    assert data["AMZN"][0]["title"] == f"Article {mc.MAX_ARTICLES_PER_TICKER + 4}"


def test_caps_text_length(catalysts_file):
    huge = "x" * (mc.MAX_TEXT_CHARS + 500)
    row = mc.add_manual_article("AMZN", title="Long one", text=huge)
    assert len(row["text"]) == mc.MAX_TEXT_CHARS


def test_manual_cards_uses_real_classifier_when_it_matches(catalysts_file):
    """An article whose text actually matches an existing event pattern should be
    categorized by the real classifier, not fall back to a generic note."""
    mc.add_manual_article(
        "AMZN",
        title="Amazon reports earnings beat, raises guidance",
        text="Amazon posted an earnings beat this quarter and raised full-year guidance.",
    )
    cards = mc.manual_cards_for_ticker("AMZN")
    assert len(cards) == 1
    assert cards[0]["event_type"] != "MANUAL_NOTE"
    assert cards[0]["origin"] == "manual"


def test_manual_cards_falls_back_to_generic_note_when_nothing_matches(catalysts_file):
    """A long-form opinion piece that matches none of the hard-news regexes must still
    produce a visible card — not silently vanish (the bug this module exists to avoid)."""
    mc.add_manual_article(
        "AMZN",
        title="Is Amazon a Buy or a Trap for Retail Investors?",
        text="A general discussion of Amazon's long-term prospects, valuation, and moat.",
    )
    cards = mc.manual_cards_for_ticker("AMZN")
    assert len(cards) == 1
    assert cards[0]["event_type"] == "MANUAL_NOTE"
    assert cards[0]["name"] == "Analyst Note"
    assert cards[0]["origin"] == "manual"
    assert "Amazon a Buy" in cards[0]["mechanism"]


def test_manual_cards_for_unknown_ticker_is_empty(catalysts_file):
    assert mc.manual_cards_for_ticker("ZZZZ") == []


def test_manual_cards_respects_max_cards(catalysts_file):
    for i in range(5):
        mc.add_manual_article("AMZN", title=f"General thoughts {i}", text=f"analysis body {i}")
    cards = mc.manual_cards_for_ticker("AMZN", max_cards=2)
    assert len(cards) == 2


def test_published_at_orders_backfill_and_dedupes_by_url(catalysts_file):
    mc.add_manual_article("AMZN", title="New", text="b", url="https://c/new", published_at="2026-11-20T10:00:00-05:00")
    mc.add_manual_article("AMZN", title="Old", text="b", url="https://c/old", published_at="2026-06-01T09:30:00-04:00")
    mc.add_manual_article("AMZN", title="Old again", text="b", url="https://c/old", published_at="2026-06-01T09:30:00-04:00")
    rows = mc._load()["AMZN"]
    assert [r["title"] for r in rows] == ["New", "Old again"]
    assert rows[1]["published_at"].startswith("2026-06-01T09:30")


def test_published_rejects_future_and_garbage(catalysts_file):
    assert mc.normalize_published("2999-01-01T00:00:00Z") is None
    assert mc.normalize_published("not a date") is None
    row = mc.add_manual_article("AMZN", title="t", text="b", published_at="junk")
    assert row["published_at"] is None and mc.dated(row) == row["submitted_at"]


def test_published_from_cnbc_text():
    iso = mc.published_from_text("Club update\nPublished Fri, Jun 5 2026 10:15 AM EDT\nUpdated ...")
    assert iso.startswith("2026-06-05T10:15")
    assert mc.published_from_text("no date here") is None


def test_old_club_view_expires_by_publish_date(catalysts_file):
    mc.add_manual_article("AMZN", title="t", text="b", club={"rating": 1}, summary="s", published_at="2025-01-02T10:00:00-05:00")
    assert mc.latest_club_view("AMZN") is None


def test_club_views_kept_beyond_generic_cap(catalysts_file):
    for i in range(mc.MAX_ARTICLES_PER_TICKER + 5):
        mc.add_manual_article("AMZN", title=f"c{i}", text="b", url=f"https://c/{i}", club={"rating": 2}, summary="s")
    assert len(mc._load()["AMZN"]) == mc.MAX_ARTICLES_PER_TICKER + 5


def test_published_accepts_cnbc_compact_offset():
    assert mc.normalize_published("2026-11-27T15:27:11+0000").startswith("2026-11-27T10:27:11")


def test_club_call_kind():
    assert mc.club_call_kind({"action": "bought", "rating": 2}) == "buy_trade"
    assert mc.club_call_kind({"action": "trimmed"}) == "sell_trade"
    assert mc.club_call_kind({"rating": 2}) == "rating_2"
    assert mc.club_call_kind({"price_target": 199}) == "target_only"
    assert mc.club_call_kind({"stance": "neutral"}) == "view_only"
