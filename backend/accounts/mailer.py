"""Transactional email via Resend (RESEND_API_KEY) or SMTP such as a Gmail App Password (SMTP_USER or SMTP_USERNAME, SMTP_PASSWORD, optional SMTP_HOST/PORT).

Without either, sign-in links go to the server log.
"""
from __future__ import annotations

import logging
import os
import smtplib
from email.mime.text import MIMEText

import requests

logger = logging.getLogger("accounts.mailer")


def app_url() -> str:
    return (os.getenv("APP_URL") or "https://thrive-alpha.up.railway.app").rstrip("/")


def configured() -> bool:
    return bool(os.getenv("RESEND_API_KEY", "").strip() or os.getenv("SMTP_PASSWORD", "").strip())


def _send_smtp(to: str, subject: str, text: str) -> bool:
    user = (os.getenv("SMTP_USER") or os.getenv("SMTP_USERNAME") or "").strip()
    password = os.getenv("SMTP_PASSWORD", "").strip()
    if not user or not password:
        return False
    sender = (os.getenv("AUTH_FROM_EMAIL") or os.getenv("SMTP_FROM") or "").strip() or f"Thrive Alpha <{user}>"
    msg = MIMEText(text, "plain")
    msg["Subject"], msg["From"], msg["To"] = subject, sender, to
    try:
        with smtplib.SMTP(os.getenv("SMTP_HOST", "smtp.gmail.com"), int(os.getenv("SMTP_PORT", "587")), timeout=20) as s:
            s.starttls()
            s.login(user, password)
            s.sendmail(user, [to], msg.as_string())
        return True
    except Exception as e:
        logger.warning("[mailer] SMTP send failed: %s", e)
        return False


def send_email(to: str, subject: str, text: str) -> bool:
    key = os.getenv("RESEND_API_KEY", "").strip()
    sender = os.getenv("AUTH_FROM_EMAIL", "").strip()
    if not key:
        if _send_smtp(to, subject, text):
            return True
        logger.warning("[mailer] no RESEND_API_KEY or SMTP_USER/SMTP_PASSWORD; email to %s not sent: %s", to, subject)
        return False
    if not sender:
        sender = "Thrive Alpha <onboarding@resend.dev>"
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
    if not ok and not configured():
        logger.warning("[mailer] dev sign-in link for %s: %s", to, link)
    return ok
