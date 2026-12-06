"""Email sign-in links and per-user watchlist/holdings. Same-for-everyone calls; no personal sizing."""
from __future__ import annotations

import logging
from typing import Any

from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel

logger = logging.getLogger("api.accounts")
router = APIRouter()


class LinkBody(BaseModel):
    email: str


class VerifyBody(BaseModel):
    token: str


class MeBody(BaseModel):
    watchlist: list[str] | None = None
    holdings: list[Any] | None = None
    email_brief: bool | None = None


def _token(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip() or None
    return None


def _user(authorization: str | None) -> dict:
    from accounts.store import user_for_session

    u = user_for_session(_token(authorization))
    if not u:
        raise HTTPException(status_code=401, detail="Sign in again.")
    return u


@router.post("/auth/request-link")
def request_link(body: LinkBody) -> dict[str, Any]:
    from accounts.mailer import send_login_link
    from accounts.store import AuthError, create_login_link, normalize_email

    try:
        email = normalize_email(body.email)
        token = create_login_link(email)
    except AuthError as e:
        raise HTTPException(status_code=400, detail=str(e))
    send_login_link(email, token)
    return {"ok": True}


@router.post("/auth/verify")
def verify(body: VerifyBody) -> dict[str, Any]:
    from accounts.store import AuthError, redeem_login_link

    try:
        session, user = redeem_login_link(body.token)
    except AuthError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return {"session": session, "user": user}


@router.post("/auth/logout")
def logout(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    from accounts.store import end_session

    end_session(_token(authorization))
    return {"ok": True}


@router.get("/me")
def me(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    u = _user(authorization)
    u.pop("id", None)
    return u


@router.post("/me")
def update_me(body: MeBody, authorization: str | None = Header(default=None)) -> dict[str, Any]:
    from accounts.store import update_user

    u = _user(authorization)
    return update_user(u["id"], watchlist=body.watchlist, holdings=body.holdings, email_brief=body.email_brief)


@router.get("/me/brief")
def my_brief(authorization: str | None = Header(default=None)) -> dict[str, Any]:
    from signals.agent_brief import build_brief, user_sets

    u = _user(authorization)
    watch, held = user_sets(u)
    return build_brief({}, watch=watch, held=held, save=False)
