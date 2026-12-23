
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
