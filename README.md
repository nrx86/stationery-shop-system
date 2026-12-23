# Stationery Shop Billing & Inventory System

A Python-based stationery shop management system built using Flask, HTML, CSS and JavaScript.

The main aim of this project is to make product management, billing and inventory tracking easier for a stationery shop.

## Current Progress

### Completed

- Created the Flask application.
- Added product data using JSON.
- Created an API to fetch product details.
- Designed the product inventory page.
- Connected the frontend with the backend using JavaScript Fetch API.
- Displayed product names, prices and available stock.
- Added automated tests using pytest.

### Upcoming Features

- Add and manage products.
- Customer billing system.
- Automatic bill calculation.
- Discount based on purchase amount.
- Stock validation before purchase.
- Automatic stock updates after a sale.
- Bill generation.

## Tech Stack

- Python
- Flask
- HTML
- CSS
- JavaScript
- JSON
- Pytest
- Git and GitHub

## Project Structure

```text
stationery-shop-system/
│
├── backend/
├── data/
│   └── products.json
├── bills/
├── templates/
│   └── index.html
├── static/
│   ├── css/
│   ├── js/
│   └── assets/
├── tests/
│   └── test_app.py
├── app.py
├── requirements.txt
├── README.md
└── .gitignore
```

## How to Run the Project

### 1. Clone the repository

```bash
git clone <repository-url>
cd stationery-shop-system
```

### 2. Create a virtual environment

```bash
python -m venv .venv
```

### 3. Activate the environment

For Git Bash:

```bash
source .venv/Scripts/activate
```

### 4. Install the required packages

```bash
python -m pip install -r requirements.txt
```

### 5. Run the application

```bash
python app.py
```

Open the following URL in your browser:

`http://127.0.0.1:5000/`

## Run Tests

To run the automated tests:

```bash
python -m pytest -v
```

Current test results: **6 passed**

## Project Status

The basic application setup and product catalogue are completed and tested.

Further development will focus on billing, stock management and the remaining required features.
