import json

import pytest
from werkzeug.security import generate_password_hash

from app import app


def prime(client):
    client.get("/admin/login")
    with client.session_transaction() as session:
        client.environ_base["HTTP_X_CSRF_TOKEN"] = session["csrf_token"]


@pytest.fixture(autouse=True)
def isolated_files(tmp_path, monkeypatch):
    monkeypatch.setattr("app.JSON_STATE_FILE", tmp_path / "store.json")
    monkeypatch.setattr("app.JSON_WORKSPACES_DIR", tmp_path / "workspaces")
    monkeypatch.setattr("app.CUSTOMERS_FILE", tmp_path / "customers.json")


@pytest.fixture
def client(monkeypatch):
    app.config["TESTING"] = True
    app.config["SECRET_KEY"] = "test-secret-key"
    monkeypatch.setenv("ADMIN_USERNAME", "admin")
    monkeypatch.setenv(
        "ADMIN_PASSWORD_HASH",
        generate_password_hash("test-password")
    )

    with app.test_client() as test_client:
        prime(test_client)
        response = test_client.post(
            "/admin/login",
            json={
                "username": "admin",
                "password": "test-password"
            }
        )
        assert response.status_code == 200

        with test_client.session_transaction() as session:
            csrf_token = session["csrf_token"]

        test_client.environ_base["HTTP_X_CSRF_TOKEN"] = csrf_token
        test_client.environ_base["HTTP_IDEMPOTENCY_KEY"] = "test-checkout"
        yield test_client


def test_homepage_redirects_to_authenticated_workspace(client):
    response = client.get("/", follow_redirects=True)
    assert response.status_code == 200
    assert b"Product Inventory" in response.data


def test_admin_workspace_is_separate(client):
    response = client.get("/admin")
    assert response.status_code == 200
    assert b"Product Inventory" in response.data


def test_products_api_status(client):
    response = client.get("/api/products")

    assert response.status_code == 200


def test_products_api_returns_five_products(client):
    response = client.get("/api/products")

    products = response.get_json()

    assert len(products) == 5


def test_product_fields(client):
    response = client.get("/api/products")

    products = response.get_json()

    expected_fields = {"id", "name", "price", "quantity", "revision"}

    for product in products:
        assert set(product.keys()) == expected_fields


def test_missing_product_file(client, tmp_path, monkeypatch):
    monkeypatch.setattr("app.JSON_STATE_FILE", tmp_path / "missing_store.json")
    monkeypatch.setattr("app.PRODUCTS_FILE", tmp_path / "missing_products.json")

    response = client.get("/api/products")

    assert response.status_code == 404
    assert response.get_json() == {
        "error": "Product data file not found"
    }


def test_invalid_product_json(client, tmp_path, monkeypatch):
    invalid_file = tmp_path / "invalid_products.json"
    invalid_file.write_text("{invalid json", encoding="utf-8")

    monkeypatch.setattr("app.JSON_STATE_FILE", invalid_file)

    response = client.get("/api/products")

    assert response.status_code == 500
    assert response.get_json() == {
        "error": "Invalid product data"
    }



def create_test_products(tmp_path, monkeypatch):
    state_file = tmp_path / "store.json"
    state = {
        "schema_version": 1,
        "products": [{
            "id": "P001",
            "name": "Notebook",
            "price": 50.00,
            "quantity": 100
        }],
        "sales": [],
    }
    state_file.write_text(json.dumps(state), encoding="utf-8")
    monkeypatch.setattr("app.JSON_STATE_FILE", state_file)
    return state_file


def read_test_state(state_file):
    return json.loads(state_file.read_text(encoding="utf-8"))


def write_test_state(state_file, state):
    state_file.write_text(json.dumps(state), encoding="utf-8")

def _increment_json_state_in_process(state_path, iterations):
    import time
    from pathlib import Path
    import app as app_module

    app_module.JSON_STATE_FILE = Path(state_path)
    for _ in range(iterations):
        with app_module._json_store_lock():
            state = app_module._load_json_state()
            current = state.get("counter", 0)
            time.sleep(0.005)
            state["counter"] = current + 1
            app_module._save_json_state(state)


def test_legacy_json_files_are_imported_once(client, tmp_path, monkeypatch):
    products_file = tmp_path / "products.json"
    sales_file = tmp_path / "sales.json"
    state_file = tmp_path / "store.json"
    products_file.write_text(json.dumps([{
        "id": "P009", "name": "Legacy Pen", "price": 12.5, "quantity": 8
    }]), encoding="utf-8")
    sales_file.write_text(json.dumps([{
        "bill_id": "LEGACY-1", "items": [], "total": "12.50"
    }]), encoding="utf-8")

    monkeypatch.setattr("app.PRODUCTS_FILE", products_file)
    monkeypatch.setattr("app.SALES_FILE", sales_file)
    monkeypatch.setattr("app.JSON_STATE_FILE", state_file)

    response = client.get("/api/products")
    assert response.status_code == 200
    state = read_test_state(state_file)
    assert state["products"][0]["id"] == "P009"
    assert state["sales"][0]["bill_id"] == "LEGACY-1"

    # Legacy files remain untouched; the canonical file wins on later reads.
    products_file.write_text("[]", encoding="utf-8")
    assert client.get("/api/products").get_json()[0]["id"] == "P009"


