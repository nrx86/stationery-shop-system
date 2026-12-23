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

    monkeypatch.setattr("app.PRODUCTS_FILE", products_file)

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
