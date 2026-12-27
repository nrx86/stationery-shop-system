import json
import math
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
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


@app.route("/api/billing/calculate", methods=["POST"])
def calculate_bill():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "Invalid billing data"}), 400

    items = data.get("items")
    discount = data.get("discount", {"type": "percentage", "value": 0})

    if not isinstance(items, list) or not items:
        return jsonify({"error": "At least one cart item is required"}), 400

    if not isinstance(discount, dict):
        return jsonify({"error": "Invalid discount data"}), 400

    discount_type = discount.get("type")
    discount_value = discount.get("value")

    if discount_type not in ("percentage", "fixed"):
        return jsonify({"error": "Discount type must be percentage or fixed"}), 400

    if isinstance(discount_value, bool) or not isinstance(
        discount_value, (int, float)
    ):
        return jsonify({"error": "Discount value must be a valid number"}), 400

    try:
        discount_value = Decimal(str(discount_value))

        if not discount_value.is_finite() or discount_value < 0:
            raise InvalidOperation

        if discount_type == "percentage" and discount_value > 100:
            return jsonify({
                "error": "Percentage discount cannot exceed 100"
            }), 400

        products = read_products()
        product_lookup = {
            product["id"]: product for product in products
        }

        subtotal = Decimal("0.00")
        seen_ids = set()

        for item in items:
            if not isinstance(item, dict):
                return jsonify({"error": "Invalid cart item"}), 400

            product_id = item.get("id")
            quantity = item.get("quantity")

            if not isinstance(product_id, str) or not product_id.strip():
                return jsonify({"error": "Invalid product ID"}), 400

            if isinstance(quantity, bool) or not isinstance(quantity, int):
                return jsonify({
                    "error": "Quantity must be a whole number"
                }), 400

            if quantity <= 0:
                return jsonify({
                    "error": "Quantity must be greater than zero"
                }), 400

            if product_id in seen_ids:
                return jsonify({
                    "error": "Duplicate product IDs are not allowed"
                }), 400

            seen_ids.add(product_id)

            product = product_lookup.get(product_id)

            if product is None:
                return jsonify({"error": "Product not found"}), 400

            try:
                price = Decimal(str(product["price"]))

            except (InvalidOperation, ValueError, TypeError):
                return jsonify({"error": "Invalid product price"}), 500

            if not price.is_finite() or price < 0:
                return jsonify({"error": "Invalid product price"}), 500

            subtotal += price * quantity

        subtotal = subtotal.quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

        if discount_type == "percentage":
            discount_amount = subtotal * discount_value / Decimal("100")
        else:
            discount_amount = discount_value

        discount_amount = discount_amount.quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

        if discount_amount > subtotal:
            return jsonify({
                "error": "Discount cannot exceed the subtotal"
            }), 400

        total = (subtotal - discount_amount).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

        return jsonify({
            "subtotal": str(subtotal),
            "discount_type": discount_type,
            "discount_value": str(discount_value),
            "discount_amount": str(discount_amount),
            "total": str(total)
        }), 200

    except InvalidOperation:
        return jsonify({"error": "Invalid billing values"}), 400

    except FileNotFoundError:
        return jsonify({"error": "Product data file not found"}), 404

    except (json.JSONDecodeError, KeyError, ValueError):
        return jsonify({"error": "Invalid product data"}), 500

    except OSError:
        return jsonify({"error": "Unable to access product data"}), 500


@app.route("/api/billing/checkout", methods=["POST"])
def checkout():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "Invalid billing data"}), 400

    items = data.get("items")
    discount = data.get(
        "discount",
        {"type": "percentage", "value": 0}
    )

    if not isinstance(items, list) or not items:
        return jsonify({"error": "At least one cart item is required"}), 400

    if not isinstance(discount, dict):
        return jsonify({"error": "Invalid discount data"}), 400

    discount_type = discount.get("type")
    discount_value = discount.get("value")

    if discount_type not in ("percentage", "fixed"):
        return jsonify({
            "error": "Discount type must be percentage or fixed"
        }), 400

    if isinstance(discount_value, bool) or not isinstance(
        discount_value, (int, float)
    ):
        return jsonify({
            "error": "Discount value must be a valid number"
        }), 400

    try:
        discount_value = Decimal(str(discount_value))

        if not discount_value.is_finite() or discount_value < 0:
            raise InvalidOperation

        if discount_type == "percentage" and discount_value > 100:
            return jsonify({
                "error": "Percentage discount cannot exceed 100"
            }), 400

        products = read_products()

        product_lookup = {
            product["id"]: product for product in products
        }

        subtotal = Decimal("0.00")
        seen_ids = set()
        checkout_items = []

        # Validate every item before changing inventory.
        for item in items:
            if not isinstance(item, dict):
                return jsonify({"error": "Invalid cart item"}), 400

            product_id = item.get("id")
            quantity = item.get("quantity")

            if not isinstance(product_id, str) or not product_id.strip():
                return jsonify({"error": "Invalid product ID"}), 400

            if isinstance(quantity, bool) or not isinstance(quantity, int):
                return jsonify({
                    "error": "Quantity must be a whole number"
                }), 400

            if quantity <= 0:
                return jsonify({
                    "error": "Quantity must be greater than zero"
                }), 400

            if product_id in seen_ids:
                return jsonify({
                    "error": "Duplicate product IDs are not allowed"
                }), 400

            seen_ids.add(product_id)

            product = product_lookup.get(product_id)

            if product is None:
                return jsonify({"error": "Product not found"}), 400

            available_stock = product.get("quantity")

            if (
                isinstance(available_stock, bool)
                or not isinstance(available_stock, int)
                or available_stock < 0
            ):
                return jsonify({
                    "error": "Invalid product stock data"
                }), 500

            if quantity > available_stock:
                return jsonify({
                    "error": f"Insufficient stock for {product['name']}"
                }), 400

            try:
                price = Decimal(str(product["price"]))

            except (InvalidOperation, ValueError, TypeError):
                return jsonify({"error": "Invalid product price"}), 500

            if not price.is_finite() or price < 0:
                return jsonify({"error": "Invalid product price"}), 500

            subtotal += price * quantity

            checkout_items.append({
                "product": product,
                "quantity": quantity
            })

        subtotal = subtotal.quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP
        )

        if discount_type == "percentage":
            discount_amount = subtotal * discount_value / Decimal("100")
        else:
            discount_amount = discount_value

        discount_amount = discount_amount.quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP
        )

        if discount_amount > subtotal:
            return jsonify({
                "error": "Discount cannot exceed the subtotal"
            }), 400

        total = (subtotal - discount_amount).quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP
        )

        # All validation passed. Now deduct stock.
        for checkout_item in checkout_items:
            checkout_item["product"]["quantity"] -= (
                checkout_item["quantity"]
            )

        # Persist the updated inventory.
        save_products(products)

        return jsonify({
            "message": "Bill finalized successfully",
            "subtotal": str(subtotal),
            "discount_type": discount_type,
            "discount_value": str(discount_value),
            "discount_amount": str(discount_amount),
            "total": str(total)
        }), 200

    except InvalidOperation:
        return jsonify({"error": "Invalid billing values"}), 400

    except FileNotFoundError:
        return jsonify({"error": "Product data file not found"}), 404

    except (json.JSONDecodeError, KeyError, ValueError):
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
