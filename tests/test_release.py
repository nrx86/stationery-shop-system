"""Use only temporary files and the disposable local PostgreSQL service."""
import os
import secrets
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest
from werkzeug.security import generate_password_hash
from werkzeug.serving import make_server

import app as desk
from database import DatabaseConflictError, DatabaseError, PostgresStore


@pytest.fixture()
def local(tmp_path, monkeypatch):
    for key in ("APP_ENV", "FLASK_ENV", "VERCEL", "VERCEL_ENV", "DATABASE_URL"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setattr(desk, "CUSTOMERS_FILE", tmp_path / "accounts.json")
    monkeypatch.setattr(desk, "JSON_STATE_FILE", tmp_path / "legacy.json")
    monkeypatch.setattr(desk, "JSON_WORKSPACES_DIR", tmp_path / "workspaces")
    monkeypatch.setattr(desk, "LOGIN_ATTEMPTS", {})
    return desk.app.test_client()


def token(client):
    with client.session_transaction() as session:
        return session["csrf_token"]


def register(client, name):
    client.get("/register")
    value = secrets.token_urlsafe(20)
    response = client.post("/register", data=dict(
        csrf_token=token(client), name=name, email=name+"@example.test",
        password=value, confirm_password=value))
    assert response.status_code == 302
    client.environ_base["HTTP_X_CSRF_TOKEN"] = token(client)


def order(quantity=1, price=50):
    return dict(items=[dict(id="P001", quantity=quantity, expected_price=price)],
                payment_method="Cash", discount=dict(type="percentage", value=10))


def test_login_csrf_and_security_headers(local):
    for url in ("/login", "/register", "/account/login", "/account/register", "/admin/login"):
        client = desk.app.test_client()
        assert client.post(url).status_code in (400, 403)
        page = client.get(url)
        assert "no-store" in page.headers["Cache-Control"]
        assert "frame-ancestors 'none'" in page.headers["Content-Security-Policy"]
    assert local.post("/admin/login", json=[]).status_code == 403
    local.get("/admin/login")
    assert local.post("/admin/login", json=[1], headers={"X-CSRF-Token": token(local)}).status_code == 400
    assert local.post("/register", data={"csrf_token": "ø"}).status_code == 400
    assert local.post("/register", data={"csrf_token": token(local), "email": "bad@@domain",
                                       "name": "Test"}).status_code == 400


def test_deployment_requires_isolated_key(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", secrets.token_hex(32))
    for env in ("production", "preview"):
        monkeypatch.setenv("VERCEL_ENV", env)
        monkeypatch.delenv("DESK_SIGNING_KEY", raising=False)
        with pytest.raises(RuntimeError):
            desk._configured_secret_key()
        new = secrets.token_hex(48)
        monkeypatch.setenv("DESK_SIGNING_KEY", new)
        assert desk._configured_secret_key() == new
        assert desk._secure_session_cookie()


def test_roles_logout_and_revocation(local, monkeypatch):
    monkeypatch.setenv("ADMIN_USERNAME", "fixture")
    password = secrets.token_urlsafe(20)
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", generate_password_hash(password))
    local.get("/admin/login")
    response = local.post("/admin/login", json=dict(username="fixture", password=password),
                          headers={"X-CSRF-Token": token(local)})
    assert response.status_code == 200
    page = local.get("/admin/customers")
    assert page.status_code == 200 and "no-store" in page.headers["Cache-Control"]
    assert b"No customer accounts yet" in page.data
    assert local.post("/admin/logout", headers={"X-CSRF-Token": token(local)}).status_code == 200
    assert local.get("/admin/customers").status_code == 302
    assert local.get("/api/dashboard").status_code == 401
    register(local, "solo")
    assert local.get("/admin/customers").status_code == 403
    assert local.post("/admin/logout").status_code == 403
    accounts = desk._load_local_customers()
    accounts[0]["session_version"] = 2
    desk._save_local_customers(accounts)
    assert local.get("/api/products").status_code == 401


def test_empty_workspace_and_cross_account_access(local):
    register(local, "first")
    other = desk.app.test_client()
    register(other, "second")
    with local.session_transaction() as session:
        path = desk._workspace_state_file(session["customer_id"])
    desk._save_json_state(dict(schema_version=1, products=[], sales=[]), path)
    url = "/api/products"
    for _ in range(2):
        assert [p["id"] for p in local.get(url).json] == ["P001", "P002", "P003", "P004", "P005"]
    row = dict(id="LOCAL", name="Only A", quantity=2, price=12.5)
    assert local.post(url, json=row).status_code == 201
    assert other.put(url+"/LOCAL", json=dict(row, revision=1)).status_code == 404
    assert other.delete(url+"/LOCAL").status_code == 404
    bill = order()
    bill["items"][0]["id"] = "LOCAL"
    assert other.post("/api/billing/checkout", json=bill, headers={"Idempotency-Key": "x"}).status_code == 400
    assert local.delete(url+"/P005").status_code == 409
    assert local.delete(url+"/LOCAL").status_code == 200
    assert local.post(url, json=row).status_code == 409
    assert not desk.JSON_STATE_FILE.exists()


def test_quote_stock_replay_and_stale_save(local):
    register(local, "bill")
    base = "/api/billing/"
    row = local.get("/api/products").json[0]
    for bad in (order(101), order(0), order(-1), order(1.5)):
        assert local.post(base+"calculate", json=bad).status_code == 400
    for bad in (0.001, -1, 101, 10**100):
        data = order()
        data["discount"]["value"] = bad
        assert local.post(base+"calculate", json=data).status_code == 400
    for changes in [dict(id="a/b"), dict(id="."), dict(quantity=2**31), dict(price=10**400)]:
        assert local.post("/api/products", json={**row, **changes}).status_code == 400
    local.environ_base["HTTP_IDEMPOTENCY_KEY"] = "invoice"
    assert local.post(base+"checkout", json=order(price=10)).status_code == 409
    bill = local.post(base+"checkout", json=order())
    assert bill.json["bill"]["total"] == "45.00"
    assert local.post(base+"checkout", json=order()).json["duplicate"]
    assert local.post(base+"checkout", json=order(2)).status_code == 409
    assert local.put("/api/products/P001", json=row).status_code == 409
    assert local.get("/api/products").json[0]["quantity"] == 99


def test_query_errors_are_normalized(monkeypatch):
    class Broken:
        def cursor(self):
            raise RuntimeError("private diagnostic")

        def close(self):
            pass
    store = PostgresStore()
    monkeypatch.setattr(store, "_connection", Broken)
    for method in (store.dashboard, store.list_products, store.list_sales):
        with pytest.raises(DatabaseError) as failure:
            method("fixture")
        assert "private" not in str(failure.value)


@pytest.fixture(scope="module")
def pg():
    if os.getenv("DESK_CI_INTEGRATION") != "1" or os.getenv("GITHUB_ACTIONS") != "true":
        pytest.skip("Requires disposable GitHub Actions PostgreSQL")
    # Fixed loopback-only database. Never read deployment credentials here.
    database = PostgresStore("dbname=desk_ci host=127.0.0.1 port=5432 user=postgres")
    assert database.migrate() == list(range(1, 8))
    assert database.migrate() == []
    assert database.check_ready()
    return database


def test_postgres_constraints_concurrency_and_sessions(pg):
    import psycopg
    for key in ("alpha", "beta"):
        pg.create_customer(dict(id=key, name=key, email=key+"@example.test",
                                password_hash=generate_password_hash(secrets.token_urlsafe())))
    assert len(pg.list_products("alpha")) == len(pg.list_products("beta")) == 5
    assert pg.list_products("legacy-admin") == []
    stale = pg.list_products("alpha")[0]
    def sale(key):
        return pg.checkout(order(100), key, desk.calculate_discount, "alpha")
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(sale, ["one", "one"]))
    assert sum(bool(r.get("duplicate")) for r in results) == 1
    assert len({r["bill"]["bill_id"] for r in results}) == 1
    assert pg.list_products("alpha")[0]["quantity"] == 0
    assert pg.list_products("beta")[0]["quantity"] == 100
    with pytest.raises(DatabaseConflictError):
        pg.update_product(stale, "alpha")
    with pytest.raises(DatabaseConflictError):
        pg.checkout(order(1), "one", desk.calculate_discount, "alpha")
    def compete(key):
        try:
            pg.checkout(order(100), key, desk.calculate_discount, "beta")
            return 1
        except ValueError:
            return 0
    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sum(pool.map(compete, ["second", "third"])) == 1
    assert pg.list_sales("beta")["total"] == 1
    assert pg.list_sales("alpha")["total"] == 1
    pg.add_product(dict(id="PRIVATE", name="Isolated", price=1, quantity=1), "beta")
    with pytest.raises(psycopg.errors.ForeignKeyViolation), pg._connection() as conn:
        conn.execute("UPDATE sale_items SET product_id='PRIVATE' WHERE workspace_id='alpha'")
    with pytest.raises(psycopg.IntegrityError), pg._connection() as conn:
        conn.execute("UPDATE customer_accounts SET workspace_id='legacy-admin' WHERE id='alpha'")
    with pytest.raises(psycopg.IntegrityError), pg._connection() as conn:
        conn.execute("INSERT INTO workspaces (id,workspace_type) VALUES ('orphan','account')")
    pg.record_login_failure("fixture")
    assert pg.throttle_buckets(["fixture", "unused"])["fixture"]["attempts"] == 1
    pg.start_session("fixture", "alpha", 1, sign_in=True)
    rows, count = pg.list_customer_accounts()
    assert count == 2
    assert next(row for row in rows if row["name"] == "alpha")["last_login_at"]
    assert pg.session_identity("fixture")["workspace_id"] == "alpha"
    pg.end_session("fixture")
    assert pg.session_identity("fixture") is None
    product = dict(pg.list_products("beta")[0], quantity=3)
    assert pg.update_product(product, "beta")
    assert pg.dashboard("beta")["product_count"] == 6
    assert pg.delete_product("PRIVATE", "beta")
    assert pg.dashboard("beta")["product_count"] == 5


def test_browser_critical_path(pg, monkeypatch):
    from playwright.sync_api import expect, sync_playwright
    monkeypatch.setenv("DATABASE_URL", pg.database_url)
    monkeypatch.setattr(desk, "DATABASE_STORE", pg)
    admin = secrets.token_urlsafe(20)
    monkeypatch.setenv("ADMIN_USERNAME", "operator")
    monkeypatch.setenv("ADMIN_PASSWORD_HASH", generate_password_hash(admin))
    host = make_server("127.0.0.1", 0, desk.app, threaded=True)
    worker = threading.Thread(target=host.serve_forever, daemon=True)
    worker.start()
    base = "http://127.0.0.1:" + str(host.server_port)
    try:
        with sync_playwright() as playwright:
            browser = playwright.chromium.launch(channel="chrome")
            page = browser.new_page()
            assert page.goto(base+"/ready").status == 200
            errors = []
            page.on("pageerror", lambda error: errors.append(error))
            for width in (375, 768, 1366):
                page.set_viewport_size({"width": width, "height": 820})
                page.goto(base+"/login")
                expect(page.locator(".desk-art")).to_be_visible()
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.get_by_role("button", name="Next illustration").click()
            expect(page.locator(".studio-caption")).to_contain_text("Billing")
            page.emulate_media(reduced_motion="reduce")
            page.goto(base+"/register")
            assert page.locator(".pen").evaluate("el => getComputedStyle(el).animationName") == "none"
            secret = secrets.token_urlsafe(20)
            page.locator("#name").fill("Studio")
            page.locator("#email").fill("studio@example.test")
            page.locator("#password").fill(secret)
            page.locator("#confirm_password").fill(secret)
            page.get_by_role("button", name="Create account").click()
            expect(page.locator("#product-list tr")).to_have_count(5)
            for width in (375, 768, 1366):
                page.set_viewport_size({"width": width, "height": 820})
                assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            page.locator("#inventory-search").fill("P005")
            expect(page.locator("#product-list tr:visible")).to_have_count(1)
            page.locator("#inventory-tab-btn").press("ArrowRight")
            expect(page.locator("#billing-tab-btn")).to_be_focused()
            expect(page.locator("#billing-product-list button")).to_have_count(5)
            page.get_by_role("button", name="Add Notebook to current order").click()
            page.locator("#discount-value").fill("110")
            expect(page.locator("#finalize-bill-btn")).to_be_disabled()
            page.locator("#discount-value").fill("10")
            expect(page.locator("#bill-total")).to_have_text("₹45.00")
            expect(page.locator("#billing-message")).to_be_empty()
            page.locator("#finalize-bill-btn").click()
            expect(page.locator("#receipt-content")).to_contain_text("₹45.00")
            page.emulate_media(media="print")
            page.locator("#print-receipt-btn").evaluate("button => button.click()")
            page.emulate_media(media="screen")
            page.locator("#sales-tab-btn").click()
            expect(page.locator("#sales-history-list")).to_contain_text("₹45.00")
            assert page.goto(base+"/admin/customers").status == 403
            page.goto(base+"/admin")
            page.locator("#logout-btn").click()
            page.wait_for_url(base+"/login")
            page.locator("#email").fill("studio@example.test")
            page.locator("#password").fill(secret)
            page.get_by_role("button", name="Sign in", exact=True).click()
            page.wait_for_url(base+"/admin")
            expect(page.locator("#product-list tr")).to_have_count(5)
            page.locator("#logout-btn").click()
            page.wait_for_url(base+"/login")
            page.goto(base+"/admin/login")
            page.locator("#username").fill("operator")
            page.locator("#password").fill(admin)
            page.locator("#login-submit").click()
            page.wait_for_url(base+"/admin")
            page.get_by_role("link", name="Customer Accounts").click()
            expect(page.locator(".accounts-table")).to_contain_text("Studio")
            page.get_by_role("link", name="Back to workspace").click()
            page.locator("#logout-btn").click()
            page.wait_for_url(base+"/admin/login")
            assert page.goto(base+"/api/products").status == 401
            assert not errors
            browser.close()
    finally:
        host.shutdown()
        host.server_close()
        worker.join(timeout=3)
