import json

import pytest

from app import app


@pytest.fixture
def client():
    app.config["TESTING"] = True

    with app.test_client() as test_client:
        yield test_client


def test_homepage(client):
    response = client.get("/")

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

    expected_fields = {"id", "name", "price", "quantity"}

    for product in products:
        assert set(product.keys()) == expected_fields


def test_missing_product_file(client, monkeypatch):
    monkeypatch.setattr(
        "app.PRODUCTS_FILE",
        "missing_products.json"
    )

    response = client.get("/api/products")

    assert response.status_code == 404
    assert response.get_json() == {
        "error": "Product data file not found"
    }


def test_invalid_product_json(client, tmp_path, monkeypatch):
    invalid_file = tmp_path / "invalid_products.json"
    invalid_file.write_text("{invalid json", encoding="utf-8")

    monkeypatch.setattr(
        "app.PRODUCTS_FILE",
        invalid_file
    )

    response = client.get("/api/products")

    assert response.status_code == 500
    assert response.get_json() == {
        "error": "Invalid product data"
    }



def create_test_products(tmp_path, monkeypatch):
    products_file = tmp_path / "products.json"
    sales_file = tmp_path / "sales.json"

    products = [
        {
            "id": "P001",
            "name": "Notebook",
            "price": 50.00,
            "quantity": 100
        }
    ]

    products_file.write_text(
        json.dumps(products),
        encoding="utf-8"
    )

    sales_file.write_text(
        "[]",
        encoding="utf-8"
    )

    monkeypatch.setattr("app.PRODUCTS_FILE", products_file)
    monkeypatch.setattr("app.SALES_FILE", sales_file)

    return products_file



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

    products = json.loads(products_file.read_text(encoding="utf-8"))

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
        "name": "Updated Notebook",
        "price": 60.00,
        "quantity": 150
    }

    response = client.put(
        "/api/products/P001",
        json=updated_product
    )

    assert response.status_code == 200

    products = json.loads(products_file.read_text(encoding="utf-8"))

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

    products = json.loads(products_file.read_text(encoding="utf-8"))

    assert len(products) == 0


def test_delete_nonexistent_product(client, tmp_path, monkeypatch):
    create_test_products(tmp_path, monkeypatch)

    response = client.delete("/api/products/P999")

    assert response.status_code == 404


def test_invalid_product_data_structure(client, tmp_path, monkeypatch):
    products_file = tmp_path / "products.json"

    products_file.write_text(
        '{"id": "P001", "name": "Notebook"}',
        encoding="utf-8"
    )

    monkeypatch.setattr("app.PRODUCTS_FILE", products_file)

    response = client.get("/api/products")

    assert response.status_code == 500
    assert response.get_json() == {
        "error": "Invalid product data"
    }


def test_product_file_write_error(client, tmp_path, monkeypatch):
    products_file = tmp_path / "products.json"

    products_file.write_text("[]", encoding="utf-8")

    monkeypatch.setattr("app.PRODUCTS_FILE", products_file)

    def fail_save(products):
        raise OSError("Simulated write failure")

    monkeypatch.setattr("app.save_products", fail_save)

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

    products = json.loads(products_file.read_text(encoding="utf-8"))
    products[0]["price"] = "invalid"

    products_file.write_text(
        json.dumps(products),
        encoding="utf-8"
    )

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

    products = json.loads(products_file.read_text(encoding="utf-8"))
    assert products[0]["quantity"] == 100


def test_checkout_successfully_deducts_stock(client, tmp_path, monkeypatch):
    products_file = create_test_products(tmp_path, monkeypatch)
    sales_file = tmp_path / "sales.json"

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

    products = json.loads(products_file.read_text(encoding="utf-8"))
    assert products[0]["quantity"] == 97

    sales = json.loads(sales_file.read_text(encoding="utf-8"))
    assert len(sales) == 1
    assert sales[0]["bill_id"] == bill["bill_id"]


def test_checkout_does_not_deduct_stock_when_save_fails(
    client, tmp_path, monkeypatch
):
    products_file = create_test_products(tmp_path, monkeypatch)
    sales_file = tmp_path / "sales.json"

    def fail_save(products):
        raise OSError("Simulated write failure")

    monkeypatch.setattr("app.save_products", fail_save)

    response = client.post(
        "/api/billing/checkout",
        json={
            "items": [{"id": "P001", "quantity": 3}],
            "discount": {"type": "fixed", "value": 0},
            "payment_method": "Cash"
        }
    )

    assert response.status_code == 500

    products = json.loads(
        products_file.read_text(encoding="utf-8")
    )
    sales = json.loads(
        sales_file.read_text(encoding="utf-8")
    )

    assert products[0]["quantity"] == 100
    assert sales == []


def test_checkout_does_not_partially_deduct_stock(
    client, tmp_path, monkeypatch
):
    products_file = create_test_products(tmp_path, monkeypatch)

    products = json.loads(
        products_file.read_text(encoding="utf-8")
    )

    products.append({
        "id": "P002",
        "name": "Blue Pen",
        "price": 10.00,
        "quantity": 2
    })

    products_file.write_text(
        json.dumps(products),
        encoding="utf-8"
    )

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

    updated_products = json.loads(
        products_file.read_text(encoding="utf-8")
    )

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