def test_atomic_json_write_failure_preserves_previous_state(
    client, tmp_path, monkeypatch
):
    state_file = create_test_products(tmp_path, monkeypatch)
    original = read_test_state(state_file)

    def fail_replace(source, destination):
        raise OSError("Simulated atomic replace failure")

    monkeypatch.setattr("app.os.replace", fail_replace)
    with pytest.raises(OSError, match="Simulated atomic replace failure"):
        from app import _save_json_state
        changed = dict(original)
        changed["sales"] = [{"bill_id": "SHOULD-NOT-COMMIT", "items": []}]
        _save_json_state(changed)

    assert read_test_state(state_file) == original
    assert list(tmp_path.glob(".store.json.*.tmp")) == []


def test_json_file_lock_serializes_separate_processes(tmp_path, monkeypatch):
    import multiprocessing

    state_file = tmp_path / "store.json"
    state_file.write_text(json.dumps({
        "schema_version": 1,
        "products": [],
        "sales": [],
        "counter": 0,
    }), encoding="utf-8")

    context = multiprocessing.get_context("spawn")
    processes = [
        context.Process(
            target=_increment_json_state_in_process,
            args=(str(state_file), 8),
        )
        for _ in range(2)
    ]
    for process in processes:
        process.start()
    for process in processes:
        process.join(timeout=20)
        assert process.exitcode == 0

    assert read_test_state(state_file)["counter"] == 16



def test_add_product(client, tmp_path, monkeypatch):
    products_file = create_test_products(tmp_path, monkeypatch)

    new_product = {
        "id": "P002",
        "name": "Blue Pen",
        "price": 10.00,
        "quantity": 200
    }

    response = client.post("/api/products", json=new_product)

    assert response.status_code == 201
    assert response.get_json()["message"] == "Product added successfully"

    products = read_test_state(products_file)["products"]

    assert len(products) == 2
    assert products[1]["id"] == "P002"


def test_duplicate_product_id(client, tmp_path, monkeypatch):
    create_test_products(tmp_path, monkeypatch)

    duplicate_product = {
        "id": "P001",
        "name": "Another Notebook",
        "price": 60.00,
        "quantity": 50
    }

    response = client.post("/api/products", json=duplicate_product)

    assert response.status_code == 409


def test_add_product_with_invalid_price(client, tmp_path, monkeypatch):
    create_test_products(tmp_path, monkeypatch)

    invalid_product = {
        "id": "P002",
        "name": "Blue Pen",
        "price": -10,
        "quantity": 20
    }

    response = client.post("/api/products", json=invalid_product)

    assert response.status_code == 400


def test_update_product(client, tmp_path, monkeypatch):
    products_file = create_test_products(tmp_path, monkeypatch)

    updated_product = {
        "revision": 1,
        "name": "Updated Notebook",
        "price": 60.00,
        "quantity": 150
    }

    response = client.put(
        "/api/products/P001",
        json=updated_product
    )

    assert response.status_code == 200

    products = read_test_state(products_file)["products"]

    assert products[0]["name"] == "Updated Notebook"
    assert products[0]["price"] == 60.00
    assert products[0]["quantity"] == 150


def test_update_nonexistent_product(client, tmp_path, monkeypatch):
    create_test_products(tmp_path, monkeypatch)

    response = client.put(
        "/api/products/P999",
        json={
            "name": "Unknown Product",
            "price": 20,
            "quantity": 10
        }
    )

    assert response.status_code == 404


def test_delete_product(client, tmp_path, monkeypatch):
    products_file = create_test_products(tmp_path, monkeypatch)

    response = client.delete("/api/products/P001")

    assert response.status_code == 200

    products = read_test_state(products_file)["products"]

    assert len(products) == 0


def test_delete_nonexistent_product(client, tmp_path, monkeypatch):
    create_test_products(tmp_path, monkeypatch)

    response = client.delete("/api/products/P999")

    assert response.status_code == 404


def test_invalid_product_data_structure(client, tmp_path, monkeypatch):
    products_file = tmp_path / "store.json"
    products_file.write_text(json.dumps({
        "schema_version": 1,
        "products": {"id": "P001", "name": "Notebook"},
        "sales": [],
    }), encoding="utf-8")
    monkeypatch.setattr("app.JSON_STATE_FILE", products_file)

    response = client.get("/api/products")

    assert response.status_code == 500
    assert response.get_json() == {
        "error": "Invalid product data"
    }


def test_product_file_write_error(client, tmp_path, monkeypatch):
    products_file = tmp_path / "store.json"
    products_file.write_text(json.dumps({
        "schema_version": 1, "products": [], "sales": []
    }), encoding="utf-8")
    monkeypatch.setattr("app.JSON_STATE_FILE", products_file)

    def fail_save(products):
        raise OSError("Simulated write failure")

    monkeypatch.setattr("app._save_json_state", fail_save)

    response = client.post(
        "/api/products",
        json={
            "id": "P002",
            "name": "Blue Pen",
            "price": 10,
            "quantity": 20
        }
    )

    assert response.status_code == 500
    assert response.get_json() == {
        "error": "Unable to access product data"
    }


# ==========================================
# BILLING API TESTS
# ==========================================

def test_percentage_discount_calculation(client, tmp_path, monkeypatch):
    create_test_products(tmp_path, monkeypatch)

    response = client.post(
        "/api/billing/calculate",
        json={
            "items": [{"id": "P001", "quantity": 2}],
            "discount": {"type": "percentage", "value": 10}
        }
    )

    assert response.status_code == 200
    assert response.get_json() == {
        "subtotal": "100.00",
        "discount_type": "percentage",
        "discount_value": "10",
        "discount_amount": "10.00",
        "total": "90.00"
    }


def test_fixed_discount_calculation(client, tmp_path, monkeypatch):
    create_test_products(tmp_path, monkeypatch)

    response = client.post(
        "/api/billing/calculate",
        json={
            "items": [{"id": "P001", "quantity": 2}],
            "discount": {"type": "fixed", "value": 25}
        }
    )

    result = response.get_json()

    assert response.status_code == 200
    assert result["subtotal"] == "100.00"
    assert result["discount_amount"] == "25.00"
    assert result["total"] == "75.00"


