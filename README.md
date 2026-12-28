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
│   ├── products.json       # legacy import source
│   ├── sales.json          # legacy import source
│   └── store.json          # generated canonical local state (gitignored)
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

### Configure admin access

The application requires an admin username and a Werkzeug password hash. Set
these environment variables before starting the server:

```text
SECRET_KEY=<long-random-secret>
ADMIN_USERNAME=admin
ADMIN_PASSWORD_HASH=<werkzeug-password-hash>
SESSION_COOKIE_SECURE=false
```

Generate a password hash without storing the plaintext password in the project:

```bash
python -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('replace-this-password'))"
```

Set `SESSION_COOKIE_SECURE=true` when serving the application over HTTPS.

Checkout requests also require an `Idempotency-Key`; the frontend generates one
per checkout attempt so a retried request cannot create a second sale.

### Production database mode

Set `DATABASE_URL` to enable the PostgreSQL storage adapter:

```text
DATABASE_URL=postgresql://<user>:<password>@<host>/<database>?sslmode=require
```

When `DATABASE_URL` is absent, local development uses one canonical
`data/store.json` document containing both products and sales. Each update is
written to a temporary file, flushed, and atomically replaces the previous
state. A cross-process file lock serializes JSON reads and writes across local
application workers; the process-local lock alone is not treated as sufficient.

On first JSON-mode access, if `data/store.json` does not exist, the application
imports the existing `data/products.json` and `data/sales.json` files once.
The legacy files are left untouched as a recovery copy. After import,
`store.json` is authoritative; subsequent requests do not merge or reread the
legacy files. The canonical state file and its lock/temp files are ignored by
Git.

When `DATABASE_URL` is present, products, sales, checkout transactions,
dashboard summaries and sales history use PostgreSQL tables and transactions.
PostgreSQL checkout remains a single database transaction with row locking and
idempotency protection. Schema changes are applied only through the explicit,
versioned migration command; normal application requests never execute schema
DDL.

The JSON backend is intended for local development and a single shared
filesystem. It is not a substitute for a shared transactional database across
independent serverless instances; production deployments must use PostgreSQL.

After setting `DATABASE_URL`, run this once for the target database before
starting or deploying the application:

```bash
python database.py migrate
```

The migration command uses a PostgreSQL advisory lock, records applied
versions in `schema_migrations`, and is safe to re-run. It does not import
JSON records. Review and back up the target database before applying schema
changes. Do not run this command against production until the migration has
been reviewed and separately approved.

The application does not automatically import, overwrite or migrate the
existing JSON data files. A separately reviewed migration is required before
using existing local records in production.

### Vercel deployment preparation

The included `vercel.json` points Vercel at the top-level Flask app and keeps
local tests, caches, and JSON data out of the deployed function bundle.
Configure these Vercel environment variables before deployment:

```text
DATABASE_URL=<managed-postgresql-connection-string>
SECRET_KEY=<long-random-secret>
ADMIN_USERNAME=admin
ADMIN_PASSWORD_HASH=<werkzeug-password-hash>
SESSION_COOKIE_SECURE=true
```

Apply the PostgreSQL schema explicitly with `python database.py migrate`
before deploying. The application does not import JSON records into PostgreSQL.
Create and verify a separate data-import plan before moving any local products
or sales into a production database.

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

Current test results: **39 passed**

## Project Status

The basic application setup and product catalogue are completed and tested.

Further development will focus on billing, stock management and the remaining required features.
