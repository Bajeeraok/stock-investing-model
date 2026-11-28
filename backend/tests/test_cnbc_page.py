from __future__ import annotations

import json

import pytest

from signals import cnbc_page as cp

PAGE = """<html><head><meta property="og:title" content="Retail AI agents hit walls"/>
<meta property="article:published_time" content="2026-11-27T15:27:11+0000"/></head><body>
<nav><p>Menu junk</p></nav>
<div class="ArticleBody-articleBody" id="x"><div class="group"><p>Shoppers try agents at
<a href="https://www.cnbc.com/quotes/AMZN/">Amazon</a> and <a href="/quotes/WMT">Walmart</a>.</p></div>
<div class="group"><p>{body}</p></div></div><footer><p>Footer junk</p></footer>
<script>window.__s={{"premium":{premium}}}</script></body></html>"""


def test_parse_public_page():
    p = cp.parse_cnbc_html(PAGE.format(body="More detail. " * 40, premium="false"))
    assert p["title"] == "Retail AI agents hit walls"
    assert p["published"] == "2026-11-27T15:27:11+0000"
    assert p["tickers"] == ["AMZN", "WMT"]
    assert not p["premium"]
    assert "junk" not in p["text"] and p["text"].startswith("Shoppers try agents at Amazon")


def test_only_https_cnbc_links():
    assert cp.is_cnbc_url("https://www.cnbc.com/2026/11/27/x.html")
    for bad in ("http://www.cnbc.com/x", "https://cnbc.com.evil.io/x", "https://localhost/x", "file:///etc/passwd"):
        assert not cp.is_cnbc_url(bad)
    with pytest.raises(ValueError):
        cp.fetch_cnbc_article("https://example.com/a")


class _Res:
    def __init__(self, text, code=200):
        self.text, self.status_code = text, code


def test_premium_page_refused(monkeypatch):
    import requests

    monkeypatch.setattr(requests, "get", lambda *a, **k: _Res(PAGE.format(body="x " * 300, premium="true")))
    with pytest.raises(ValueError, match="subscriber"):
        cp.fetch_cnbc_article("https://www.cnbc.com/2026/11/27/club.html")


def test_ingest_link_only(tmp_path, monkeypatch):
    import requests
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    import signals.club_extract as ce
    from api.routers.article_ingest import router

    monkeypatch.setenv("DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("ARTICLE_INGEST_SECRET", raising=False)
    monkeypatch.setattr(ce, "llm_configured", lambda: False)
    monkeypatch.setattr(requests, "get", lambda *a, **k: _Res(PAGE.format(body="More detail. " * 40, premium="false")))
    app = FastAPI()
    app.include_router(router)
    res = TestClient(app).post(
        "/ingest/article",
        content=json.dumps({"title": "", "text": "", "url": "https://www.cnbc.com/2026/11/27/x.html"}),
        headers={"Content-Type": "text/plain"},
    )
    assert res.status_code == 200, res.text
    j = res.json()
    assert j["tickers"][:2] == ["AMZN", "WMT"] and j["published_at"].startswith("2026-11-27T10:27")


def test_club_link_refused_without_fetch(monkeypatch):
    import requests

    monkeypatch.setattr(requests, "get", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no fetch")))
    with pytest.raises(ValueError, match="subscriber"):
        cp.fetch_cnbc_article("https://www.cnbc.com/investingclub/2026/11/27/we-bought.html")


def test_title_entities_unescaped():
    page = PAGE.replace("Retail AI agents hit walls", "Jensen Huang&#x27;s return").format(body="x", premium="false")
    assert cp.parse_cnbc_html(page)["title"] == "Jensen Huang's return"
