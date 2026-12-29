# Stationery Desk — Stationery Shop Billing & Inventory System

A multi-user stationery shop management application built with **Python, Flask and PostgreSQL**. Users create an account, sign in, and work inside a private workspace for inventory, billing, dashboard insights and sales history.

<p align="center">
  <a href="https://stationerydesk.vercel.app/"><strong>Open Live Application ↗</strong></a>
  &nbsp;·&nbsp;
  <a href="https://stationerydesk.vercel.app/register">Create an Account ↗</a>
  &nbsp;·&nbsp;
  <a href="https://stationerydesk.vercel.app/login">Sign In ↗</a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.13">
  <img src="https://img.shields.io/badge/Flask-Backend-000000?style=flat-square&logo=flask&logoColor=white" alt="Flask">
  <img src="https://img.shields.io/badge/PostgreSQL-Database-4169E1?style=flat-square&logo=postgresql&logoColor=white" alt="PostgreSQL">
  <img src="https://img.shields.io/badge/Deployed-Vercel-000000?style=flat-square&logo=vercel&logoColor=white" alt="Vercel">
  <img src="https://img.shields.io/badge/Tests-pytest-0A9EDC?style=flat-square&logo=pytest&logoColor=white" alt="pytest">
</p>

---

## Assignment requirements

Stationery Desk v1.0 fulfills the original Python billing and inventory assignment:

| Requirement | Implementation |
|---|---|
| Maintain product names, prices and quantities | Inventory management |
| Display available products | Workspace product catalogue |
| Calculate customer bills | Billing and checkout |
| Apply discounts | Percentage or fixed discounts |
| Prevent purchases exceeding stock | Checkout stock validation |
| Update stock after a sale | Transactional stock deductions in PostgreSQL |
| Generate printable or text-based bills | Receipt generation |

## Product overview

Stationery Shop brings everyday shop operations into one browser-based workspace. Each registered account receives its own private workspace, pre-populated with the same five starter products. Products, stock levels, sales and dashboard data remain separate between accounts.

### How it works

1. **Visit the application** — unauthenticated visitors are directed to the sign-in page.
2. **Create an account or sign in** — registration is available from the sign-in experience.
3. **Enter your workspace** — after successful authentication, the user is redirected to the main application.
4. **Manage the shop** — use Dashboard, Inventory, Billing and Sales History inside that account's private workspace.

| Route | Purpose |
|---|---|
| `/` | Redirects unauthenticated visitors to sign in |
| `/login` | User sign-in |
| `/register` | New account registration |
| `/admin` | Authenticated application workspace |
| `/admin/login` | Separate legacy administrator sign-in |
| `/logout` | Customer workspace sign-out (POST) |

The legacy administrator's existing shop data is retained in a separate protected workspace; it is not exposed as a shared demo catalogue.

## Features

### Account access and private workspaces
- Account registration with name, email and password.
- Show/hide password controls on registration and sign-in, including independent visibility toggles for password and confirmation fields.
- Persistent sign-in using the registered email and password.
- Passwords are stored as Werkzeug scrypt hashes, never as plaintext.
- Session-based authentication, CSRF protection and login/registration throttling.
- Database-backed registration assigns the new account its own workspace identifier before the customer record is persisted.
- A dedicated workspace is created for each account and initialized with five starter products.
- Existing customer workspaces are also provisioned with the five-product starter catalogue.
- Starter inventory is scoped to the customer's workspace; the legacy administrator's sales and workspace are not copied or exposed.
- Backend data operations are scoped to the authenticated workspace.
- One account cannot access another account's products, sales or dashboard data.

### Dashboard
- View workspace-level sales and operational summaries.
- Monitor product count and low-stock information.
- Dashboard figures are calculated from the active workspace's records.

### Product inventory
- View products, identifiers, prices and available quantities.
- Every customer workspace starts with the same five starter products, including workspaces created by new registrations and existing customer accounts.
- Add, edit and delete product records.
- Monitor low-stock items.
- Keep inventory changes within the active workspace.

### Billing and checkout
- Add products to a bill and adjust quantities.
- Validate product availability before checkout.
- Calculate subtotals and apply percentage or fixed discounts.
- Record Cash or UPI as the in-store payment method.
- Deduct sold quantities from the active workspace's inventory.
- Generate a bill record and receipt.
- Use checkout idempotency protection to prevent duplicate sales when a request is retried.

### Sales history
- Review previous sales within the active workspace.
- View bill details and recorded sale items.
- Keep sales and sale-item records isolated by workspace.

## Technology stack

| Layer | Technology |
|---|---|
| Backend | Python 3.13, Flask |
| Frontend | HTML, CSS, vanilla JavaScript |
| Production database | PostgreSQL |
| Local development storage | JSON |
| Database driver | psycopg |
| Authentication | Werkzeug password hashing, Flask sessions |
| Testing | pytest |
| Hosting | Vercel |
| Version control | Git and GitHub |

## Architecture and data isolation

### Workspace model

Each account is associated with a workspace. Products, sales and sale items carry a workspace identifier, and database operations filter by the active authenticated workspace. Composite constraints keep related sales and sale-item records within the same workspace.

