
import json
from pathlib import Path

from flask import Flask, jsonify, render_template

app = Flask(__name__)

BASE_DIR = Path(__file__).resolve().parent
PRODUCTS_FILE = BASE_DIR / "data" / "products.json"


@app.route("/")
def home():
    return render_template("index.html")


@app.route("/api/products", methods=["GET"])
def get_products():
    try:
        with open(PRODUCTS_FILE, "r", encoding="utf-8") as file:
            products = json.load(file)

        return jsonify(products), 200

    except FileNotFoundError:
        return jsonify({"error": "Product data file not found"}), 404

    except json.JSONDecodeError:
        return jsonify({"error": "Invalid product data"}), 500


if __name__ == "__main__":
    app.run(debug=True)