def test_zero_discount_calculation(client, tmp_path, monkeypatch):
    create_test_products(tmp_path, monkeypatch)

    response = client.post(
        "/api/billing/calculate",
        json={
            "items": [{"id": "P001", "quantity": 2}],
            "discount": {"type": "fixed", "value": 0}
        }
    )

    result = response.get_json()

    assert response.status_code == 200
    assert result["discount_amount"] == "0.00"
    assert result["total"] == "100.00"


def test_discount_cannot_exceed_subtotal(client, tmp_path, monkeypatch):
    create_test_products(tmp_path, monkeypatch)

    response = client.post(
        "/api/billing/calculate",
        json={
            "items": [{"id": "P001", "quantity": 1}],
            "discount": {"type": "fixed", "value": 60}
        }
    )

    assert response.status_code == 400


def test_percentage_discount_cannot_exceed_100(client, tmp_path, monkeypatch):
    create_test_products(tmp_path, monkeypatch)

    response = client.post(
        "/api/billing/calculate",
        json={
            "items": [{"id": "P001", "quantity": 1}],
            "discount": {"type": "percentage", "value": 101}
        }
    )

    assert response.status_code == 400


def test_invalid_product_id_in_bill(client, tmp_path, monkeypatch):
    create_test_products(tmp_path, monkeypatch)

    response = client.post(
        "/api/billing/calculate",
        json={
            "items": [{"id": "P999", "quantity": 1}],
            "discount": {"type": "fixed", "value": 0}
        }
    )

    assert response.status_code == 400


def test_invalid_quantity_in_bill(client, tmp_path, monkeypatch):
    create_test_products(tmp_path, monkeypatch)

    response = client.post(
        "/api/billing/calculate",
        json={
            "items": [{"id": "P001", "quantity": 0}],
            "discount": {"type": "fixed", "value": 0}
        }
    )

    assert response.status_code == 400


def test_empty_cart_rejected(client, tmp_path, monkeypatch):
    create_test_products(tmp_path, monkeypatch)

    response = client.post(
        "/api/billing/calculate",
        json={
            "items": [],
            "discount": {"type": "fixed", "value": 0}
        }
    )

    assert response.status_code == 400

def test_negative_discount_rejected(client, tmp_path, monkeypatch):
    create_test_products(tmp_path, monkeypatch)

    response = client.post(
        "/api/billing/calculate",
        json={
            "items": [{"id": "P001", "quantity": 1}],
            "discount": {"type": "fixed", "value": -10}
        }
    )

    assert response.status_code == 400


def test_invalid_product_price_in_bill(client, tmp_path, monkeypatch):
    products_file = create_test_products(tmp_path, monkeypatch)

    products = read_test_state(products_file)["products"]
    products[0]["price"] = "invalid"

    state = read_test_state(products_file)
    state["products"] = products
    write_test_state(products_file, state)

    response = client.post(
        "/api/billing/calculate",
        json={
            "items": [{"id": "P001", "quantity": 1}],
            "discount": {"type": "fixed", "value": 0}
        }
    )

    assert response.status_code == 500
    assert response.get_json() == {
        "error": "Invalid product price"
    }


def test_checkout_rejects_insufficient_stock(client, tmp_path, monkeypatch):
    products_file = create_test_products(tmp_path, monkeypatch)

    response = client.post(
        "/api/billing/checkout",
        json={
            "items": [{"id": "P001", "quantity": 101}],
            "discount": {"type": "fixed", "value": 0},
            "payment_method": "Cash"
        }
    )

    assert response.status_code == 400
    assert response.get_json()["error"] == "Insufficient stock for Notebook"

    products = read_test_state(products_file)["products"]
    assert products[0]["quantity"] == 100


def test_checkout_successfully_deducts_stock(client, tmp_path, monkeypatch):
    products_file = create_test_products(tmp_path, monkeypatch)

    response = client.post(
        "/api/billing/checkout",
        json={
            "items": [{"id": "P001", "quantity": 3}],
            "discount": {"type": "percentage", "value": 10},
            "payment_method": "UPI"
        }
    )

    assert response.status_code == 200

    result = response.get_json()
    bill = result["bill"]

    assert result["message"] == "Bill finalized successfully"
    assert bill["subtotal"] == "150.00"
    assert bill["discount_amount"] == "15.00"
    assert bill["total"] == "135.00"
    assert bill["payment_method"] == "UPI"
    assert bill["bill_id"].startswith("BILL-")
    assert len(bill["items"]) == 1
    assert bill["items"][0]["product_name"] == "Notebook"
    assert bill["items"][0]["quantity"] == 3

    products = read_test_state(products_file)["products"]
    assert products[0]["quantity"] == 97

    sales = read_test_state(products_file)["sales"]
    assert len(sales) == 1
    assert sales[0]["bill_id"] == bill["bill_id"]


def test_checkout_does_not_deduct_stock_when_save_fails(
    client, tmp_path, monkeypatch
):
    products_file = create_test_products(tmp_path, monkeypatch)

    def fail_save(products):
        raise OSError("Simulated write failure")

    monkeypatch.setattr("app._save_json_state", fail_save)

    response = client.post(
        "/api/billing/checkout",
        json={
            "items": [{"id": "P001", "quantity": 3}],
            "discount": {"type": "fixed", "value": 0},
            "payment_method": "Cash"
        }
    )

    assert response.status_code == 500

    products = read_test_state(products_file)["products"]
    sales = read_test_state(products_file)["sales"]

    assert products[0]["quantity"] == 100
    assert sales == []


