"""Small PostgreSQL storage adapter for production deployments.

The application intentionally keeps JSON storage as the default local mode.
Set DATABASE_URL to use this adapter. Existing JSON files are never imported
or changed automatically.
"""

from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import os
import uuid




DEFAULT_WORKSPACE_PRODUCTS = (
    {"id": "P001", "name": "Notebook", "price": 50.00, "quantity": 100},
    {"id": "P002", "name": "Blue Pen", "price": 10.00, "quantity": 200},
    {"id": "P003", "name": "Pencil", "price": 5.00, "quantity": 150},
    {"id": "P004", "name": "Eraser", "price": 5.00, "quantity": 80},
    {"id": "P005", "name": "Geometry Box", "price": 120.00, "quantity": 30},
)

class DatabaseError(RuntimeError):
    """Raised when the configured database cannot serve a request."""


class DatabaseConflictError(DatabaseError):
    """Raised when a database uniqueness constraint is violated."""


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS products (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    price NUMERIC(12, 2) NOT NULL CHECK (price >= 0),
    quantity INTEGER NOT NULL CHECK (quantity >= 0),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS sales (
    bill_id TEXT PRIMARY KEY,
    idempotency_key TEXT NOT NULL UNIQUE,
    sale_timestamp TIMESTAMPTZ NOT NULL,
    payment_method TEXT NOT NULL CHECK (payment_method IN ('Cash', 'UPI')),
    subtotal NUMERIC(12, 2) NOT NULL CHECK (subtotal >= 0),
    discount_type TEXT NOT NULL CHECK (discount_type IN ('percentage', 'fixed')),
    discount_value NUMERIC(12, 2) NOT NULL CHECK (discount_value >= 0),
    discount_amount NUMERIC(12, 2) NOT NULL CHECK (discount_amount >= 0),
    total NUMERIC(12, 2) NOT NULL CHECK (total >= 0)
);

CREATE TABLE IF NOT EXISTS sale_items (
    id BIGSERIAL PRIMARY KEY,
    bill_id TEXT NOT NULL REFERENCES sales(bill_id) ON DELETE CASCADE,
    product_id TEXT NOT NULL,
    product_name TEXT NOT NULL,
    unit_price NUMERIC(12, 2) NOT NULL CHECK (unit_price >= 0),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    line_total NUMERIC(12, 2) NOT NULL CHECK (line_total >= 0)
);

CREATE INDEX IF NOT EXISTS sale_items_bill_id_idx ON sale_items (bill_id);
CREATE INDEX IF NOT EXISTS sales_timestamp_idx ON sales (sale_timestamp DESC);
"""



MIGRATIONS = (
    (
        1,
        "Initial products and sales schema",
        SCHEMA_SQL,
    ),
    (
        2,
        "Persistent admin login throttling",
        """CREATE TABLE IF NOT EXISTS login_attempts (
    key_digest TEXT PRIMARY KEY,
    attempts INTEGER NOT NULL CHECK (attempts > 0),
    window_started_at TIMESTAMPTZ NOT NULL
);""",
    ),
    (
        3,
        "Persistent customer accounts",
        """CREATE TABLE IF NOT EXISTS customer_accounts (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL CHECK (char_length(name) BETWEEN 1 AND 100),
    email TEXT NOT NULL UNIQUE,
    password_hash TEXT NOT NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS customer_accounts_created_at_idx
    ON customer_accounts (created_at DESC);""",
    ),
    (
        4,
        "Workspace ownership foundation with protected legacy data",
        """CREATE TABLE IF NOT EXISTS workspaces (
    id TEXT PRIMARY KEY,
    owner_account_id TEXT UNIQUE REFERENCES customer_accounts(id) ON DELETE RESTRICT,
    workspace_type TEXT NOT NULL CHECK (workspace_type IN ('account', 'legacy')),
    created_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
);

INSERT INTO workspaces (id, owner_account_id, workspace_type)
VALUES ('legacy-admin', NULL, 'legacy')
ON CONFLICT (id) DO NOTHING;

ALTER TABLE customer_accounts
    ADD COLUMN IF NOT EXISTS workspace_id TEXT;

UPDATE customer_accounts
SET workspace_id = id
WHERE workspace_id IS NULL;

INSERT INTO workspaces (id, owner_account_id, workspace_type)
SELECT id, id, 'account'
FROM customer_accounts
ON CONFLICT (id) DO NOTHING;

ALTER TABLE customer_accounts
    ALTER COLUMN workspace_id SET NOT NULL;

ALTER TABLE customer_accounts
    ADD CONSTRAINT customer_accounts_workspace_fk
    FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE RESTRICT;

ALTER TABLE products
    ADD COLUMN IF NOT EXISTS workspace_id TEXT;

UPDATE products SET workspace_id = 'legacy-admin'
WHERE workspace_id IS NULL;

ALTER TABLE products
    ALTER COLUMN workspace_id SET DEFAULT 'legacy-admin',
    ALTER COLUMN workspace_id SET NOT NULL;

ALTER TABLE products
    DROP CONSTRAINT IF EXISTS products_pkey;

ALTER TABLE products
    ADD CONSTRAINT products_pkey PRIMARY KEY (workspace_id, id);

CREATE INDEX IF NOT EXISTS products_workspace_id_idx
    ON products (workspace_id);

ALTER TABLE sales
    ADD COLUMN IF NOT EXISTS workspace_id TEXT;

UPDATE sales SET workspace_id = 'legacy-admin'
WHERE workspace_id IS NULL;

ALTER TABLE sales
    ALTER COLUMN workspace_id SET DEFAULT 'legacy-admin',
    ALTER COLUMN workspace_id SET NOT NULL;

ALTER TABLE sales
    DROP CONSTRAINT IF EXISTS sales_idempotency_key_key;

CREATE UNIQUE INDEX IF NOT EXISTS sales_workspace_id_idempotency_uidx
    ON sales (workspace_id, idempotency_key);

CREATE UNIQUE INDEX IF NOT EXISTS sales_workspace_id_bill_id_uidx
    ON sales (workspace_id, bill_id);

CREATE INDEX IF NOT EXISTS sales_workspace_id_timestamp_idx
    ON sales (workspace_id, sale_timestamp DESC);

ALTER TABLE sale_items
    ADD COLUMN IF NOT EXISTS workspace_id TEXT;

UPDATE sale_items AS item
SET workspace_id = sale.workspace_id
FROM sales AS sale
WHERE item.bill_id = sale.bill_id
  AND item.workspace_id IS NULL;

ALTER TABLE sale_items
    ALTER COLUMN workspace_id SET DEFAULT 'legacy-admin',
    ALTER COLUMN workspace_id SET NOT NULL;

CREATE INDEX IF NOT EXISTS sale_items_workspace_id_bill_id_idx
    ON sale_items (workspace_id, bill_id);

ALTER TABLE sale_items
    ADD CONSTRAINT sale_items_workspace_bill_fk
    FOREIGN KEY (workspace_id, bill_id)
    REFERENCES sales (workspace_id, bill_id) ON DELETE CASCADE;

ALTER TABLE products
    ADD CONSTRAINT products_workspace_fk
    FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE RESTRICT;

ALTER TABLE sales
    ADD CONSTRAINT sales_workspace_fk
    FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE RESTRICT;

ALTER TABLE sale_items
    ADD CONSTRAINT sale_items_workspace_fk
    FOREIGN KEY (workspace_id) REFERENCES workspaces(id) ON DELETE RESTRICT;""",
    ),
    (
        5,
        "Seed starter inventory for every customer workspace",
        """INSERT INTO products (workspace_id, id, name, price, quantity)
SELECT account.workspace_id, starter.id, starter.name, starter.price, starter.quantity
FROM customer_accounts AS account
CROSS JOIN (VALUES
    ('P001', 'Notebook', 50.00::NUMERIC, 100),
    ('P002', 'Blue Pen', 10.00::NUMERIC, 200),
    ('P003', 'Pencil', 5.00::NUMERIC, 150),
    ('P004', 'Eraser', 5.00::NUMERIC, 80),
    ('P005', 'Geometry Box', 120.00::NUMERIC, 30)
) AS starter(id, name, price, quantity)
ON CONFLICT (workspace_id, id) DO NOTHING;""",
    ),
    (
        6,
        "Track successful customer sign-ins",
        """ALTER TABLE customer_accounts
    ADD COLUMN IF NOT EXISTS last_login_at TIMESTAMPTZ;""",
    ),
    (7, "Enforce ownership, sale references and versioned inventory", """
ALTER TABLE products ADD COLUMN revision BIGINT NOT NULL DEFAULT 1,
    ADD COLUMN archived BOOLEAN NOT NULL DEFAULT false;
ALTER TABLE customer_accounts ADD COLUMN session_version INTEGER NOT NULL DEFAULT 1,
    ADD CONSTRAINT customer_workspace_unique UNIQUE (workspace_id),
    ADD CONSTRAINT private_workspace_only CHECK (workspace_id <> 'legacy-admin');
ALTER TABLE workspaces
    ADD CONSTRAINT workspace_owner_pair UNIQUE (id, owner_account_id),
    ADD CONSTRAINT legacy_identity CHECK (
        (id = 'legacy-admin' AND workspace_type = 'legacy' AND owner_account_id IS NULL)
        OR (id <> 'legacy-admin' AND workspace_type = 'account')
    );
ALTER TABLE customer_accounts ADD CONSTRAINT account_matches_owner
    FOREIGN KEY (workspace_id, id) REFERENCES workspaces(id, owner_account_id)
    DEFERRABLE INITIALLY DEFERRED;
ALTER TABLE sale_items ADD CONSTRAINT sale_items_workspace_product_fk
    FOREIGN KEY (workspace_id, product_id) REFERENCES products(workspace_id, id)
    ON DELETE RESTRICT;
CREATE INDEX sale_items_workspace_product_idx ON sale_items(workspace_id, product_id);
CREATE INDEX login_attempt_window_idx ON login_attempts(window_started_at);
CREATE TABLE stock_adjustments (
    id BIGSERIAL PRIMARY KEY, workspace_id TEXT NOT NULL, product_id TEXT NOT NULL,
    quantity_before INTEGER NOT NULL, quantity_after INTEGER NOT NULL,
    changed_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (workspace_id, product_id) REFERENCES products(workspace_id, id)
);
CREATE INDEX adjustment_product_idx ON stock_adjustments(workspace_id, product_id);
ALTER TABLE sales ADD CONSTRAINT valid_bill_totals CHECK (
    total = subtotal - discount_amount AND (discount_type <> 'percentage' OR discount_value <= 100)
);
ALTER TABLE sale_items ADD CONSTRAINT valid_line_total CHECK (line_total = unit_price * quantity);
CREATE FUNCTION desk_validate_owner() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM workspaces w WHERE w.id=NEW.id AND w.workspace_type='account'
               AND NOT EXISTS (SELECT 1 FROM customer_accounts a
                               WHERE a.id=w.owner_account_id AND a.workspace_id=w.id)) THEN
        RAISE EXCEPTION 'Workspace needs a matching account' USING ERRCODE = '23514';
    END IF;
    RETURN NULL;
END;
$$;
CREATE CONSTRAINT TRIGGER desk_workspace_owner
    AFTER INSERT OR UPDATE ON workspaces DEFERRABLE INITIALLY DEFERRED
    FOR EACH ROW EXECUTE FUNCTION desk_validate_owner();
CREATE TABLE desk_sessions (
    token_digest TEXT PRIMARY KEY,
    customer_id TEXT REFERENCES customer_accounts(id) ON DELETE CASCADE,
    session_version INTEGER NOT NULL,
    expires_at TIMESTAMPTZ NOT NULL
);
CREATE INDEX desk_sessions_expiry_idx ON desk_sessions(expires_at);
CREATE INDEX desk_sessions_customer_idx ON desk_sessions(customer_id);
CREATE INDEX customer_accounts_directory_idx ON customer_accounts(created_at DESC, email);
ALTER TABLE products ALTER COLUMN workspace_id DROP DEFAULT;
ALTER TABLE sales ALTER COLUMN workspace_id DROP DEFAULT;
ALTER TABLE sale_items ALTER COLUMN workspace_id DROP DEFAULT;
"""),
)

MIGRATION_LOCK_ID = 731948205


def check_replay(data, sale):
    """Treat the persisted line snapshots as the canonical checkout request."""
    try:
        rows = data["items"]
        discount = data.get("discount", {"type": "percentage", "value": 0})
        original = {row["product_id"]: row for row in sale["items"]}
        identical = (
            len(rows) == len(original)
            and len({item["id"] for item in rows}) == len(rows)
            and all(type(item["quantity"]) is int
                    and item["quantity"] == original[item["id"]]["quantity"]
                    and ("expected_price" not in item or
                         Decimal(str(item["expected_price"])) == Decimal(str(original[item["id"]]["unit_price"])))
                    for item in rows)
            and data["payment_method"] == sale["payment_method"]
            and discount["type"] == sale["discount_type"]
            and Decimal(str(discount["value"])) == Decimal(str(sale["discount_value"]))
        )
    except (KeyError, TypeError, InvalidOperation, ValueError):
        identical = False
    if not identical:
        raise DatabaseConflictError("Checkout key already used for a different bill")
    return {"message": "Bill already finalized", "bill": sale, "duplicate": True}


def check_price(item, price):
    if "expected_price" in item:
        expected = item["expected_price"]
        if type(expected) not in (int, float) or Decimal(str(expected)) != price:
            raise DatabaseConflictError("Price changed. Refresh the cart and confirm the new price.")



class PostgresStore:
    def __init__(self, database_url=None):
        self.database_url = database_url or os.environ.get("DATABASE_URL")

    def _connect(self):
        database_url = self.database_url or os.environ.get("DATABASE_URL")

        if not database_url:
            raise DatabaseError("DATABASE_URL is not configured")

        try:
            import psycopg
            from psycopg.rows import dict_row
        except ImportError as error:
            raise DatabaseError(
                "psycopg is required when DATABASE_URL is configured"
            ) from error

        try:
            try:
                connect_timeout = int(os.environ.get("DB_CONNECT_TIMEOUT", "5"))
            except (TypeError, ValueError):
                connect_timeout = 5
            connect_timeout = max(1, min(connect_timeout, 15))

            return psycopg.connect(
                database_url,
                row_factory=dict_row,
                connect_timeout=connect_timeout
            )
        except Exception as error:  # psycopg errors vary by server/config.
            raise DatabaseError("Unable to connect to the database") from error

    def _connection(self):
        """Open a request connection without running schema DDL."""
        return self._connect()

    def migrate(self):
        """Apply pending, versioned schema migrations explicitly.

        Safe to run more than once. A PostgreSQL advisory transaction lock
        serializes concurrent migration commands across deployment instances.
        """
        connection = self._connect()

        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT pg_advisory_xact_lock(%s)",
                    (MIGRATION_LOCK_ID,)
                )
                cursor.execute(
                    """
                    CREATE TABLE IF NOT EXISTS schema_migrations (
                        version INTEGER PRIMARY KEY,
                        description TEXT NOT NULL,
                        applied_at TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP
                    )
                    """
                )
                cursor.execute("SELECT version FROM schema_migrations")
                applied_versions = {row["version"] for row in cursor.fetchall()}

                newly_applied = []
                for version, description, migration_sql in MIGRATIONS:
                    if version in applied_versions:
                        continue

                    cursor.execute(migration_sql)
                    cursor.execute(
                        """
                        INSERT INTO schema_migrations (version, description)
                        VALUES (%s, %s)
                        """,
                        (version, description)
                    )
                    newly_applied.append(version)

            connection.commit()
            return newly_applied
        except Exception as error:
            connection.rollback()
            raise DatabaseError("Unable to apply database migrations") from error
        finally:
            connection.close()

    def get_login_throttle(self, key_digest):
        return self.throttle_buckets([key_digest]).get(key_digest)

    def throttle_buckets(self, keys):
        connection = self._connection()

        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT key_digest, attempts,
                           GREATEST(
                               0,
                               CEIL(EXTRACT(EPOCH FROM (
                                   window_started_at
                                   + INTERVAL '15 minutes'
                                   - CURRENT_TIMESTAMP
                               )))
                           )::INTEGER AS retry_after
                    FROM login_attempts
                    WHERE key_digest = ANY(%s)
                      AND window_started_at > CURRENT_TIMESTAMP - INTERVAL '15 minutes'
                    """,
                    (keys,)
                )
                return {row["key_digest"]: row for row in cursor.fetchall()}
        except Exception as error:
            connection.rollback()
            raise DatabaseError("Unable to check login attempt limit") from error
        finally:
            connection.close()

    def record_login_failure(self, key_digest):
        connection = self._connection()

        try:
            with connection.cursor() as cursor:
                cursor.execute("""
                    DELETE FROM login_attempts WHERE key_digest IN (
                        SELECT key_digest FROM login_attempts
                        WHERE window_started_at < CURRENT_TIMESTAMP - INTERVAL '1 day'
                        LIMIT 200 FOR UPDATE SKIP LOCKED
                    )
                """)
                cursor.execute(
                    """
                    INSERT INTO login_attempts (
                        key_digest, attempts, window_started_at
                    )
                    VALUES (%s, 1, CURRENT_TIMESTAMP)
                    ON CONFLICT (key_digest) DO UPDATE
                    SET attempts = CASE
                            WHEN login_attempts.window_started_at
                                 <= CURRENT_TIMESTAMP - INTERVAL '15 minutes'
                            THEN 1
                            ELSE login_attempts.attempts + 1
                        END,
                        window_started_at = CASE
                            WHEN login_attempts.window_started_at
                                 <= CURRENT_TIMESTAMP - INTERVAL '15 minutes'
                            THEN CURRENT_TIMESTAMP
                            ELSE login_attempts.window_started_at
                        END
                    RETURNING attempts,
                              GREATEST(
                                  1,
                                  CEIL(EXTRACT(EPOCH FROM (
                                      window_started_at
                                      + INTERVAL '15 minutes'
                                      - CURRENT_TIMESTAMP
                                  )))
                              )::INTEGER AS retry_after
                    """,
                    (key_digest,)
                )
                result = cursor.fetchone()
            connection.commit()
            return result
        except Exception as error:
            connection.rollback()
            raise DatabaseError("Unable to record login attempt") from error
        finally:
            connection.close()

    def clear_login_attempts(self, key_digest):
        connection = self._connection()

        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "DELETE FROM login_attempts WHERE key_digest = %s",
                    (key_digest,)
                )
            connection.commit()
        except Exception as error:
            connection.rollback()
            raise DatabaseError("Unable to clear login attempts") from error
        finally:
            connection.close()

    @staticmethod
    def _money(value):
        try:
            amount = Decimal(str(value))
        except (InvalidOperation, ValueError, TypeError) as error:
            raise DatabaseError("Invalid monetary value in database") from error

        if not amount.is_finite() or amount < 0:
            raise DatabaseError("Invalid monetary value in database")

        return amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    @staticmethod
    def _sale_from_row(cursor, sale_row, workspace_id, item_rows=None):
        if item_rows is None:
            cursor.execute(
                """
                SELECT product_id, product_name, unit_price, quantity, line_total
                FROM sale_items
                WHERE workspace_id = %s AND bill_id = %s
                ORDER BY id
                """,
                (workspace_id, sale_row["bill_id"])
            )
            item_rows = cursor.fetchall()

        return {
            "bill_id": sale_row["bill_id"],
            "timestamp": sale_row["sale_timestamp"].isoformat(timespec="seconds"),
            "payment_method": sale_row["payment_method"],
            "idempotency_key": sale_row["idempotency_key"],
            "items": [
                {
                    "product_id": item["product_id"],
                    "product_name": item["product_name"],
                    "unit_price": str(PostgresStore._money(item["unit_price"])),
                    "quantity": item["quantity"],
                    "line_total": str(PostgresStore._money(item["line_total"])),
                } for item in item_rows
            ],
            "subtotal": str(PostgresStore._money(sale_row["subtotal"])),
            "discount_type": sale_row["discount_type"],
            "discount_value": str(PostgresStore._money(sale_row["discount_value"])),
            "discount_amount": str(PostgresStore._money(sale_row["discount_amount"])),
            "total": str(PostgresStore._money(sale_row["total"])),
        }

    def list_products(self, workspace_id, product_ids=None):
        connection = self._connection()
        try:
            with connection.cursor() as cursor:
                sql = ("SELECT id, name, price, quantity, revision FROM products "
                       "WHERE workspace_id = %s AND NOT archived")
                params = [workspace_id]
                if product_ids is not None:
                    sql += " AND id = ANY(%s)"
                    params.append(product_ids)
                cursor.execute(sql + " ORDER BY id", params)
                return [{**row, "price": float(row["price"])} for row in cursor.fetchall()]
        except Exception as error:
            raise DatabaseError("Unable to load products") from error
        finally:
            connection.close()

    def add_product(self, product, workspace_id):
        connection = self._connection()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "INSERT INTO products (workspace_id, id, name, price, quantity) VALUES (%s, %s, %s, %s, %s)",
                    (workspace_id, product["id"], product["name"], product["price"], product["quantity"])
                )
            connection.commit()
        except Exception as error:
            connection.rollback()
            if error.__class__.__name__ == "UniqueViolation":
                raise DatabaseConflictError("Product ID already exists") from error
            raise DatabaseError("Unable to save product") from error
        finally:
            connection.close()

    def update_product(self, product, workspace_id):
        connection = self._connection()
        try:
            with connection.cursor() as cursor:
                key = (workspace_id, product["id"])
                cursor.execute("""SELECT revision, quantity FROM products
                    WHERE workspace_id = %s AND id = %s AND NOT archived FOR UPDATE""", key)
                old = cursor.fetchone()
                if not old:
                    return False
                if old["revision"] != product["revision"]:
                    raise DatabaseConflictError("Stock or product changed. Reload before saving.")
                cursor.execute("""UPDATE products SET name=%s, price=%s, quantity=%s,
                    revision=revision+1, updated_at=CURRENT_TIMESTAMP
                    WHERE workspace_id=%s AND id=%s RETURNING revision""",
                    (product["name"], product["price"], product["quantity"], *key))
                product["revision"] = cursor.fetchone()["revision"]
                if old["quantity"] != product["quantity"]:
                    cursor.execute("""INSERT INTO stock_adjustments
                        (workspace_id, product_id, quantity_before, quantity_after)
                        VALUES (%s,%s,%s,%s)""", (*key, old["quantity"], product["quantity"]))
            connection.commit()
            return True
        except DatabaseConflictError:
            connection.rollback()
            raise
        except Exception as error:
            connection.rollback()
            raise DatabaseError("Unable to update product") from error
        finally:
            connection.close()

    def delete_product(self, product_id, workspace_id):
        # Archive IDs permanently so historical lines cannot refer to a replacement product.
        connection = self._connection()
        try:
            with connection.cursor() as cursor:
                cursor.execute("""UPDATE products SET archived=true, revision=revision+1,
                    updated_at=CURRENT_TIMESTAMP WHERE workspace_id=%s AND id=%s
                    AND NOT archived RETURNING id, name, price, quantity""",
                    (workspace_id, product_id))
                row = cursor.fetchone()
            connection.commit()
            return {**row, "price": float(row["price"])} if row else None
        except Exception as error:
            connection.rollback()
            raise DatabaseError("Unable to archive product") from error
        finally:
            connection.close()

    def list_sales(self, workspace_id, page=1, page_size=50):
        page = max(1, int(page))
        page_size = max(1, min(int(page_size), 100))
        offset = (page - 1) * page_size
        connection = self._connection()
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT COUNT(*) AS total FROM sales WHERE workspace_id = %s", (workspace_id,))
                total = cursor.fetchone()["total"]
                cursor.execute(
                    "SELECT * FROM sales WHERE workspace_id = %s ORDER BY sale_timestamp DESC, bill_id DESC LIMIT %s OFFSET %s",
                    (workspace_id, page_size, offset)
                )
                rows = cursor.fetchall()
                items_by_bill = {row["bill_id"]: [] for row in rows}
                if rows:
                    bill_ids = list(items_by_bill)
                    placeholders = ", ".join(["%s"] * len(bill_ids))
                    cursor.execute(
                        f"""SELECT bill_id, product_id, product_name, unit_price, quantity, line_total
                            FROM sale_items WHERE workspace_id = %s AND bill_id IN ({placeholders})
                            ORDER BY bill_id, id""",
                        (workspace_id, *bill_ids)
                    )
                    for item in cursor.fetchall():
                        items_by_bill[item["bill_id"]].append(item)
                return {
                    "sales": [self._sale_from_row(cursor, row, workspace_id, items_by_bill[row["bill_id"]]) for row in rows],
                    "total": total,
                }
        except Exception as error:
            raise DatabaseError("Unable to load sales") from error
        finally:
            connection.close()

    def dashboard(self, workspace_id):
        connection = self._connection()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """SELECT COUNT(*) AS product_count,
                              COUNT(*) FILTER (WHERE quantity <= 10) AS low_stock_count,
                              COALESCE(SUM(quantity), 0) AS total_units_in_stock
                       FROM products WHERE workspace_id = %s AND NOT archived""", (workspace_id,)
                )
                inventory = cursor.fetchone()
                cursor.execute(
                    "SELECT COUNT(*) AS sale_count, COALESCE(SUM(total), 0) AS total_sales FROM sales WHERE workspace_id = %s",
                    (workspace_id,)
                )
                summary = cursor.fetchone()
                cursor.execute("SELECT COALESCE(SUM(quantity), 0) AS total_units_sold FROM sale_items WHERE workspace_id = %s", (workspace_id,))
                units = cursor.fetchone()
            return {
                "product_count": inventory["product_count"],
                "low_stock_count": inventory["low_stock_count"],
                "total_units_in_stock": inventory["total_units_in_stock"],
                "sale_count": summary["sale_count"],
                "total_units_sold": units["total_units_sold"],
                "total_sales": str(self._money(summary["total_sales"])),
            }
        except Exception as error:
            raise DatabaseError("Unable to load dashboard") from error
        finally:
            connection.close()



    def create_customer(self, customer):
        connection = self._connection()
        try:
            with connection.cursor() as cursor:
                # Insert the workspace first without its owner to satisfy the
                # circular account/workspace foreign keys during registration.
                cursor.execute(
                    """
                    INSERT INTO workspaces (id, owner_account_id, workspace_type)
                    VALUES (%s, NULL, 'account')
                    """,
                    (customer["id"],)
                )
                cursor.execute(
                    """
                    INSERT INTO customer_accounts (
                        id, name, email, password_hash, workspace_id
                    )
                    VALUES (%s, %s, %s, %s, %s)
                    """,
                    (
                        customer["id"],
                        customer["name"],
                        customer["email"],
                        customer["password_hash"],
                        customer["id"],
                    )
                )
                cursor.execute(
                    """
                    UPDATE workspaces
                    SET owner_account_id = %s
                    WHERE id = %s AND owner_account_id IS NULL
                    """,
                    (customer["id"], customer["id"])
                )
                for product in DEFAULT_WORKSPACE_PRODUCTS:
                    cursor.execute(
                        """
                        INSERT INTO products (workspace_id, id, name, price, quantity)
                        VALUES (%s, %s, %s, %s, %s)
                        ON CONFLICT (workspace_id, id) DO NOTHING
                        """,
                        (customer["id"], product["id"], product["name"], product["price"], product["quantity"])
                    )
            connection.commit()
        except Exception as error:
            connection.rollback()
            if error.__class__.__name__ == "UniqueViolation":
                raise DatabaseConflictError("An account with this email already exists") from error
            raise DatabaseError("Unable to create customer account") from error
        finally:
            connection.close()

    def get_customer_by_email(self, email):
        connection = self._connection()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id, name, email, password_hash, workspace_id, session_version
                    FROM customer_accounts
                    WHERE email = %s
                    """,
                    (email,)
                )
                return cursor.fetchone()
        except Exception as error:
            raise DatabaseError("Unable to find customer account") from error
        finally:
            connection.close()

    def list_customer_accounts(self, page=1, size=50):
        """Return safe customer account fields for the administrator view."""
        connection = self._connection()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT name, email, created_at, last_login_at
                    FROM customer_accounts
                    ORDER BY created_at DESC, email ASC LIMIT %s OFFSET %s
                    """, (size, (page-1)*size)
                )
                rows = cursor.fetchall()
                cursor.execute("SELECT COUNT(*) AS n FROM customer_accounts")
                return rows, cursor.fetchone()["n"]
        except Exception as error:
            raise DatabaseError("Unable to list customer accounts") from error
        finally:
            connection.close()

    def check_ready(self):
        """Exercise the columns used by sign-in and checkout without reading any rows."""
        try:
            with self._connection() as connection, connection.cursor() as cursor:
                cursor.execute("""SELECT a.last_login_at, a.session_version, p.revision, p.archived,
                                  s.expires_at, j.changed_at
                    FROM customer_accounts a, products p, desk_sessions s, stock_adjustments j
                    LIMIT 0""")
                cursor.execute("SELECT count(*) AS n FROM schema_migrations WHERE version BETWEEN 1 AND 7")
                return cursor.fetchone()["n"] == 7
        except Exception as error:
            raise DatabaseError("Database not ready") from error

    def start_session(self, digest, customer_id, version, *, sign_in=False):
        try:
            with self._connection() as connection, connection.cursor() as cursor:
                cursor.execute("""DELETE FROM desk_sessions WHERE token_digest IN (
                    SELECT token_digest FROM desk_sessions WHERE expires_at < CURRENT_TIMESTAMP
                    LIMIT 200 FOR UPDATE SKIP LOCKED)""")
                cursor.execute("""INSERT INTO desk_sessions
                    (token_digest, customer_id, session_version, expires_at)
                    VALUES (%s,%s,%s,CURRENT_TIMESTAMP + INTERVAL '8 hours')""",
                               (digest, customer_id, version))
                if sign_in and customer_id:
                    cursor.execute("""UPDATE customer_accounts SET last_login_at =
                        GREATEST(last_login_at, CURRENT_TIMESTAMP)
                        WHERE id=%s AND session_version=%s""", (customer_id, version))
                    if cursor.rowcount != 1:
                        raise DatabaseError("Account access changed")
        except Exception as error:
            raise DatabaseError("Unable to start session") from error

    def session_identity(self, digest):
        try:
            with self._connection() as connection, connection.cursor() as cursor:
                cursor.execute("""SELECT s.customer_id, a.workspace_id FROM desk_sessions s
                    LEFT JOIN customer_accounts a ON (a.id,a.session_version) =
                        (s.customer_id,s.session_version)
                    LEFT JOIN workspaces w ON (w.id,w.owner_account_id)=(a.workspace_id,a.id)
                    WHERE s.token_digest=%s AND s.expires_at > CURRENT_TIMESTAMP
                    AND (s.customer_id IS NULL OR w.workspace_type='account')""", (digest,))
                return cursor.fetchone()
        except Exception as error:
            raise DatabaseError("Unable to verify session") from error

    def end_session(self, digest):
        try:
            with self._connection() as connection, connection.cursor() as cursor:
                cursor.execute("DELETE FROM desk_sessions WHERE token_digest=%s", (digest,))
        except Exception as error:
            raise DatabaseError("Unable to end session") from error

    def get_customer_by_id(self, customer_id):
        connection = self._connection()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT a.id, a.workspace_id, a.session_version
                    FROM customer_accounts a JOIN workspaces w
                    ON (w.id,w.owner_account_id)=(a.workspace_id,a.id)
                    WHERE a.id = %s AND w.workspace_type='account'
                    """,
                    (customer_id,)
                )
                return cursor.fetchone()
        except Exception as error:
            raise DatabaseError("Unable to find customer account") from error
        finally:
            connection.close()


    def checkout(self, data, idempotency_key, calculate_discount, workspace_id):
        items = data.get("items")
        discount = data.get("discount", {"type": "percentage", "value": 0})
        payment_method = data.get("payment_method")
        if payment_method not in ("Cash", "UPI"):
            raise ValueError("Payment method must be Cash or UPI")
        if not isinstance(items, list) or not items:
            raise ValueError("At least one cart item is required")
        if not isinstance(discount, dict):
            raise ValueError("Invalid discount data")
        discount_type, discount_value = discount.get("type"), discount.get("value")
        connection = self._connection()
        try:
            with connection.cursor() as cursor:
                # Serialize retries before looking up the bill, even with no stock left.
                cursor.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))",
                               (workspace_id + ":" + idempotency_key,))
                cursor.execute("SELECT * FROM sales WHERE workspace_id = %s AND idempotency_key = %s", (workspace_id, idempotency_key))
                existing_sale = cursor.fetchone()
                if existing_sale is not None:
                    return check_replay(data, self._sale_from_row(cursor, existing_sale, workspace_id))
                quantities = {}
                for item in items:
                    if not isinstance(item, dict):
                        raise ValueError("Invalid cart item")
                    product_id, quantity = item.get("id"), item.get("quantity")
                    if not isinstance(product_id, str) or not product_id.strip():
                        raise ValueError("Invalid product ID")
                    if type(quantity) is not int or not 0 < quantity <= 2147483647:
                        raise ValueError("Quantity must be a whole number greater than zero")
                    if product_id in quantities:
                        raise ValueError("Duplicate product IDs are not allowed")
                    quantities[product_id] = quantity
                product_ids = list(quantities)
                placeholders = ", ".join(["%s"] * len(product_ids))
                cursor.execute(
                    f"SELECT id, name, price, quantity FROM products WHERE workspace_id = %s AND NOT archived AND id IN ({placeholders}) ORDER BY id FOR UPDATE",
                    (workspace_id, *product_ids)
                )
                products = {row["id"]: row for row in cursor.fetchall()}
                if len(products) != len(product_ids):
                    raise ValueError("Product not found")
                subtotal, sale_items = Decimal("0.00"), []
                for item in items:
                    product_id = item["id"]
                    product, quantity = products[product_id], quantities[product_id]
                    if quantity > product["quantity"]:
                        raise ValueError(f"Insufficient stock for {product['name']}")
                    price = self._money(product["price"])
                    check_price(item, price)
                    line_total = (price * quantity).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                    subtotal += line_total
                    sale_items.append({"product_id": product_id, "product_name": product["name"], "unit_price": str(price), "quantity": quantity, "line_total": str(line_total)})
                subtotal = subtotal.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                discount_value, discount_amount, total = calculate_discount(subtotal, discount_type, discount_value)
                bill_id, timestamp = f"BILL-{uuid.uuid4().hex[:10].upper()}", datetime.now().astimezone()
                cursor.execute(
                    """INSERT INTO sales (workspace_id, bill_id, idempotency_key, sale_timestamp, payment_method,
                       subtotal, discount_type, discount_value, discount_amount, total)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                    (workspace_id, bill_id, idempotency_key, timestamp, payment_method, subtotal, discount_type, discount_value, discount_amount, total)
                )
                for item in sale_items:
                    cursor.execute(
                        """INSERT INTO sale_items (workspace_id, bill_id, product_id, product_name, unit_price, quantity, line_total)
                           VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                        (workspace_id, bill_id, item["product_id"], item["product_name"], item["unit_price"], item["quantity"], item["line_total"])
                    )
                    cursor.execute(
                        "UPDATE products SET quantity = quantity - %s, revision=revision+1, updated_at = CURRENT_TIMESTAMP WHERE workspace_id = %s AND id = %s",
                        (item["quantity"], workspace_id, item["product_id"])
                    )
            connection.commit()
            sale_record = {"bill_id": bill_id, "timestamp": timestamp.isoformat(timespec="seconds"), "payment_method": payment_method,
                "idempotency_key": idempotency_key, "items": sale_items, "subtotal": str(subtotal), "discount_type": discount_type,
                "discount_value": str(discount_value), "discount_amount": str(discount_amount), "total": str(total)}
            return {"message": "Bill finalized successfully", "bill": sale_record}
        except (ValueError, DatabaseConflictError):
            connection.rollback()
            raise
        except Exception as error:
            connection.rollback()
            if error.__class__.__name__ == "UniqueViolation":
                raise DatabaseConflictError("A checkout with this idempotency key already exists") from error
            raise DatabaseError("Unable to complete checkout") from error
        finally:
            connection.close()




if __name__ == "__main__":
    import sys

    if len(sys.argv) != 2 or sys.argv[1] != "migrate":
        raise SystemExit("Usage: python database.py migrate")

    applied = PostgresStore().migrate()
    if applied:
        print("Applied database migration(s): " + ", ".join(map(str, applied)))
    else:
        print("Database schema is already up to date.")
