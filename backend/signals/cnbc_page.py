"""
Read a *public* cnbc.com article from its link (no login, no cookies). Used when the user pastes
only a link into the Club paste box. Subscriber pages (Investing Club / PRO) are marked premium and
serve a cut-off body, so they're refused and the user is asked to paste the text instead.
"""
from __future__ import annotations

import html as _html
import json
import re
from html.parser import HTMLParser
from typing import Any
from urllib.parse import urlparse

_BODY_CLASS = "ArticleBody-articleBody"
_SUBSCRIBER = (
    "This is a subscriber (Investing Club / PRO) article, so the link alone can't be read. "
    "Open it while logged in, select all, copy, and paste the text instead."
)
_QUOTE = re.compile(r"/quotes/([A-Za-z.\-]{1,6})")


def is_cnbc_url(url: str) -> bool:
    try:
        u = urlparse((url or "").strip())
    except ValueError:
        return False
    host = (u.hostname or "").lower()
    return u.scheme == "https" and (host == "cnbc.com" or host.endswith(".cnbc.com"))


class _Body(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.depth = 0
        self.in_p = False
        self.paras: list[str] = []
        self.buf: list[str] = []
        self.tickers: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if self.depth:
            if tag == "div":
                self.depth += 1
            elif tag == "p":
                self.in_p, self.buf = True, []
            elif tag == "a" and (m := _QUOTE.search(a.get("href") or "")):
                sym = m.group(1).upper()
                if sym not in self.tickers:
                    self.tickers.append(sym)
        elif tag == "div" and _BODY_CLASS in (a.get("class") or ""):
            self.depth = 1

    def handle_endtag(self, tag: str) -> None:
        if not self.depth:
            return
        if tag == "p" and self.in_p:
            text = " ".join("".join(self.buf).split())
            if text:
                self.paras.append(text)
            self.in_p = False
        elif tag == "div":
            self.depth -= 1

    def handle_data(self, data: str) -> None:
        if self.in_p:
            self.buf.append(data)


def _meta(html: str, prop: str) -> str | None:
    m = re.search(rf'<meta[^>]+(?:property|name)="{re.escape(prop)}"[^>]+content="([^"]*)"', html)
    return m.group(1) if m else None


def parse_cnbc_html(html: str) -> dict[str, Any]:
    p = _Body()
    p.feed(html)
    premium = bool(re.search(r'"(?:premium|isPremium|isPro)"\s*:\s*true', html[:400_000]))
    title = _meta(html, "og:title") or ""
    try:
        title = json.loads(f'"{title}"') if "\\u" in title else title
    except ValueError:
        pass
    return {
        "title": _html.unescape(title).strip(),
        "text": "\n\n".join(p.paras),
        "published": _meta(html, "article:published_time"),
        "tickers": p.tickers,
        "premium": premium,
    }


def fetch_cnbc_article(url: str, timeout: float = 20.0) -> dict[str, Any]:
    """Fetch and parse a public CNBC article. Raises ValueError with a user-facing reason."""
    if not is_cnbc_url(url):
        raise ValueError("Only cnbc.com links can be read from a link. For other sites, paste the text.")
    if "/investingclub/" in urlparse(url).path or "/pro/" in urlparse(url).path:
        raise ValueError(_SUBSCRIBER)
    import requests

    res = requests.get(url, timeout=timeout, headers={"User-Agent": "Mozilla/5.0 (ThriveAlpha article reader)"})
    if res.status_code != 200:
        raise ValueError(f"CNBC returned HTTP {res.status_code}. Paste the article text instead.")
    page = parse_cnbc_html(res.text)
    if page["premium"]:
        raise ValueError(_SUBSCRIBER)
    if len(page["text"]) < 300:
        raise ValueError("Couldn't read the article body from the link. Paste the article text instead.")
    return page
