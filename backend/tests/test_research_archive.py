from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.routers import research


def _client(monkeypatch, tmp_path, secret="s3cr3t"):
    monkeypatch.setenv("DATA_ROOT", str(tmp_path))
    if secret is None:
        monkeypatch.delenv("ARTICLE_INGEST_SECRET", raising=False)
    else:
        monkeypatch.setenv("ARTICLE_INGEST_SECRET", secret)
    app = FastAPI()
    app.include_router(research.router, prefix="/api")
    return TestClient(app)


def test_archive_roundtrip(monkeypatch, tmp_path):
    c = _client(monkeypatch, tmp_path)
    h = {"X-Archive-Secret": "s3cr3t"}
    r = c.put("/api/research/archive/opts.tgz", content=b"abc", headers=h)
    assert r.status_code == 200 and r.json()["size_bytes"] == 3
    assert c.get("/api/research/archive", headers=h).json()["files"] == [{"name": "opts.tgz", "size_bytes": 3}]
    assert c.get("/api/research/archive/opts.tgz", headers=h).content == b"abc"


def test_archive_requires_secret(monkeypatch, tmp_path):
    c = _client(monkeypatch, tmp_path)
    assert c.get("/api/research/archive").status_code == 403
    assert c.put("/api/research/archive/x.tgz", content=b"a", headers={"X-Archive-Secret": "no"}).status_code == 403
    c2 = _client(monkeypatch, tmp_path, secret=None)
    assert c2.get("/api/research/archive", headers={"X-Archive-Secret": ""}).status_code == 403


def test_archive_rejects_bad_names(monkeypatch, tmp_path):
    c = _client(monkeypatch, tmp_path)
    h = {"X-Archive-Secret": "s3cr3t"}
    assert c.put("/api/research/archive/.hidden", content=b"a", headers=h).status_code == 400
    assert c.get("/api/research/archive/a..b", headers=h).status_code == 400
