import psycopg
from decimal import Decimal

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


def test_list_sales_paginates_and_batches_items(monkeypatch):
    class FakeCursor:
        def __init__(self):
            self.queries = []
            self.rows = []

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, query, params=None):
            self.queries.append((query, params))
            if "COUNT(*) AS total" in query:
                self.rows = []
            elif "FROM sales" in query:
                self.rows = [{
                    "bill_id": "BILL-1",
                    "sale_timestamp": __import__("datetime").datetime(
                        2026, 1, 1, 10, 0
                    ),
                    "payment_method": "Cash",
                    "idempotency_key": "checkout-1",
                    "subtotal": Decimal("20.00"),
                    "discount_type": "fixed",
                    "discount_value": Decimal("0.00"),
                    "discount_amount": Decimal("0.00"),
                    "total": Decimal("20.00"),
                }]
            elif "FROM sale_items" in query:
                self.rows = [{
                    "bill_id": "BILL-1",
                    "product_id": "P001",
                    "product_name": "Notebook",
                    "unit_price": Decimal("10.00"),
                    "quantity": 2,
                    "line_total": Decimal("20.00"),
                }]

        def fetchone(self):
            if self.queries[-1][0].startswith("SELECT COUNT"):
                return {"total": 101}
            return self.rows[0]

        def fetchall(self):
            return self.rows

    class FakeConnection:
        def __init__(self):
            self.fake_cursor = FakeCursor()

        def cursor(self):
            return self.fake_cursor

        def close(self):
            pass

    connection = FakeConnection()
    store = PostgresStore("postgresql://unused")
    monkeypatch.setattr(store, "_connection", lambda: connection)

    result = store.list_sales("workspace-test", page=2, page_size=25)

    assert result["total"] == 101
    assert len(result["sales"]) == 1
    assert result["sales"][0]["bill_id"] == "BILL-1"
    assert result["sales"][0]["items"][0]["product_name"] == "Notebook"
    assert result["sales"][0]["items"][0]["quantity"] == 2
    assert len(connection.fake_cursor.queries) == 3
    assert "LIMIT %s OFFSET %s" in connection.fake_cursor.queries[1][0]
    assert connection.fake_cursor.queries[1][1] == ("workspace-test", 25, 25)
    assert "WHERE workspace_id = %s AND bill_id IN (%s)" in connection.fake_cursor.queries[2][0]
    assert connection.fake_cursor.queries[2][1] == ("workspace-test", "BILL-1")



def test_request_connection_does_not_execute_schema_ddl(monkeypatch):
    class FakeConnection:
        def __init__(self):
            self.queries = []
            self.committed = False

        def cursor(self):
            return self

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, query, params=None):
            self.queries.append(query)

        def commit(self):
            self.committed = True

    connection = FakeConnection()
    store = PostgresStore("postgresql://unused")
    monkeypatch.setattr(store, "_connect", lambda: connection)

    result = store._connection()

    assert result is connection
    assert connection.queries == []
    assert connection.committed is False


def test_migrate_applies_each_pending_version_once(monkeypatch):
    class FakeCursor:
        def __init__(self, connection):
            self.connection = connection
            self.rows = []

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, query, params=None):
            self.connection.queries.append((query, params))
            if "SELECT version FROM schema_migrations" in query:
                self.rows = [{"version": 1}]
            elif "INSERT INTO schema_migrations" in query:
                self.connection.applied.append(params[0])

        def fetchall(self):
            return self.rows

    class FakeConnection:
        def __init__(self):
            self.queries = []
            self.applied = []
            self.committed = False
            self.closed = False
            self.rolled_back = False

        def cursor(self):
            return FakeCursor(self)

        def commit(self):
            self.committed = True

        def rollback(self):
            self.rolled_back = True

        def close(self):
            self.closed = True

    connection = FakeConnection()
    store = PostgresStore("postgresql://unused")
    monkeypatch.setattr(store, "_connect", lambda: connection)

    applied = store.migrate()

    assert applied == [2, 3, 4, 5, 6, 7]
    assert connection.applied == [2, 3, 4, 5, 6, 7]
    assert connection.committed is True
    assert connection.closed is True
    assert connection.rolled_back is False
    assert any(
        "pg_advisory_xact_lock" in query
        for query, _ in connection.queries
    )
    assert any(
        "CREATE TABLE IF NOT EXISTS schema_migrations" in query
        for query, _ in connection.queries
    )


def test_migration_failure_rolls_back_and_closes_connection(monkeypatch):
    class FakeCursor:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, query, params=None):
            if "SELECT version FROM schema_migrations" in query:
                raise RuntimeError("migration read failed")

    class FakeConnection:
        def __init__(self):
            self.rolled_back = False
            self.closed = False

        def cursor(self):
            return FakeCursor()

        def commit(self):
            raise AssertionError("failed migration must not commit")

        def rollback(self):
            self.rolled_back = True

        def close(self):
            self.closed = True

    connection = FakeConnection()
    store = PostgresStore("postgresql://unused")
    monkeypatch.setattr(store, "_connect", lambda: connection)

    import pytest
    from database import DatabaseError

    with pytest.raises(DatabaseError, match="Unable to apply database migrations"):
        store.migrate()

    assert connection.rolled_back is True
    assert connection.closed is True