def test_checkout_does_not_partially_deduct_stock(
    client, tmp_path, monkeypatch
):
    products_file = create_test_products(tmp_path, monkeypatch)

    products = read_test_state(products_file)["products"]

    products.append({
        "id": "P002",
        "name": "Blue Pen",
        "price": 10.00,
        "quantity": 2
    })

    state = read_test_state(products_file)
    state["products"] = products
    write_test_state(products_file, state)

    response = client.post(
        "/api/billing/checkout",
        json={
            "items": [
                {"id": "P001", "quantity": 3},
                {"id": "P002", "quantity": 5}
            ],
            "discount": {"type": "fixed", "value": 0},
            "payment_method": "Cash"
        }
    )

    assert response.status_code == 400
    assert response.get_json()["error"] == "Insufficient stock for Blue Pen"

    updated_products = read_test_state(products_file)["products"]

    assert updated_products[0]["quantity"] == 100
    assert updated_products[1]["quantity"] == 2

@pytest.mark.parametrize("quantity", [0, -1, 1.5, True])
def test_checkout_rejects_invalid_quantities(
    client, tmp_path, monkeypatch, quantity
):
    create_test_products(tmp_path, monkeypatch)

    response = client.post(
        "/api/billing/checkout",
        json={
            "items": [{"id": "P001", "quantity": quantity}],
            "discount": {"type": "fixed", "value": 0}
        }
    )

    assert response.status_code == 400


# ==========================================
# SECURITY AND IDEMPOTENCY TESTS
# ==========================================

def test_api_requires_authentication(monkeypatch):
    app.config["TESTING"] = True

    with app.test_client() as unauthenticated_client:
        response = unauthenticated_client.get("/api/products")

    assert response.status_code == 401
    assert response.get_json() == {
        "error": "Authentication required"
    }


def test_login_rejects_invalid_credentials(monkeypatch):
    monkeypatch.setenv("ADMIN_USERNAME", "admin")
    monkeypatch.setenv(
        "ADMIN_PASSWORD_HASH",
        generate_password_hash("test-password")
    )

    with app.test_client() as unauthenticated_client:
        prime(unauthenticated_client)
        response = unauthenticated_client.post(
            "/admin/login",
            json={
                "username": "admin",
                "password": "wrong-password"
            }
        )

    assert response.status_code == 401


def test_state_changing_api_requires_csrf_token(client):
    response = client.post(
        "/api/billing/calculate",
        headers={"X-CSRF-Token": "invalid-token"},
        json={
            "items": [{"id": "P001", "quantity": 1}],
            "discount": {"type": "fixed", "value": 0}
        }
    )

    assert response.status_code == 403
    assert response.get_json() == {"error": "Invalid CSRF token"}


def test_checkout_is_idempotent(client, tmp_path, monkeypatch):
    products_file = create_test_products(tmp_path, monkeypatch)
    checkout_headers = {"Idempotency-Key": "checkout-123"}
    checkout_data = {
        "items": [{"id": "P001", "quantity": 3}],
        "discount": {"type": "fixed", "value": 0},
        "payment_method": "Cash"
    }

    first_response = client.post(
        "/api/billing/checkout",
        headers=checkout_headers,
        json=checkout_data
    )
    second_response = client.post(
        "/api/billing/checkout",
        headers=checkout_headers,
        json=checkout_data
    )

    assert first_response.status_code == 200
    assert second_response.status_code == 200
    assert second_response.get_json()["duplicate"] is True
    assert second_response.get_json()["bill"] == first_response.get_json()["bill"]

    products = read_test_state(products_file)["products"]
    sales = read_test_state(products_file)["sales"]

    assert products[0]["quantity"] == 97
    assert len(sales) == 1


def test_sales_history_returns_newest_sale_first(client, tmp_path, monkeypatch):
    state_file = create_test_products(tmp_path, monkeypatch)
    state = read_test_state(state_file)
    state["sales"] = [
        {
            "bill_id": "BILL-1",
            "timestamp": "2026-01-01T10:00:00+05:30",
            "payment_method": "Cash",
            "items": [],
            "total": "10.00"
        },
        {
            "bill_id": "BILL-2",
            "timestamp": "2026-01-02T10:00:00+05:30",
            "payment_method": "UPI",
            "items": [],
            "total": "20.00"
        }
    ]
    write_test_state(state_file, state)

    response = client.get("/api/sales")

    assert response.status_code == 200
    assert [sale["bill_id"] for sale in response.get_json()] == [
        "BILL-2", "BILL-1"
    ]


def test_dashboard_summarizes_inventory_and_sales(
    client, tmp_path, monkeypatch
):
    products_file = create_test_products(tmp_path, monkeypatch)
    products = read_test_state(products_file)["products"]
    products[0]["quantity"] = 5
    state = read_test_state(products_file)
    state["products"] = products
    write_test_state(products_file, state)

    state = read_test_state(products_file)
    state["sales"] = [{
        "bill_id": "BILL-1",
        "timestamp": "2026-01-01T10:00:00+05:30",
        "payment_method": "Cash",
        "items": [{"quantity": 3}],
        "total": "135.00"
    }]
    write_test_state(products_file, state)

    response = client.get("/api/dashboard")

    assert response.status_code == 200
    assert response.get_json() == {
        "product_count": 1,
        "low_stock_count": 1,
        "total_units_in_stock": 5,
        "sale_count": 1,
        "total_units_sold": 3,
        "total_sales": "135.00"
    }



# ==========================================
# CONFIGURATION AND PRODUCT VALIDATION HARDENING
# ==========================================

