
import json
import math
from pathlib import Path

from flask import Flask, jsonify, render_template, request

app = Flask(__name__)

BASE_DIR = Path(__file__).resolve().parent
PRODUCTS_FILE = BASE_DIR / "data" / "products.json"


@app.route("/")
def home():
    return render_template("index.html")


def read_products():
    with open(PRODUCTS_FILE, "r", encoding="utf-8") as file:
        products = json.load(file)

    if not isinstance(products, list):
        raise ValueError("Product data must be a list")

    return products


def save_products(products):
    temporary_file = PRODUCTS_FILE.with_suffix(".tmp")

    with open(temporary_file, "w", encoding="utf-8") as file:
        json.dump(products, file, indent=4)

    temporary_file.replace(PRODUCTS_FILE)


def validate_product(data):
    if not isinstance(data, dict):
        return None, "Invalid product data"

    product_id = data.get("id")
    name = data.get("name")
    price = data.get("price")
    quantity = data.get("quantity")

    if not isinstance(product_id, str) or not product_id.strip():
        return None, "Product ID is required"

    if not isinstance(name, str) or not name.strip():
        return None, "Product name is required"

    if isinstance(price, bool) or not isinstance(price, (int, float)):
        return None, "Price must be a valid number"

    if not math.isfinite(price) or price < 0:
        return None, "Price must be a non-negative number"

    if isinstance(quantity, bool) or not isinstance(quantity, int):
        return None, "Quantity must be a whole number"

    if quantity < 0:
        return None, "Quantity cannot be negative"

    product = {
        "id": product_id.strip(),
        "name": name.strip(),
        "price": round(price, 2),
        "quantity": quantity
    }

    return product, None


@app.route("/api/products", methods=["GET"])
def get_products():
    try:
        products = read_products()
        return jsonify(products), 200

    except FileNotFoundError:
        return jsonify({"error": "Product data file not found"}), 404

    except (json.JSONDecodeError, ValueError):
        return jsonify({"error": "Invalid product data"}), 500

    except OSError:
        return jsonify({"error": "Unable to access product data"}), 500


@app.route("/api/products", methods=["POST"])
def add_product():
    data = request.get_json(silent=True)
    product, error = validate_product(data)

    if error:
        return jsonify({"error": error}), 400

    try:
        products = read_products()

        for existing_product in products:
            if existing_product["id"] == product["id"]:
                return jsonify({"error": "Product ID already exists"}), 409

        products.append(product)
        save_products(products)

        return jsonify({
            "message": "Product added successfully",
            "product": product
        }), 201

    except FileNotFoundError:
        return jsonify({"error": "Product data file not found"}), 404

    except (json.JSONDecodeError, ValueError):
        return jsonify({"error": "Invalid product data"}), 500

    except OSError:
        return jsonify({"error": "Unable to access product data"}), 500


@app.route("/api/products/<product_id>", methods=["PUT"])
def update_product(product_id):
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "Invalid product data"}), 400

    updated_data = {
        "id": product_id,
        "name": data.get("name"),
        "price": data.get("price"),
        "quantity": data.get("quantity")
    }

    product, error = validate_product(updated_data)

    if error:
        return jsonify({"error": error}), 400

    try:
        products = read_products()

        for index, existing_product in enumerate(products):
            if existing_product["id"] == product_id:
                products[index] = product
                save_products(products)

                return jsonify({
                    "message": "Product updated successfully",
                    "product": product
                }), 200

        return jsonify({"error": "Product not found"}), 404

    except FileNotFoundError:
        return jsonify({"error": "Product data file not found"}), 404

    except (json.JSONDecodeError, ValueError):
        return jsonify({"error": "Invalid product data"}), 500

    except OSError:
        return jsonify({"error": "Unable to access product data"}), 500


@app.route("/api/products/<product_id>", methods=["DELETE"])
def delete_product(product_id):
    try:
        products = read_products()

        for index, product in enumerate(products):
            if product["id"] == product_id:
                deleted_product = products.pop(index)
                save_products(products)

                return jsonify({
                    "message": "Product deleted successfully",
                    "product": deleted_product
                }), 200

        return jsonify({"error": "Product not found"}), 404

    except FileNotFoundError:
        return jsonify({"error": "Product data file not found"}), 404

    except (json.JSONDecodeError, ValueError):
        return jsonify({"error": "Invalid product data"}), 500

    except OSError:
        return jsonify({"error": "Unable to access product data"}), 500


if __name__ == "__main__":
    app.run(debug=True)