The pre-existing administrator/shop records remain assigned to the protected `legacy-admin` workspace. New customer accounts do not inherit or see the administrator's workspace or sales; each receives its own workspace and five starter product records. Existing customer workspaces are provisioned with the same starter catalogue without importing legacy administrator sales.

### Storage modes

- **Local development:** When `DATABASE_URL` is not set, the application stores the legacy administrator data in the canonical `data/store.json` file. Account workspaces use separate hashed workspace files under `data/workspaces/`; customer workspaces are initialized with the five starter products.
- **Production:** When `DATABASE_URL` is set, account, product, sale, sale-item, checkout, dashboard and sales-history operations use PostgreSQL. Checkout and stock deductions are handled transactionally.

Schema changes are versioned and applied explicitly. Normal application startup and requests do not run schema migrations automatically.

> JSON storage is intended for local development on a shared local filesystem. Use PostgreSQL for deployed environments, particularly serverless deployments where independent instances do not share a reliable local filesystem.

## Security

The application includes:
- Werkzeug scrypt password hashing for customer passwords.
- Server-side session authentication and workspace selection.
- Workspace-scoped database queries and writes.
- CSRF protection for state-changing requests.
- Login and registration throttling.
- Accessible password visibility controls that let users reveal or conceal password input without changing the submitted value.
- HTTP-only and SameSite session-cookie settings, with secure cookies enabled for HTTPS deployments.
- Parameterized PostgreSQL queries.
- Checkout idempotency protection.
- Security response headers.

The legacy administrator sign-in is separate from normal user account sign-in. Do not commit secrets, database connection strings, plaintext passwords or password hashes to the repository.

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

### 4. Configure the application

Set the following environment variables:

```text
SECRET_KEY=<long-random-secret>
SESSION_COOKIE_SECURE=false
```

For local HTTP development, `SESSION_COOKIE_SECURE=false` allows the browser to send the session cookie over localhost. Use `true` when serving over HTTPS.

If you also need the separate legacy administrator sign-in locally, configure:

```text
ADMIN_USERNAME=<administrator-username>
ADMIN_PASSWORD_HASH=<werkzeug-password-hash>
```

Generate a password hash locally:

```bash
python -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('replace-this-password'))"
```

Use your own strong password. Do not put the plaintext password or generated hash in source control.

### 5. Start the application

```bash
python app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000), create an account at **Register**, and sign in to open your workspace.

## PostgreSQL configuration

Configure a PostgreSQL connection string:

```text
DATABASE_URL=postgresql://<user>:<password>@<host>/<database>?sslmode=require
```

Apply pending migrations explicitly:

```bash
python database.py migrate
```

The migration runner uses a PostgreSQL advisory lock and records applied versions in `schema_migrations`. Review the target database and back up important data before applying migrations. The migration command does not automatically import local JSON records into PostgreSQL.

## Run tests

Install the project dependencies, then run:

```bash
python -m pytest -v
```

The GitHub Actions workflow runs the backend test suite with Python 3.13 and checks Python syntax on pushes and pull requests targeting configured branches.

## Deployment

The production application is hosted on Vercel. Production database migration v5 has been applied, and the five-product starter catalogue is provisioned for existing customer workspaces and new registrations:


**[https://stationerydesk.vercel.app](https://stationerydesk.vercel.app)**

Production configuration uses environment variables, including:

```text
DATABASE_URL=<managed-postgresql-connection-string>
SECRET_KEY=<long-random-secret>
SESSION_COOKIE_SECURE=true
```

The separate legacy administrator sign-in also uses `ADMIN_USERNAME` and `ADMIN_PASSWORD_HASH`. Keep production and preview databases and credentials isolated. Apply reviewed schema migrations to the intended PostgreSQL environment before deploying code that depends on them. Never commit environment-variable values to Git.

## Project structure

```text
stationery-shop-system/
├── data/                     # Local JSON data (generated / gitignored)
│   └── workspaces/           # Separate local account workspace files
├── templates/                # Flask HTML templates
├── static/
│   ├── css/                  # Application and authentication styles
│   ├── js/                   # Frontend interactions and API calls
│   └── assets/
├── tests/                    # Automated backend tests
├── app.py                    # Flask application, authentication and routes
├── database.py               # PostgreSQL adapter and versioned migrations
├── requirements.txt
├── vercel.json
└── README.md
```

## Current scope

The deployed application focuses on private shop-management workspaces: inventory, in-store billing, dashboard summaries and sales history.

It does **not** currently provide a customer-facing online shopping checkout, online payment gateway, delivery management, customer order tracking or password-recovery workflow. The Cash and UPI options refer to payment recording for in-store billing.

## Project status

**v1.0 · Completed · Deployed · Multi-user private workspaces**

Live application: [stationerydesk.vercel.app](https://stationerydesk.vercel.app/)  
Source code: [github.com/nrx86/stationery-shop-system](https://github.com/nrx86/stationery-shop-system)

---

Built by **NR86 — Nikhil Raj**.