def test_production_requires_stable_secret_key(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("SECRET_KEY", raising=False)

    from app import _configured_secret_key

    with pytest.raises(RuntimeError, match="SECRET_KEY must be configured"):
        _configured_secret_key()


def test_development_secret_key_can_be_generated(monkeypatch):
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("FLASK_ENV", raising=False)
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("SECRET_KEY", raising=False)

    from app import _configured_secret_key

    assert len(_configured_secret_key()) >= 32


def test_production_session_cookie_is_secure_by_default(monkeypatch):
    monkeypatch.setenv("VERCEL", "1")
    monkeypatch.delenv("SESSION_COOKIE_SECURE", raising=False)

    from app import _secure_session_cookie

    assert _secure_session_cookie() is True


def test_session_cookie_can_be_disabled_for_local_development(monkeypatch):
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.delenv("APP_ENV", raising=False)
    monkeypatch.delenv("FLASK_ENV", raising=False)
    monkeypatch.setenv("SESSION_COOKIE_SECURE", "false")

    from app import _secure_session_cookie

    assert _secure_session_cookie() is False


@pytest.mark.parametrize("field,value", [
    ("id", "P" * 65),
    ("name", "N" * 121),
    ("price", 10000000000),
    ("price", 1.234),
])
def test_product_rejects_out_of_bounds_fields(client, tmp_path, monkeypatch, field, value):
    create_test_products(tmp_path, monkeypatch)
    product = {
        "id": "P002",
        "name": "Blue Pen",
        "price": 10,
        "quantity": 10,
    }
    product[field] = value

    response = client.post("/api/products", json=product)

    assert response.status_code == 400


# ==========================================
# RESPONSE SECURITY HEADERS AND LOGIN CSP
# ==========================================

def test_security_headers_are_present(client):
    response = client.get("/login")

    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["X-Frame-Options"] == "DENY"
    assert response.headers["Referrer-Policy"] == "strict-origin-when-cross-origin"
    assert "camera=()" in response.headers["Permissions-Policy"]
    assert response.headers["Cross-Origin-Opener-Policy"] == "same-origin"


def test_login_uses_restrictive_content_security_policy(client):
    response = client.get("/login")
    policy = response.headers["Content-Security-Policy"]

    assert "script-src 'self'" in policy
    assert "style-src 'self'" in policy
    assert "frame-ancestors 'none'" in policy
    assert "'unsafe-inline'" not in policy


def test_login_assets_are_external_and_local():
    with app.test_client() as unauthenticated_client:
        response = unauthenticated_client.get("/login")
    html = response.get_data(as_text=True)

    assert "/static/css/customer.css" in html
    assert "<style>" not in html
    assert "<script>" not in html


def test_login_assets_are_served(client):
    assert client.get("/static/css/customer.css").status_code == 200


def test_sales_history_paginates_and_reports_metadata(client, tmp_path, monkeypatch):
    create_test_products(tmp_path, monkeypatch)
    sales = [
        {
            "bill_id": f"BILL-{index:03d}",
            "timestamp": f"2026-01-{(index % 28) + 1:02d}T10:00:00+05:30",
            "payment_method": "Cash",
            "items": [],
            "total": "10.00"
        }
        for index in range(1, 56)
    ]
    state_file = tmp_path / "store.json"
    state_file.write_text(json.dumps({
        "schema_version": 1,
        "products": [{"id": "P001", "name": "Notebook", "price": 50.0, "quantity": 100}],
        "sales": sales,
    }), encoding="utf-8")
    monkeypatch.setattr("app.JSON_STATE_FILE", state_file)

    response = client.get("/api/sales?page=2&page_size=20")

    assert response.status_code == 200
    assert len(response.get_json()) == 20
    assert response.headers["X-Total-Count"] == "55"
    assert response.headers["X-Page"] == "2"
    assert response.headers["X-Page-Size"] == "20"
    assert response.headers["X-Total-Pages"] == "3"


def test_sales_history_caps_page_size_at_100(client, tmp_path, monkeypatch):
    state_file = create_test_products(tmp_path, monkeypatch)
    state = read_test_state(state_file)
    state["sales"] = [{
        "bill_id": f"BILL-{index:03d}",
        "timestamp": "2026-01-01T10:00:00+05:30",
        "payment_method": "Cash",
        "items": [],
        "total": "10.00"
    } for index in range(105)]
    write_test_state(state_file, state)

    response = client.get("/api/sales?page_size=500")

    assert response.status_code == 200
    assert len(response.get_json()) == 100
    assert response.headers["X-Page-Size"] == "100"


def test_sales_history_rejects_invalid_pagination(client):
    response = client.get("/api/sales?page=zero&page_size=10")

    assert response.status_code == 400
    assert response.get_json()["error"] == "Page and page_size must be whole numbers"


def test_sales_history_rejects_non_positive_page(client):
    response = client.get("/api/sales?page=0&page_size=10")

    assert response.status_code == 400
    assert response.get_json()["error"] == "Page and page_size must be positive"



# ==========================================
# LOGIN RATE-LIMITING TESTS
# ==========================================

def test_login_locks_after_five_failed_attempts(monkeypatch):
    monkeypatch.setattr("app.LOGIN_ATTEMPTS", {})
    monkeypatch.setattr("app.LOGIN_ATTEMPTS", {})
    monkeypatch.setenv("ADMIN_USERNAME", "admin")
    monkeypatch.setenv(
        "ADMIN_PASSWORD_HASH",
        generate_password_hash("test-password")
    )

    with app.test_client() as unauthenticated_client:
        prime(unauthenticated_client)
        for attempt in range(4):
            response = unauthenticated_client.post(
                "/admin/login",
                json={"username": "admin", "password": "wrong-password"}
            )
            assert response.status_code == 401

        response = unauthenticated_client.post(
            "/admin/login",
            json={"username": "admin", "password": "wrong-password"}
        )

    assert response.status_code == 429
    assert int(response.headers["Retry-After"]) > 0


def test_login_throttle_cannot_be_bypassed_by_changing_submitted_username(monkeypatch):
    monkeypatch.setattr("app.LOGIN_ATTEMPTS", {})
    monkeypatch.setenv("ADMIN_USERNAME", "admin")
    monkeypatch.setenv(
        "ADMIN_PASSWORD_HASH",
        generate_password_hash("test-password")
    )

    with app.test_client() as unauthenticated_client:
        prime(unauthenticated_client)
        for username in ("first", "second", "third", "fourth", "fifth"):
            response = unauthenticated_client.post(
                "/admin/login",
                json={"username": username, "password": "wrong-password"}
            )

    assert response.status_code == 429


def test_successful_login_clears_local_failed_attempts(monkeypatch):
    monkeypatch.setattr("app.LOGIN_ATTEMPTS", {})
    monkeypatch.setenv("ADMIN_USERNAME", "admin")
    monkeypatch.setenv(
        "ADMIN_PASSWORD_HASH",
        generate_password_hash("test-password")
    )

    with app.test_client() as unauthenticated_client:
        prime(unauthenticated_client)
        failed = unauthenticated_client.post(
            "/admin/login",
            json={"username": "admin", "password": "wrong-password"}
        )
        success = unauthenticated_client.post(
            "/admin/login",
            json={"username": "admin", "password": "test-password"}
        )

    assert failed.status_code == 401
    assert success.status_code == 200



def test_production_login_throttle_fails_closed_without_shared_database(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.setenv("ADMIN_USERNAME", "admin")
    monkeypatch.setenv(
        "ADMIN_PASSWORD_HASH",
        generate_password_hash("test-password")
    )

    with app.test_client() as unauthenticated_client:
        prime(unauthenticated_client)
        response = unauthenticated_client.post(
            "/admin/login",
            json={"username": "admin", "password": "wrong-password"}
        )

    assert response.status_code == 503
    assert response.get_json()["error"] == "Login is temporarily unavailable"


# ==========================================
# MIDNIGHT PAPER — DESIGN FOUNDATION
# ==========================================

def test_midnight_paper_stylesheet_is_loaded_and_served(client):
    response = client.get("/admin")
    html = response.get_data(as_text=True)

    assert "/static/css/midnight-paper.css" in html
    stylesheet = client.get("/static/css/midnight-paper.css")
    assert stylesheet.status_code == 200
    css = stylesheet.get_data(as_text=True)
    assert "--background:#17191D" in css
    assert "--text:#F3EEE3" in css


def test_login_uses_midnight_paper_theme(client):
    with app.test_client() as unauthenticated_client:
        response = unauthenticated_client.get("/login")

    html = response.get_data(as_text=True)
    assert 'content="#17191D"' in html
    assert "/static/css/customer.css" in html


def test_unified_login_links_to_registration(client):
    with app.test_client() as unauthenticated_client:
        page = unauthenticated_client.get("/login")
    html = page.get_data(as_text=True)
    assert 'action=""' not in html
    assert 'href="/register"' in html or 'Create an account' in html


def test_inventory_table_exposes_accessible_status_and_field_limits(client):
    response = client.get("/admin")
    html = response.get_data(as_text=True)

    assert 'aria-label="Product inventory"' in html
    assert 'aria-live="polite"' in html
    assert 'maxlength="64"' in html
    assert 'maxlength="120"' in html


def test_billing_workspace_has_accessible_live_regions(client):
    response = client.get("/admin")
    html = response.get_data(as_text=True)

    assert 'role="search"' in html
    assert 'aria-controls="billing-product-list"' in html
    assert 'id="billing-results-count" class="billing-results-count" role="status"' in html
    assert 'aria-label="Current order items" aria-live="polite"' in html
    assert 'id="bill-total" aria-live="polite"' in html


def test_billing_script_exposes_product_stock_and_action_labels(client):
    response = client.get("/static/js/app.js")
    javascript = response.get_data(as_text=True)

    assert 'productCard.setAttribute("role", "listitem")' in javascript
    assert 'stock.classList.add("product-stock--low")' in javascript
    assert 'addButton.setAttribute(' in javascript
    assert 'quantity.setAttribute("aria-label", "Quantity for " + item.name)' in javascript


def test_receipt_region_is_announced_accessibly(client):
    response = client.get("/admin")
    html = response.get_data(as_text=True)

    assert 'id="receipt-content" role="status" aria-live="polite" aria-atomic="true"' in html


def test_receipt_script_builds_safe_semantic_item_table(client):
    response = client.get("/static/js/app.js")
    javascript = response.get_data(as_text=True)

    assert 'table.className = "receipt-items-table"' in javascript
    assert 'itemName.textContent = item.product_name' in javascript
    assert 'lineTotal.textContent = formatCurrency(item.line_total)' in javascript
    assert '.receipt-items-table' in javascript


def test_sales_history_table_is_keyboard_scrollable_and_labelled(client):
    response = client.get("/admin")
    html = response.get_data(as_text=True)

    assert 'aria-label="Sales history table"' in html
    assert 'aria-label="Sales history"' in html
    assert 'id="sales-scroll-hint"' in html


def test_login_submit_label_is_centered():
    from pathlib import Path

    css_path = Path(__file__).resolve().parents[1] / "static" / "css" / "login.css"
    css = css_path.read_text(encoding="utf-8")

    assert "#login-submit{" in css
    assert "text-align:center" in css


def test_customer_registration_creates_persistent_local_account(client, tmp_path, monkeypatch):
    import app as app_module

    monkeypatch.setattr(app_module, "CUSTOMERS_FILE", tmp_path / "customers.json")
    monkeypatch.setattr(app_module, "JSON_WORKSPACES_DIR", tmp_path / "workspaces")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setenv("APP_ENV", "development")

    customer = app_module.app.test_client()
    page = customer.get("/account/register")
    assert page.status_code == 200
    with customer.session_transaction() as session:
        csrf = session["csrf_token"]

    response = customer.post("/account/register", data={
        "csrf_token": csrf,
        "name": "Aarav",
        "email": "Aarav@example.com",
        "password": "correct-horse-battery",
        "confirm_password": "correct-horse-battery",
    })
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/admin")
    with customer.session_transaction() as session:
        assert session["role"] == "customer"
        assert "customer_name" not in session
        assert "authenticated" not in session

    account = customer.get("/account")
    assert account.status_code == 302
    assert account.headers["Location"].endswith("/admin")
    workspace = customer.get("/admin")
    assert workspace.status_code == 200

    stored = json.loads((tmp_path / "customers.json").read_text(encoding="utf-8"))
    assert len(stored) == 1
    assert stored[0]["email"] == "aarav@example.com"
    assert stored[0]["password_hash"] != "correct-horse-battery"


def test_customer_can_sign_in_again_with_same_password(client, tmp_path, monkeypatch):
    import app as app_module

    monkeypatch.setattr(app_module, "CUSTOMERS_FILE", tmp_path / "customers.json")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setenv("APP_ENV", "development")
    app_module._save_local_customers([{
        "id": "customer-1",
        "name": "Aarav",
        "email": "aarav@example.com",
        "password_hash": generate_password_hash("correct-horse-battery", method="scrypt"),
    }])

    customer = app_module.app.test_client()
    page = customer.get("/account/login")
    assert page.status_code == 200
    with customer.session_transaction() as session:
        csrf = session["csrf_token"]
    response = customer.post("/account/login", data={
        "csrf_token": csrf,
        "email": "AARAV@example.com",
        "password": "correct-horse-battery",
    })
    assert response.status_code == 302
    assert response.headers["Location"].endswith("/admin")


def test_customer_session_enters_its_private_workspace(client, tmp_path, monkeypatch):
    import app as app_module

    monkeypatch.setattr(app_module, "CUSTOMERS_FILE", tmp_path / "customers.json")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setenv("APP_ENV", "development")
    app_module._save_local_customers([{
        "id": "customer-2",
        "name": "Visitor",
        "email": "visitor@example.com",
        "password_hash": generate_password_hash("correct-horse-battery", method="scrypt"),
    }])

    customer = app_module.app.test_client()
    page = customer.get("/account/login")
    with customer.session_transaction() as session:
        csrf = session["csrf_token"]
    customer.post("/account/login", data={
        "csrf_token": csrf,
        "email": "visitor@example.com",
        "password": "correct-horse-battery",
    })

    admin_page = customer.get("/admin")
    assert admin_page.status_code == 200
    api_response = customer.get("/api/products")
    assert api_response.status_code == 200
    assert [product["id"] for product in api_response.get_json()] == [
        "P001", "P002", "P003", "P004", "P005"
    ]


def test_customer_registration_rejects_short_password(client, tmp_path, monkeypatch):
    import app as app_module

    monkeypatch.setattr(app_module, "CUSTOMERS_FILE", tmp_path / "customers.json")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setenv("APP_ENV", "development")

    customer = app_module.app.test_client()
    customer.get("/account/register")
    with customer.session_transaction() as session:
        csrf = session["csrf_token"]
    response = customer.post("/account/register", data={
        "csrf_token": csrf,
        "name": "Aarav",
        "email": "aarav@example.com",
        "password": "short",
        "confirm_password": "short",
    })
    assert response.status_code == 400
    assert b"at least 10 characters" in response.data.lower()


def test_local_workspaces_do_not_share_inventory(client, tmp_path, monkeypatch):
    import app as app_module

    monkeypatch.setattr(app_module, "CUSTOMERS_FILE", tmp_path / "customers.json")
    monkeypatch.setattr(app_module, "JSON_WORKSPACES_DIR", tmp_path / "workspaces")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setenv("APP_ENV", "development")
    app_module._save_local_customers([
        {
            "id": "workspace-owner-a",
            "name": "Owner A",
            "email": "a@example.com",
            "password_hash": generate_password_hash("correct-horse-battery", method="scrypt"),
        },
        {
            "id": "workspace-owner-b",
            "name": "Owner B",
            "email": "b@example.com",
            "password_hash": generate_password_hash("correct-horse-battery", method="scrypt"),
        },
    ])

    first = app_module.app.test_client()
    first.get("/login")
    with first.session_transaction() as session:
        csrf_a = session["csrf_token"]
    first.post("/login", data={"csrf_token": csrf_a, "email": "a@example.com", "password": "correct-horse-battery"})
    with first.session_transaction() as session:
        csrf_a = session["csrf_token"]
    created = first.post(
        "/api/products",
        headers={"X-CSRF-Token": csrf_a},
        json={"id": "A-001", "name": "Private Notebook", "price": 25, "quantity": 10},
    )
    assert created.status_code == 201

    second = app_module.app.test_client()
    second.get("/login")
    with second.session_transaction() as session:
        csrf_b = session["csrf_token"]
    second.post("/login", data={"csrf_token": csrf_b, "email": "b@example.com", "password": "correct-horse-battery"})
    other_inventory = second.get("/api/products")
    assert other_inventory.status_code == 200
    assert [item["id"] for item in other_inventory.get_json()] == [
        "P001", "P002", "P003", "P004", "P005"
    ]

    own_inventory = first.get("/api/products")
    assert [item["id"] for item in own_inventory.get_json()] == [
        "P001", "P002", "P003", "P004", "P005", "A-001"
    ]


def test_database_customer_creation_returns_workspace_id(monkeypatch):
    import app as app_module

    captured = {}

    class FakeDatabaseStore:
        def create_customer(self, customer):
            captured.update(customer)

    monkeypatch.setattr(app_module, "database_enabled", lambda: True)
    monkeypatch.setattr(app_module, "DATABASE_STORE", FakeDatabaseStore())

    customer = app_module._create_customer(
        "Database User", "database-user@example.com", "correct-horse-battery"
    )

    assert customer["workspace_id"] == customer["id"]
    assert captured["workspace_id"] == customer["id"]
    assert customer["email"] == "database-user@example.com"


def test_customer_auth_pages_include_password_visibility_controls():
    with app.test_client() as unauthenticated_client:
        response = unauthenticated_client.get("/register")

    html = response.get_data(as_text=True)
    assert response.status_code == 200
    assert 'data-password-toggle' in html
    assert 'aria-controls="password"' in html
    assert 'aria-controls="confirm_password"' in html
    assert '/static/js/customer-auth.js' in html


def test_customer_password_visibility_script_is_served():
    with app.test_client() as unauthenticated_client:
        response = unauthenticated_client.get("/static/js/customer-auth.js")

    assert response.status_code == 200
    javascript = response.get_data(as_text=True)
    assert 'input.type = reveal ? "text" : "password"' in javascript
    assert 'aria-pressed' in javascript


def test_new_local_customer_workspace_starts_with_five_products(tmp_path, monkeypatch):
    import app as app_module

    monkeypatch.setattr(app_module, "CUSTOMERS_FILE", tmp_path / "customers.json")
    monkeypatch.setattr(app_module, "JSON_WORKSPACES_DIR", tmp_path / "workspaces")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setenv("APP_ENV", "development")

    customer = app_module._create_customer(
        "Starter User", "starter@example.com", "correct-horse-battery"
    )
    workspace_file = app_module._workspace_state_file(customer["workspace_id"])
    state = json.loads(workspace_file.read_text(encoding="utf-8"))

    assert [product["id"] for product in state["products"]] == [
        "P001", "P002", "P003", "P004", "P005"
    ]
    assert [product["quantity"] for product in state["products"]] == [
        100, 200, 150, 80, 30
    ]


def test_existing_local_customer_gets_starter_products_on_first_workspace_access(
    tmp_path, monkeypatch
):
    import app as app_module

    monkeypatch.setattr(app_module, "CUSTOMERS_FILE", tmp_path / "customers.json")
    monkeypatch.setattr(app_module, "JSON_WORKSPACES_DIR", tmp_path / "workspaces")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setenv("APP_ENV", "development")
    app_module._save_local_customers([{
        "id": "existing-empty-workspace",
        "name": "Existing User",
        "email": "existing@example.com",
        "workspace_id": "existing-empty-workspace",
        "password_hash": generate_password_hash(
            "correct-horse-battery", method="scrypt"
        ),
    }])

    workspace_file = app_module._workspace_state_file("existing-empty-workspace")
    state = app_module._load_json_state(workspace_file)

    assert [product["id"] for product in state["products"]] == [
        "P001", "P002", "P003", "P004", "P005"
    ]


def test_admin_customer_accounts_page_lists_safe_account_details(client, tmp_path, monkeypatch):
    import app as app_module

    monkeypatch.setattr(app_module, "CUSTOMERS_FILE", tmp_path / "customers.json")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    monkeypatch.delenv("VERCEL", raising=False)
    monkeypatch.setenv("APP_ENV", "development")
    app_module._save_local_customers([{
        "id": "account-1",
        "name": "Aarav Sharma",
        "email": "aarav@example.com",
        "password_hash": "never-render-this-hash",
        "created_at": "2026-12-29T10:00:00+05:30",
        "last_login_at": "2026-12-29T11:00:00+05:30",
    }])

    admin = app_module.app.test_client()
    with admin.session_transaction() as session:
        session["authenticated"] = True
        session["role"] = "admin"
    response = admin.get("/admin/customers")
    html = response.get_data(as_text=True)

    assert response.status_code == 200
    assert "Customer Accounts" in html
    assert "Aarav Sharma" in html
    assert "aarav@example.com" in html
    assert "29 Dec 2026, 10:00 AM" in html
    assert "29 Dec 2026, 11:00 AM" in html
    assert "never-render-this-hash" not in html


def test_customer_cannot_access_admin_customer_accounts(client):
    customer = app.test_client()
    with customer.session_transaction() as session:
        session["role"] = "customer"
        session["customer_id"] = "customer-1"
        session["workspace_id"] = "customer-1"
    response = customer.get("/admin/customers")
    assert response.status_code == 403


def test_customer_accounts_link_is_only_visible_to_admin(client):
    admin = app.test_client()
    with admin.session_transaction() as session:
        session["authenticated"] = True
        session["role"] = "admin"
    admin_html = admin.get("/admin").get_data(as_text=True)
    assert 'href="/admin/customers"' in admin_html

    customer = app.test_client()
    with customer.session_transaction() as session:
        session["role"] = "customer"
        session["customer_id"] = "customer-1"
        session["workspace_id"] = "customer-1"
    customer_html = customer.get("/admin").get_data(as_text=True)
    assert 'href="/admin/customers"' not in customer_html
