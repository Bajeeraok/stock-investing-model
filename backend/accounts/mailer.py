"""Transactional email via Resend (RESEND_API_KEY + AUTH_FROM_EMAIL). Without a key, links go to the log."""
from __future__ import annotations

import logging
import os

import requests

logger = logging.getLogger("accounts.mailer")


def app_url() -> str:
    return (os.getenv("APP_URL") or "https://thrive-alpha.up.railway.app").rstrip("/")


def send_email(to: str, subject: str, text: str) -> bool:
    key = os.getenv("RESEND_API_KEY", "").strip()
    sender = os.getenv("AUTH_FROM_EMAIL", "").strip()
    if not key or not sender:
        logger.warning("[mailer] RESEND_API_KEY/AUTH_FROM_EMAIL not set; email to %s not sent: %s", to, subject)
        return False
    try:
        r = requests.post("https://api.resend.com/emails", timeout=15,
                          headers={"Authorization": f"Bearer {key}"},
                          json={"from": sender, "to": [to], "subject": subject, "text": text})
        if r.status_code >= 300:
            logger.warning("[mailer] Resend %s: %s", r.status_code, r.text[:200])
        return r.status_code < 300
    except Exception as e:
        logger.warning("[mailer] send failed: %s", e)
        return False


def send_login_link(to: str, token: str) -> bool:
    link = f"{app_url()}/login/verify?token={token}"
    ok = send_email(to, "Your Thrive Alpha sign-in link",
                    f"Tap to sign in to Thrive Alpha:\n\n{link}\n\nThe link works once and expires in 20 minutes. "
                    "If you didn't ask for it, ignore this email.")
    if not ok and not os.getenv("RESEND_API_KEY"):
        logger.warning("[mailer] dev sign-in link for %s: %s", to, link)
    return ok
