"""Tests de /health sustituyendo las comprobaciones reales (≈ vi.mock en Vitest)."""

from fastapi.testclient import TestClient

from app import main

client = TestClient(main.app)


def _fake(result):
    async def _f():
        return result

    return _f


def test_health_ok(monkeypatch):
    monkeypatch.setattr(main, "check_db", _fake({"ok": True, "pgvector": "0.8.0"}))
    monkeypatch.setattr(main, "check_llm", _fake({"ok": True}))
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_json_declara_utf8_tambien_en_errores(monkeypatch):
    monkeypatch.setattr(main, "check_db", _fake({"ok": True}))
    monkeypatch.setattr(main, "check_llm", _fake({"ok": True}))
    assert client.get("/health").headers["content-type"] == "application/json; charset=utf-8"
    r = client.post("/ask", json={"question": "¿Qué significa E01?"})  # sin X-Role → 401
    assert r.status_code == 401
    assert r.headers["content-type"] == "application/json; charset=utf-8"


def test_health_degraded_si_falla_db(monkeypatch):
    monkeypatch.setattr(main, "check_db", _fake({"ok": False, "error": "boom"}))
    monkeypatch.setattr(main, "check_llm", _fake({"ok": True}))
    r = client.get("/health")
    assert r.status_code == 503
    assert r.json()["checks"]["db"]["error"] == "boom"


def test_check_db_sin_postgres_no_lanza(monkeypatch):
    """Con una URL inalcanzable, check_db devuelve ok=False en vez de romper."""
    import asyncio

    monkeypatch.setenv("DATABASE_URL", "postgresql://x:x@127.0.0.1:1/x")
    main.get_settings.cache_clear()
    try:
        result = asyncio.run(main.check_db())
    finally:
        main.get_settings.cache_clear()
    assert result["ok"] is False
