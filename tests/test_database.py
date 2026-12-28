import psycopg

from database import PostgresStore


def test_postgres_connection_uses_default_timeout(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://example")
    monkeypatch.delenv("DB_CONNECT_TIMEOUT", raising=False)
    captured = {}

    def fake_connect(database_url, **kwargs):
        captured["database_url"] = database_url
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(psycopg, "connect", fake_connect)

    PostgresStore()._connect()

    assert captured["database_url"] == "postgresql://example"
    assert captured["connect_timeout"] == 5
    assert "row_factory" in captured


def test_postgres_connection_timeout_is_bounded(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://example")
    monkeypatch.setenv("DB_CONNECT_TIMEOUT", "99")
    captured = {}

    def fake_connect(database_url, **kwargs):
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(psycopg, "connect", fake_connect)

    PostgresStore()._connect()

    assert captured["connect_timeout"] == 15


def test_invalid_postgres_connection_timeout_uses_default(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://example")
    monkeypatch.setenv("DB_CONNECT_TIMEOUT", "not-a-number")
    captured = {}

    def fake_connect(database_url, **kwargs):
        captured.update(kwargs)
        return object()

    monkeypatch.setattr(psycopg, "connect", fake_connect)

    PostgresStore()._connect()

    assert captured["connect_timeout"] == 5
