from fastapi import FastAPI
from fastapi.testclient import TestClient


def _client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATA_ROOT", str(tmp_path))
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    from api.routers import accounts

    app = FastAPI()
    app.include_router(accounts.router, prefix="/api")
    return TestClient(app)


def test_link_login_profile_logout(tmp_path, monkeypatch):
    import accounts.store as st

    c = _client(tmp_path, monkeypatch)
    tok = st.create_login_link("User@Example.com")
    r = c.post("/api/auth/verify", json={"token": tok})
    assert r.status_code == 200 and r.json()["user"]["email"] == "user@example.com"
    assert c.post("/api/auth/verify", json={"token": tok}).status_code == 400  # one-time
    h = {"Authorization": f"Bearer {r.json()['session']}"}
    me = c.post("/api/me", json={"watchlist": ["aapl", "bad ticker!", "AAPL", "brk-b"],
                                 "holdings": [{"ticker": "amzn", "shares": "10"}]}, headers=h).json()
    assert me["watchlist"] == ["AAPL", "BRK-B"]
    assert me["holdings"] == [{"ticker": "AMZN", "shares": 10.0}]
    assert c.get("/api/me", headers={"Authorization": "Bearer nope"}).status_code == 401
    c.post("/api/auth/logout", headers=h)
    assert c.get("/api/me", headers=h).status_code == 401


def test_rate_limit_and_bad_email(tmp_path, monkeypatch):
    c = _client(tmp_path, monkeypatch)
    assert c.post("/api/auth/request-link", json={"email": "nope"}).status_code == 400
    for _ in range(5):
        assert c.post("/api/auth/request-link", json={"email": "a@b.co"}).status_code == 200
    assert c.post("/api/auth/request-link", json={"email": "a@b.co"}).status_code == 400


def test_user_brief_uses_own_list():
    from signals.agent_brief import user_sets

    w, h = user_sets({"watchlist": ["aapl"], "holdings": [{"ticker": "msft"}]})
    assert w == {"AAPL", "MSFT"} and h == {"MSFT"}


def test_smtp_fallback(monkeypatch):
    import accounts.mailer as m

    sent = {}

    class FakeSMTP:
        def __init__(self, host, port, timeout=None):
            sent["host"] = host

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def starttls(self):
            pass

        def login(self, u, p):
            sent["user"] = u

        def sendmail(self, frm, to, body):
            sent["to"] = to

    monkeypatch.delenv("RESEND_API_KEY", raising=False)
    monkeypatch.delenv("SMTP_USER", raising=False)
    monkeypatch.setenv("SMTP_USERNAME", "me@gmail.com")
    monkeypatch.setenv("SMTP_PASSWORD", "x")
    monkeypatch.setattr(m.smtplib, "SMTP", FakeSMTP)
    assert m.send_email("a@b.co", "s", "t")
    assert sent == {"host": "smtp.gmail.com", "user": "me@gmail.com", "to": ["a@b.co"]}
