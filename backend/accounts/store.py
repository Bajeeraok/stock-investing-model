"""User accounts: email sign-in links, sessions, per-user watchlist/holdings.

Postgres when DATABASE_URL is set (Railway), else SQLite under the data root.
Only token hashes are stored; raw tokens live in the email link / browser.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from typing import Any

from sqlalchemy import (Boolean, Column, DateTime, Integer, MetaData, String, Table, Text, create_engine, func,
                        select, update)
from sqlalchemy.engine import Engine

LINK_TTL = timedelta(minutes=20)
SESSION_TTL = timedelta(days=30)
LINKS_PER_HOUR = 5
MAX_WATCH = 100
MAX_HOLDINGS = 200
_EMAIL = re.compile(r"^[^@\s]{1,64}@[^@\s]+\.[^@\s]{2,}$")
_TICKER = re.compile(r"^[A-Z0-9^][A-Z0-9.\-^=]{0,11}$")

meta = MetaData()
users = Table(
    "users", meta,
    Column("id", Integer, primary_key=True, autoincrement=True),
    Column("email", String(254), unique=True, nullable=False),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("watchlist", Text, nullable=False, default="[]"),
    Column("holdings", Text, nullable=False, default="[]"),
    Column("email_brief", Boolean, nullable=False, default=True),
    Column("last_brief", String(10)),
)
login_links = Table(
    "login_links", meta,
    Column("token_hash", String(64), primary_key=True),
    Column("email", String(254), nullable=False, index=True),
    Column("created_at", DateTime(timezone=True), nullable=False),
    Column("expires_at", DateTime(timezone=True), nullable=False),
    Column("used", Boolean, nullable=False, default=False),
)
sessions = Table(
    "sessions", meta,
    Column("token_hash", String(64), primary_key=True),
    Column("user_id", Integer, nullable=False, index=True),
    Column("expires_at", DateTime(timezone=True), nullable=False),
)


class AuthError(ValueError):
    pass


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(d: datetime) -> datetime:
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def _db_url() -> str:
    url = os.getenv("DATABASE_URL", "").strip()
    if url.startswith("postgres://"):
        url = "postgresql://" + url[len("postgres://"):]
    if url:
        return url
    from config_loader import get_data_root

    p = get_data_root() / "accounts.db"
    p.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{p}"


@lru_cache(maxsize=4)
def _engine_for(url: str) -> Engine:
    eng = create_engine(url, pool_pre_ping=True, future=True)
    meta.create_all(eng)
    return eng


def engine() -> Engine:
    return _engine_for(_db_url())


def normalize_email(email: str) -> str:
    e = (email or "").strip().lower()
    if not _EMAIL.match(e):
        raise AuthError("Enter a valid email address.")
    return e


def clean_tickers(items: list[Any], limit: int = MAX_WATCH) -> list[str]:
    out: list[str] = []
    for t in items or []:
        s = str(t or "").strip().upper()
        if s and _TICKER.match(s) and s not in out:
            out.append(s)
    return out[:limit]


def clean_holdings(items: list[Any]) -> list[dict]:
    out: dict[str, dict] = {}
    for h in items or []:
        if isinstance(h, str):
            h = {"ticker": h}
        if not isinstance(h, dict):
            continue
        t = clean_tickers([h.get("ticker")])
        if not t:
            continue
        row: dict[str, Any] = {"ticker": t[0]}
        for k in ("shares", "cost_basis"):
            try:
                v = float(h.get(k))
                if v == v and 0 <= v < 1e12:
                    row[k] = v
            except (TypeError, ValueError):
                pass
        out[t[0]] = row
    return list(out.values())[:MAX_HOLDINGS]


def create_login_link(email: str) -> str:
    """Raw one-time token for the email link. Raises AuthError when rate-limited."""
    e = normalize_email(email)
    now = _now()
    with engine().begin() as c:
        recent = c.execute(select(func.count()).select_from(login_links).where(
            login_links.c.email == e, login_links.c.created_at > now - timedelta(hours=1))).scalar_one()
        if recent >= LINKS_PER_HOUR:
            raise AuthError("Too many sign-in links requested. Try again in an hour.")
        token = secrets.token_urlsafe(32)
        c.execute(login_links.insert().values(token_hash=_hash(token), email=e, created_at=now,
                                              expires_at=now + LINK_TTL, used=False))
    return token


def _seed_owner(email: str) -> dict[str, Any]:
    if email != os.getenv("OWNER_EMAIL", "").strip().lower():
        return {}
    try:
        from config_loader import load_config, portfolio_tickers_from_config

        cfg = load_config()
        held = clean_tickers(list(portfolio_tickers_from_config(cfg)), MAX_HOLDINGS)
        watch = clean_tickers([t for t in (cfg.get("watchlist") or []) if str(t).upper() not in held])
        return {"watchlist": json.dumps(watch), "holdings": json.dumps([{"ticker": t} for t in held])}
    except Exception:
        return {}


def redeem_login_link(token: str) -> tuple[str, dict]:
    """Exchange a one-time link token for (session_token, user)."""
    now = _now()
    with engine().begin() as c:
        row = c.execute(select(login_links).where(login_links.c.token_hash == _hash(token or ""))).first()
        if not row or row.used or _aware(row.expires_at) < now:
            raise AuthError("This sign-in link has expired or was already used. Request a new one.")
        c.execute(update(login_links).where(login_links.c.token_hash == row.token_hash).values(used=True))
        u = c.execute(select(users).where(users.c.email == row.email)).first()
        if not u:
            vals = {"watchlist": "[]", "holdings": "[]", **_seed_owner(row.email)}
            c.execute(users.insert().values(email=row.email, created_at=now, email_brief=True, **vals))
            u = c.execute(select(users).where(users.c.email == row.email)).first()
        session = secrets.token_urlsafe(32)
        c.execute(sessions.insert().values(token_hash=_hash(session), user_id=u.id, expires_at=now + SESSION_TTL))
        c.execute(sessions.delete().where(sessions.c.expires_at < now))
        c.execute(login_links.delete().where(login_links.c.expires_at < now - timedelta(days=1)))
    return session, _public(u)


def _public(u: Any) -> dict:
    return {"email": u.email, "watchlist": json.loads(u.watchlist or "[]"), "holdings": json.loads(u.holdings or "[]"),
            "email_brief": bool(u.email_brief)}


def user_for_session(token: str | None) -> dict | None:
    if not token:
        return None
    with engine().connect() as c:
        s = c.execute(select(sessions).where(sessions.c.token_hash == _hash(token))).first()
        if not s or _aware(s.expires_at) < _now():
            return None
        u = c.execute(select(users).where(users.c.id == s.user_id)).first()
    return {"id": u.id, **_public(u)} if u else None


def end_session(token: str | None) -> None:
    if token:
        with engine().begin() as c:
            c.execute(sessions.delete().where(sessions.c.token_hash == _hash(token)))


def update_user(user_id: int, *, watchlist: list | None = None, holdings: list | None = None,
                email_brief: bool | None = None) -> dict:
    vals: dict[str, Any] = {}
    if watchlist is not None:
        vals["watchlist"] = json.dumps(clean_tickers(watchlist))
    if holdings is not None:
        vals["holdings"] = json.dumps(clean_holdings(holdings))
    if email_brief is not None:
        vals["email_brief"] = bool(email_brief)
    with engine().begin() as c:
        if vals:
            c.execute(update(users).where(users.c.id == user_id).values(**vals))
        u = c.execute(select(users).where(users.c.id == user_id)).first()
    return _public(u)


def brief_recipients() -> list[dict]:
    with engine().connect() as c:
        rows = c.execute(select(users).where(users.c.email_brief.is_(True))).all()
    return [{"id": u.id, "last_brief": u.last_brief, **_public(u)} for u in rows]


def mark_brief_sent(user_id: int, as_of: str) -> None:
    with engine().begin() as c:
        c.execute(update(users).where(users.c.id == user_id).values(last_brief=as_of))
