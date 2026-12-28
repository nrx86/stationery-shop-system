# Stationery Shop Billing & Inventory System

A Flask-based stationery shop application with a public product catalogue and customer accounts alongside a separate private administrator workspace for inventory, billing, sales history, and shop performance.

**Live application:** [stationerydesk.vercel.app](https://stationerydesk.vercel.app/)  
**Customer storefront:** Open the homepage to browse the public catalogue, create a customer account, or sign in. Administrator sign-in is available at `/login` and the private workspace at `/admin`.  
**Repository:** [nrx86/stationery-shop-system](https://github.com/nrx86/stationery-shop-system)

---

## Overview

The project brings essential shop operations into one workspace. An administrator can maintain the product catalogue, monitor stock, prepare bills, record completed sales, and review shop activity.

The application is built with a lightweight Flask backend and a responsive browser-based interface. Local development uses JSON persistence, while the deployed production environment uses PostgreSQL.

## Current features

### Public customer experience

- Public homepage with a read-only product catalogue and availability labels.
- Customer registration with email, name, and a password chosen by the customer.
- Persistent customer sign-in using the same email and password on future visits.
- Customer and administrator sessions are separate; customer accounts cannot access administrative pages or APIs.
- Passwords are stored as Werkzeug scrypt hashes, never as plaintext.
- Online ordering, payment, order history, and email-based password recovery are not implemented yet.

### Administrator workspace

- Private administrator sign-in and logout.
- Inventory, billing, dashboard, and sales-history sections.
- Session-based access control for protected pages and APIs.

### Product inventory

- View the product catalogue with product IDs, prices, and available quantities.
- Add, edit, and delete product records.
- Monitor low-stock items.

### Billing and checkout

- Add products to a bill and adjust quantities.
- Validate product availability before checkout.
- Calculate subtotals and apply percentage or fixed discounts.
- Record Cash or UPI as the in-store payment method.
- Deduct sold quantities from inventory.
- Generate a bill record and receipt.
- Use checkout idempotency protection to prevent duplicate sales when a request is retried.

### Dashboard and sales history

- Review total sales, completed bills, product count, and low-stock count.
- View previous sales and their bill details.

## Technology

| Layer | Technology |
|---|---|
| Backend | Python 3.13, Flask |
| Frontend | HTML, CSS, vanilla JavaScript |
| Production database | PostgreSQL |
| Local development storage | JSON |
| Database driver | psycopg |
| Testing | pytest |
| Hosting | Vercel |
| Version control | Git and GitHub |

## Architecture and data storage

The application supports two storage modes:

- **Local development:** When `DATABASE_URL` is not set, products and sales are stored together in `data/store.json`. Writes use a temporary file and atomic replacement, with a cross-process file lock. The older `products.json` and `sales.json` files are treated as one-time import sources when the canonical store file is first created.
- **Production:** When `DATABASE_URL` is set, product, sale, checkout, dashboard, and sales-history operations use PostgreSQL. Checkout and stock deductions are handled transactionally.

Database schema changes are versioned and applied explicitly. Normal application startup and requests do not run schema migrations automatically. Migration 3 adds persistent customer accounts; run `python database.py migrate` before deploying this release.

> The local JSON store is intended for development on a shared local filesystem. Production deployments should use PostgreSQL rather than JSON files across independent serverless instances.

## Security

The project includes several application-level safeguards:

- Administrator credentials are configured through environment variables; only a Werkzeug password hash is stored in the deployment configuration.
- Customer passwords are stored as scrypt password hashes in PostgreSQL in production; local development uses a separate JSON customer store.
- Customer registration and sign-in use persistent request throttling. Customer sessions cannot access administrator routes or APIs.
- Session cookies use HTTP-only and SameSite settings, with secure cookies enabled for HTTPS deployments.
- CSRF tokens protect authenticated state-changing requests.
- Failed administrator sign-in attempts are rate-limited. Production uses PostgreSQL-backed shared throttling.
- Security response headers are added by the Flask application.
- Protected API routes require an authenticated administrator session.
- Checkout requests use idempotency keys to guard against duplicate sale creation.

Security controls still require ongoing review and deployment configuration. Do not commit secrets, database connection strings, plaintext passwords, or password hashes to the repository.

## Run locally

### 1. Clone the repository

```bash
git clone https://github.com/nrx86/stationery-shop-system.git
cd stationery-shop-system
```

### 2. Create and activate a virtual environment

**Windows / Git Bash**

```bash
python -m venv .venv
source .venv/Scripts/activate
```

**macOS / Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### 3. Install dependencies

```bash
python -m pip install -r requirements.txt
```

### 4. Configure administrator access

Set the following environment variables before starting the app:

```text
SECRET_KEY=<long-random-secret>
ADMIN_USERNAME=admin
ADMIN_PASSWORD_HASH=<werkzeug-password-hash>
SESSION_COOKIE_SECURE=false
```

Generate a password hash locally:

```bash
python -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('replace-this-password'))"
```

Use your own strong password in place of the example. Do not put the plaintext password or generated hash in source control.

For local HTTP development, `SESSION_COOKIE_SECURE=false` allows the browser to send the session cookie over localhost. Set it to `true` when serving over HTTPS.

### 5. Start the application

```bash
python app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000) in your browser.

## PostgreSQL configuration

To run the application with PostgreSQL, configure:

```text
DATABASE_URL=postgresql://<user>:<password>@<host>/<database>?sslmode=require
```

Then apply pending schema migrations explicitly:

```bash
python database.py migrate
```

The migration runner uses a PostgreSQL advisory lock and records applied versions in `schema_migrations`. Review the target database and back up important data before applying migrations. The migration command does not automatically import local JSON records into PostgreSQL.

## Run tests

Install the project dependencies, then run:

```bash
python -m pytest -v
```

The GitHub Actions workflow runs the backend test suite with Python 3.13 and checks Python syntax on pushes and pull requests targeting the configured branches.

## Deployment

The application is deployed on Vercel:

**[https://stationerydesk.vercel.app](https://stationerydesk.vercel.app)**

Configure the following environment variables in the Vercel project:

```text
DATABASE_URL=<managed-postgresql-connection-string>
SECRET_KEY=<long-random-secret>
ADMIN_USERNAME=admin
ADMIN_PASSWORD_HASH=<werkzeug-password-hash>
SESSION_COOKIE_SECURE=true
```

Before deploying a new database environment, apply the reviewed schema migrations to its PostgreSQL database. Keep production and preview databases and credentials isolated. Never commit environment-variable values to Git.

## Project structure

```text
stationery-shop-system/
├── backend/                  # Backend package
├── data/
│   ├── products.json         # Legacy local import source
│   ├── sales.json            # Legacy local import source
│   └── store.json            # Canonical local state (generated, gitignored)
├── bills/                    # Local bill-related files
├── templates/
│   ├── index.html            # Administrator workspace
│   └── login.html            # Administrator sign-in
├── static/
│   ├── css/                  # Base styles, themes, and motion layers
│   ├── js/                   # Frontend interactions and API calls
│   └── assets/
├── tests/                    # Automated tests
├── app.py                    # Flask application and routes
├── database.py               # PostgreSQL adapter and versioned migrations
├── requirements.txt
├── vercel.json
└── README.md
```

## Current scope and roadmap

This repository currently implements the **private administrator workspace** for in-store shop operations.

The broader product direction may include a public customer storefront and online ordering alongside in-store collection. Customer accounts, guest checkout, online payment integration, delivery coverage and pricing, payment confirmation, and refund handling are not part of the current implemented feature set.

## Project status

**Deployed · Active development**

The application has a production deployment and PostgreSQL-backed persistence. Continue validating the live sign-in, inventory, billing, sales-history, and receipt workflows as development progresses.

---

Built as a practical software engineering project by **NR86**.
