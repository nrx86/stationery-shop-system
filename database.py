"""Small PostgreSQL storage adapter for production deployments.

The application intentionally keeps JSON storage as the default local mode.
Set DATABASE_URL to use this adapter. Existing JSON files are never imported
or changed automatically.
"""

from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
import os
import uuid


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
)

MIGRATION_LOCK_ID = 731948205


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
        connection = self._connection()

        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT attempts,
                           GREATEST(
                               0,
                               CEIL(EXTRACT(EPOCH FROM (
                                   window_started_at
                                   + INTERVAL '15 minutes'
                                   - CURRENT_TIMESTAMP
                               )))
                           )::INTEGER AS retry_after
                    FROM login_attempts
                    WHERE key_digest = %s
                      AND window_started_at > CURRENT_TIMESTAMP - INTERVAL '15 minutes'
                    """,
                    (key_digest,)
                )
                row = cursor.fetchone()
                return row
        except Exception as error:
            connection.rollback()
            raise DatabaseError("Unable to check login attempt limit") from error
        finally:
            connection.close()

    def record_login_failure(self, key_digest):
        connection = self._connection()

        try:
            with connection.cursor() as cursor:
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
    def _sale_from_row(cursor, sale_row, item_rows=None):
        if item_rows is None:
            cursor.execute(
                """
                SELECT product_id, product_name, unit_price, quantity, line_total
                FROM sale_items
                WHERE bill_id = %s
                ORDER BY id
                """,
                (sale_row["bill_id"],)
            )
            item_rows = cursor.fetchall()

        return {
            "bill_id": sale_row["bill_id"],
            "timestamp": sale_row["sale_timestamp"].isoformat(
                timespec="seconds"
            ),
            "payment_method": sale_row["payment_method"],
            "idempotency_key": sale_row["idempotency_key"],
            "items": [
                {
                    "product_id": item["product_id"],
                    "product_name": item["product_name"],
                    "unit_price": str(PostgresStore._money(item["unit_price"])),
                    "quantity": item["quantity"],
                    "line_total": str(PostgresStore._money(item["line_total"])),
                }
                for item in item_rows
            ],
            "subtotal": str(PostgresStore._money(sale_row["subtotal"])),
            "discount_type": sale_row["discount_type"],
            "discount_value": str(PostgresStore._money(sale_row["discount_value"])),
            "discount_amount": str(PostgresStore._money(sale_row["discount_amount"])),
            "total": str(PostgresStore._money(sale_row["total"])),
        }

    def list_products(self):
        connection = self._connection()

        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id, name, price, quantity
                    FROM products
                    ORDER BY id
                    """
                )
                rows = cursor.fetchall()

            return [
                {
                    "id": row["id"],
                    "name": row["name"],
                    "price": float(row["price"]),
                    "quantity": row["quantity"],
                }
                for row in rows
            ]
        finally:
            connection.close()

    def add_product(self, product):
        connection = self._connection()

        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO products (id, name, price, quantity)
                    VALUES (%s, %s, %s, %s)
                    """,
                    (
                        product["id"],
                        product["name"],
                        product["price"],
                        product["quantity"],
                    )
                )
            connection.commit()
        except Exception as error:
            connection.rollback()
            if error.__class__.__name__ == "UniqueViolation":
                raise DatabaseConflictError("Product ID already exists") from error
            raise DatabaseError("Unable to save product") from error
        finally:
            connection.close()

    def update_product(self, product):
        connection = self._connection()

        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    UPDATE products
                    SET name = %s, price = %s, quantity = %s,
                        updated_at = CURRENT_TIMESTAMP
                    WHERE id = %s
                    """,
                    (
                        product["name"],
                        product["price"],
                        product["quantity"],
                        product["id"],
                    )
                )
                updated = cursor.rowcount == 1
            connection.commit()
            return updated
        except Exception as error:
            connection.rollback()
            raise DatabaseError("Unable to update product") from error
        finally:
            connection.close()

    def delete_product(self, product_id):
        connection = self._connection()

        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    DELETE FROM products
                    WHERE id = %s
                    RETURNING id, name, price, quantity
                    """,
                    (product_id,)
                )
                row = cursor.fetchone()
            connection.commit()

            if row is None:
                return None

            return {
                "id": row["id"],
                "name": row["name"],
                "price": float(row["price"]),
                "quantity": row["quantity"],
            }
        except Exception as error:
            connection.rollback()
            raise DatabaseError("Unable to delete product") from error
        finally:
            connection.close()

    def list_sales(self, page=1, page_size=50):
        page = max(1, int(page))
        page_size = max(1, min(int(page_size), 100))
        offset = (page - 1) * page_size
        connection = self._connection()

        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT COUNT(*) AS total FROM sales")
                total = cursor.fetchone()["total"]

                cursor.execute(
                    """
                    SELECT *
                    FROM sales
                    ORDER BY sale_timestamp DESC, bill_id DESC
                    LIMIT %s OFFSET %s
                    """,
                    (page_size, offset)
                )
                rows = cursor.fetchall()

                items_by_bill = {row["bill_id"]: [] for row in rows}
                if rows:
                    bill_ids = list(items_by_bill)
                    placeholders = ", ".join(["%s"] * len(bill_ids))
                    cursor.execute(
                        f"""
                        SELECT bill_id, product_id, product_name,
                               unit_price, quantity, line_total
                        FROM sale_items
                        WHERE bill_id IN ({placeholders})
                        ORDER BY bill_id, id
                        """,
                        tuple(bill_ids)
                    )
                    for item in cursor.fetchall():
                        items_by_bill[item["bill_id"]].append(item)

                return {
                    "sales": [
                        self._sale_from_row(cursor, row, items_by_bill[row["bill_id"]])
                        for row in rows
                    ],
                    "total": total,
                }
        finally:
            connection.close()

    def dashboard(self):
        connection = self._connection()

        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT COUNT(*) AS product_count,
                           COUNT(*) FILTER (WHERE quantity <= 10)
                               AS low_stock_count,
                           COALESCE(SUM(quantity), 0) AS total_units_in_stock
                    FROM products
                    """
                )
                inventory = cursor.fetchone()
                cursor.execute(
                    """
                    SELECT COUNT(*) AS sale_count,
                           COALESCE(SUM(total), 0) AS total_sales
                    FROM sales
                    """
                )
                summary = cursor.fetchone()
                cursor.execute(
                    """
                    SELECT COALESCE(SUM(quantity), 0) AS total_units_sold
                    FROM sale_items
                    """
                )
                units = cursor.fetchone()

            return {
                "product_count": inventory["product_count"],
                "low_stock_count": inventory["low_stock_count"],
                "total_units_in_stock": inventory["total_units_in_stock"],
                "sale_count": summary["sale_count"],
                "total_units_sold": units["total_units_sold"],
                "total_sales": str(self._money(summary["total_sales"])),
            }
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
                    SELECT id, name, email, password_hash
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

    def get_customer_by_id(self, customer_id):
        connection = self._connection()
        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    """
                    SELECT id, name, email
                    FROM customer_accounts
                    WHERE id = %s
                    """,
                    (customer_id,)
                )
                return cursor.fetchone()
        except Exception as error:
            raise DatabaseError("Unable to find customer account") from error
        finally:
            connection.close()


    def checkout(self, data, idempotency_key, calculate_discount):
        items = data.get("items")
        discount = data.get(
            "discount",
            {"type": "percentage", "value": 0}
        )
        payment_method = data.get("payment_method")

        if payment_method not in ("Cash", "UPI"):
            raise ValueError("Payment method must be Cash or UPI")

        if not isinstance(items, list) or not items:
            raise ValueError("At least one cart item is required")

        if not isinstance(discount, dict):
            raise ValueError("Invalid discount data")

        discount_type = discount.get("type")
        discount_value = discount.get("value")
        connection = self._connection()

        try:
            with connection.cursor() as cursor:
                cursor.execute(
                    "SELECT * FROM sales WHERE idempotency_key = %s",
                    (idempotency_key,)
                )
                existing_sale = cursor.fetchone()

                if existing_sale is not None:
                    return {
                        "message": "Bill already finalized",
                        "bill": self._sale_from_row(cursor, existing_sale),
                        "duplicate": True,
                    }

                product_ids = []
                quantities = {}

                for item in items:
                    if not isinstance(item, dict):
                        raise ValueError("Invalid cart item")

                    product_id = item.get("id")
                    quantity = item.get("quantity")

                    if not isinstance(product_id, str) or not product_id.strip():
                        raise ValueError("Invalid product ID")
                    if (
                        isinstance(quantity, bool)
                        or not isinstance(quantity, int)
                        or quantity <= 0
                    ):
                        raise ValueError("Quantity must be a whole number greater than zero")
                    if product_id in quantities:
                        raise ValueError("Duplicate product IDs are not allowed")

                    product_ids.append(product_id)
                    quantities[product_id] = quantity

                placeholders = ", ".join(["%s"] * len(product_ids))
                cursor.execute(
                    f"""
                    SELECT id, name, price, quantity
                    FROM products
                    WHERE id IN ({placeholders})
                    FOR UPDATE
                    """,
                    tuple(product_ids)
                )
                products = {row["id"]: row for row in cursor.fetchall()}

                if len(products) != len(product_ids):
                    raise ValueError("Product not found")

                subtotal = Decimal("0.00")
                sale_items = []

                for product_id in product_ids:
                    product = products[product_id]
                    quantity = quantities[product_id]

                    if quantity > product["quantity"]:
                        raise ValueError(
                            f"Insufficient stock for {product['name']}"
                        )

                    price = self._money(product["price"])
                    line_total = (price * quantity).quantize(
                        Decimal("0.01"), rounding=ROUND_HALF_UP
                    )
                    subtotal += line_total
                    sale_items.append({
                        "product_id": product_id,
                        "product_name": product["name"],
                        "unit_price": str(price),
                        "quantity": quantity,
                        "line_total": str(line_total),
                    })

                subtotal = subtotal.quantize(
                    Decimal("0.01"), rounding=ROUND_HALF_UP
                )
                discount_value, discount_amount, total = calculate_discount(
                    subtotal, discount_type, discount_value
                )
                bill_id = f"BILL-{uuid.uuid4().hex[:10].upper()}"
                timestamp = datetime.now().astimezone()

                cursor.execute(
                    """
                    INSERT INTO sales (
                        bill_id, idempotency_key, sale_timestamp,
                        payment_method, subtotal, discount_type,
                        discount_value, discount_amount, total
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (
                        bill_id,
                        idempotency_key,
                        timestamp,
                        payment_method,
                        subtotal,
                        discount_type,
                        discount_value,
                        discount_amount,
                        total,
                    )
                )

                for sale_item in sale_items:
                    cursor.execute(
                        """
                        INSERT INTO sale_items (
                            bill_id, product_id, product_name,
                            unit_price, quantity, line_total
                        )
                        VALUES (%s, %s, %s, %s, %s, %s)
                        """,
                        (
                            bill_id,
                            sale_item["product_id"],
                            sale_item["product_name"],
                            sale_item["unit_price"],
                            sale_item["quantity"],
                            sale_item["line_total"],
                        )
                    )

                    cursor.execute(
                        """
                        UPDATE products
                        SET quantity = quantity - %s,
                            updated_at = CURRENT_TIMESTAMP
                        WHERE id = %s
                        """,
                        (sale_item["quantity"], sale_item["product_id"])
                    )

            connection.commit()
            sale_record = {
                "bill_id": bill_id,
                "timestamp": timestamp.isoformat(timespec="seconds"),
                "payment_method": payment_method,
                "idempotency_key": idempotency_key,
                "items": sale_items,
                "subtotal": str(subtotal),
                "discount_type": discount_type,
                "discount_value": str(discount_value),
                "discount_amount": str(discount_amount),
                "total": str(total),
            }
            return {
                "message": "Bill finalized successfully",
                "bill": sale_record,
            }
        except ValueError:
            connection.rollback()
            raise
        except Exception as error:
            connection.rollback()
            if error.__class__.__name__ == "UniqueViolation":
                raise DatabaseConflictError(
                    "A checkout with this idempotency key already exists"
                ) from error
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
