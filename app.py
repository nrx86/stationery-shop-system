
import hashlib
import hmac
import json
import math
import os
import secrets
import threading
import tempfile
import time
import uuid
from contextlib import contextmanager
from datetime import datetime
from zoneinfo import ZoneInfo
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from functools import wraps
from pathlib import Path

from flask import (
    Flask,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
    has_request_context,
)
from werkzeug.security import check_password_hash, generate_password_hash

from database import (
    DatabaseConflictError,
    DatabaseError,
    PostgresStore,
    DEFAULT_WORKSPACE_PRODUCTS,
)

app = Flask(__name__)

def _is_production_environment():
    return (
        os.environ.get("VERCEL", "").lower() in {"1", "true", "yes"}
        or os.environ.get("APP_ENV", "").lower() == "production"
        or os.environ.get("FLASK_ENV", "").lower() == "production"
    )


def _configured_secret_key():
    configured_key = os.environ.get("SECRET_KEY")

    if configured_key:
        return configured_key

    if _is_production_environment():
        raise RuntimeError(
            "SECRET_KEY must be configured in production deployments"
        )

    return secrets.token_hex(32)


def _secure_session_cookie():
    override = os.environ.get("SESSION_COOKIE_SECURE")

    if override is not None:
        return override.lower() in {"1", "true", "yes"}

    return _is_production_environment()


app.config.update(
    SECRET_KEY=_configured_secret_key(),
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE="Lax",
    SESSION_COOKIE_SECURE=_secure_session_cookie(),
)

@app.after_request
def add_security_headers(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault(
        "Permissions-Policy",
        "camera=(), microphone=(), geolocation=()"
    )
    response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")

    if request.path in {
        url_for("login"),
        url_for("customer_login"),
        url_for("customer_register"),
        url_for("customer_account"),
        url_for("storefront"),
        url_for("home"),
    }:
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; "
            "base-uri 'self'; "
            "form-action 'self'; "
            "frame-ancestors 'none'; "
            "object-src 'none'; "
            "script-src 'self'; "
            "style-src 'self'; "
            "img-src 'self' data:; "
            "connect-src 'self'"
        )

    return response


DATA_LOCK = threading.RLock()
LOGIN_ATTEMPT_LOCK = threading.Lock()
LOGIN_ATTEMPTS = {}
LOGIN_ATTEMPT_LIMIT = 5
LOGIN_ATTEMPT_WINDOW_SECONDS = 15 * 60


def _login_throttle_key(configured_username):
    message = f"admin-login:{configured_username.casefold()}".encode("utf-8")
    secret = app.config["SECRET_KEY"]
    if isinstance(secret, str):
        secret = secret.encode("utf-8")
    return hmac.new(secret, message, hashlib.sha256).hexdigest()


def _local_login_throttle(key_digest):
    now = time.monotonic()
    with LOGIN_ATTEMPT_LOCK:
        entry = LOGIN_ATTEMPTS.get(key_digest)
        if not entry or now - entry["started_at"] >= LOGIN_ATTEMPT_WINDOW_SECONDS:
            LOGIN_ATTEMPTS.pop(key_digest, None)
            return None
        if entry["attempts"] >= LOGIN_ATTEMPT_LIMIT:
            return {
                "attempts": entry["attempts"],
                "retry_after": max(
                    1,
                    int(LOGIN_ATTEMPT_WINDOW_SECONDS - (now - entry["started_at"]))
                )
            }
    return None


def _record_local_login_failure(key_digest):
    now = time.monotonic()
    with LOGIN_ATTEMPT_LOCK:
        entry = LOGIN_ATTEMPTS.get(key_digest)
        if not entry or now - entry["started_at"] >= LOGIN_ATTEMPT_WINDOW_SECONDS:
            entry = {"attempts": 0, "started_at": now}
        entry["attempts"] += 1
        LOGIN_ATTEMPTS[key_digest] = entry
        return {
            "attempts": entry["attempts"],
            "retry_after": max(
                1,
                int(LOGIN_ATTEMPT_WINDOW_SECONDS - (now - entry["started_at"]))
            )
        }


def _clear_local_login_failures(key_digest):
    with LOGIN_ATTEMPT_LOCK:
        LOGIN_ATTEMPTS.pop(key_digest, None)


def _login_throttle_status(key_digest):
    if database_enabled():
        return DATABASE_STORE.get_login_throttle(key_digest)

    if _is_production_environment():
        raise DatabaseError(
            "Shared login throttling requires DATABASE_URL in production"
        )

    return _local_login_throttle(key_digest)


def _record_login_failure(key_digest):
    if database_enabled():
        return DATABASE_STORE.record_login_failure(key_digest)

    if _is_production_environment():
        raise DatabaseError(
            "Shared login throttling requires DATABASE_URL in production"
        )

    return _record_local_login_failure(key_digest)


def _clear_login_failures(key_digest):
    if database_enabled():
        DATABASE_STORE.clear_login_attempts(key_digest)
    else:
        _clear_local_login_failures(key_digest)


class InvalidStoredDataError(ValueError):
    """Raised when a persisted JSON record fails server-side validation."""

BASE_DIR = Path(__file__).resolve().parent
PRODUCTS_FILE = BASE_DIR / "data" / "products.json"  # Legacy import source only.
SALES_FILE = BASE_DIR / "data" / "sales.json"  # Legacy import source only.
JSON_STATE_FILE = BASE_DIR / "data" / "store.json"
JSON_WORKSPACES_DIR = BASE_DIR / "data" / "workspaces"
CUSTOMERS_FILE = BASE_DIR / "data" / "customers.json"
JSON_STATE_VERSION = 1
DATABASE_STORE = PostgresStore()


def database_enabled():
    return bool(os.environ.get("DATABASE_URL"))


# --------------------------------------------------
# AUTHENTICATION AND REQUEST SECURITY
# --------------------------------------------------

def _admin_credentials():
    return (
        os.environ.get("ADMIN_USERNAME", "admin"),
        os.environ.get("ADMIN_PASSWORD_HASH"),
    )


def current_csrf_token():
    token = session.get("csrf_token")

    if not token:
        token = secrets.token_urlsafe(32)
        session["csrf_token"] = token

    return token


def is_authenticated():
    return session.get("authenticated") is True and session.get("role", "admin") == "admin"


def is_customer_authenticated():
    return isinstance(session.get("customer_id"), str) and session.get("role") == "customer"

def current_workspace_id():
    """Return the authenticated principal's isolated workspace identifier."""
    if is_customer_authenticated():
        workspace_id = session.get("workspace_id")
        if isinstance(workspace_id, str) and workspace_id:
            return workspace_id
        raise DatabaseError("Customer workspace is not available")
    if is_authenticated():
        return "legacy-admin"
    raise DatabaseError("Authentication required")


def customer_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not is_customer_authenticated():
            return redirect(url_for("customer_login", next=request.path))
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            expected = session.get("csrf_token")
            provided = request.form.get("csrf_token") or request.headers.get("X-CSRF-Token")
            if not expected or not secrets.compare_digest(expected, provided or ""):
                return jsonify({"error": "Invalid CSRF token"}), 403
        return view(*args, **kwargs)
    return wrapped


def login_required(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not (is_authenticated() or is_customer_authenticated()):
            if request.path.startswith("/api/"):
                return jsonify({"error": "Authentication required"}), 401

            return redirect(url_for("customer_login"))

        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            expected_token = session.get("csrf_token")
            provided_token = request.headers.get("X-CSRF-Token")

            if not expected_token or not secrets.compare_digest(
                expected_token, provided_token or ""
            ):
                return jsonify({"error": "Invalid CSRF token"}), 403

        return view(*args, **kwargs)

    return wrapped


@contextmanager
def _json_store_lock():
    """Serialize JSON data access across threads and separate OS processes."""
    lock_path = JSON_STATE_FILE.with_suffix(JSON_STATE_FILE.suffix + ".lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)

    with open(lock_path, "a+b") as lock_file:
        if os.name == "nt":
            import msvcrt

            lock_file.seek(0, os.SEEK_END)
            if lock_file.tell() == 0:
                lock_file.write(bytes([0]))
                lock_file.flush()
            lock_file.seek(0)
            msvcrt.locking(lock_file.fileno(), msvcrt.LK_LOCK, 1)
            try:
                yield
            finally:
                lock_file.seek(0)
                msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


def data_locked(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        with DATA_LOCK:
            if database_enabled():
                return view(*args, **kwargs)
            with _json_store_lock():
                return view(*args, **kwargs)

    return wrapped


@app.context_processor
def inject_security_context():
    return {"csrf_token": current_csrf_token()}


@app.route("/admin/login", methods=["GET", "POST"])
def login():
    if request.method == "GET":
        if is_authenticated():
            return redirect(url_for("home"))

        return render_template("login.html")

    data = request.get_json(silent=True) or request.form
    username = data.get("username", "")
    password = data.get("password", "")
    configured_username, password_hash = _admin_credentials()

    if not password_hash:
        return jsonify({
            "error": "Admin authentication is not configured"
        }), 503

    throttle_key = _login_throttle_key(configured_username)

    try:
        throttle = _login_throttle_status(throttle_key)
    except DatabaseError:
        app.logger.exception("Login throttle storage is unavailable")
        return jsonify({"error": "Login is temporarily unavailable"}), 503

    if throttle and throttle["attempts"] >= LOGIN_ATTEMPT_LIMIT:
        response = jsonify({"error": "Too many login attempts. Try again later."})
        response.headers["Retry-After"] = str(max(1, throttle["retry_after"]))
        return response, 429

    valid_credentials = (
        isinstance(username, str)
        and isinstance(password, str)
        and secrets.compare_digest(username, configured_username)
        and check_password_hash(password_hash, password)
    )

    if not valid_credentials:
        try:
            failure = _record_login_failure(throttle_key)
        except DatabaseError:
            app.logger.exception("Unable to persist failed login attempt")
            return jsonify({"error": "Login is temporarily unavailable"}), 503

        if failure["attempts"] >= LOGIN_ATTEMPT_LIMIT:
            response = jsonify({"error": "Too many login attempts. Try again later."})
            response.headers["Retry-After"] = str(max(1, failure["retry_after"]))
            return response, 429

        return jsonify({"error": "Invalid username or password"}), 401

    try:
        _clear_login_failures(throttle_key)
    except DatabaseError:
        app.logger.exception("Unable to clear successful login attempts")
        return jsonify({"error": "Login is temporarily unavailable"}), 503

    session.clear()
    session["authenticated"] = True
    session["role"] = "admin"
    session["csrf_token"] = secrets.token_urlsafe(32)

    if request.is_json:
        return jsonify({"message": "Login successful"}), 200

    return redirect(url_for("home"))


@app.route("/admin/logout", methods=["POST"])
@login_required
def logout():
    session.clear()
    return jsonify({"message": "Logged out successfully"}), 200


# --------------------------------------------------
# GENERAL HELPERS
# --------------------------------------------------

def _workspace_state_file(workspace_id=None):
    """Resolve a private JSON file for the authenticated or specified workspace."""
    if workspace_id is None:
        if not has_request_context():
            return JSON_STATE_FILE
        workspace_id = current_workspace_id()
    if workspace_id == "legacy-admin":
        return JSON_STATE_FILE
    # Hash the opaque workspace ID so no user-controlled value reaches a path.
    if not isinstance(workspace_id, str) or not workspace_id:
        raise DatabaseError("Invalid workspace identifier")
    safe_id = hashlib.sha256(workspace_id.encode("utf-8")).hexdigest()
    return JSON_WORKSPACES_DIR / f"{safe_id}.json"


def _save_json_state(state, state_file=None):
    """Persist one workspace state as an atomically replaced JSON document."""
    state_file = state_file or _workspace_state_file()
    state_file.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None

    try:
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=state_file.parent,
            prefix=f".{state_file.name}.",
            suffix=".tmp",
            delete=False,
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            json.dump(state, temporary_file, indent=4)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())

        os.replace(temporary_path, state_file)

        if os.name != "nt":
            directory_fd = os.open(state_file.parent, os.O_RDONLY)
            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)
    except Exception:
        if temporary_path is not None:
            try:
                temporary_path.unlink(missing_ok=True)
            except OSError:
                app.logger.exception("Unable to remove temporary JSON state file")
        raise


def _persist_workspace_state(state, state_file):
    # Preserve the legacy helper call shape for existing test hooks and callers.
    if state_file == JSON_STATE_FILE:
        _save_json_state(state)
    else:
        _save_json_state(state, state_file)


def _load_json_state(state_file=None):
    """Load only the active workspace state; never import legacy data into accounts."""
    state_file = state_file or _workspace_state_file()
    if not state_file.exists():
        if state_file != JSON_STATE_FILE:
            state = {
                "schema_version": JSON_STATE_VERSION,
                "products": [dict(product) for product in DEFAULT_WORKSPACE_PRODUCTS],
                "sales": [],
                "starter_catalog_seeded": True,
            }
            _save_json_state(state, state_file)
            return state
        if not PRODUCTS_FILE.exists():
            raise FileNotFoundError(PRODUCTS_FILE)

        with open(PRODUCTS_FILE, "r", encoding="utf-8") as file:
            legacy_products = json.load(file)

        if SALES_FILE.exists():
            with open(SALES_FILE, "r", encoding="utf-8") as file:
                legacy_sales = json.load(file)
        else:
            legacy_sales = []

        state = {
            "schema_version": JSON_STATE_VERSION,
            "products": legacy_products,
            "sales": legacy_sales,
        }
        _save_json_state(state, state_file)
        return state

    with open(state_file, "r", encoding="utf-8") as file:
        state = json.load(file)

    if not isinstance(state, dict):
        raise InvalidStoredDataError("JSON state must be an object")
    if state.get("schema_version") != JSON_STATE_VERSION:
        raise InvalidStoredDataError("Unsupported JSON state version")
    if not isinstance(state.get("products"), list):
        raise InvalidStoredDataError("Product data must be a list")
    if not isinstance(state.get("sales"), list):
        raise InvalidStoredDataError("Sales data must be a list")

    product_ids = set()
    for product in state["products"]:
        normalized_product, error = validate_product(product)
        if error:
            raise InvalidStoredDataError(error)
        if normalized_product["id"] in product_ids:
            raise InvalidStoredDataError("Duplicate product ID in product data")
        product_ids.add(normalized_product["id"])

    for sale in state["sales"]:
        if not isinstance(sale, dict) or not isinstance(
            sale.get("items", []), list
        ):
            raise InvalidStoredDataError("Invalid sales data record")

    return state


def read_products():
    if database_enabled():
        return DATABASE_STORE.list_products(current_workspace_id())

    products = _load_json_state()["products"]
    normalized_products = []
    product_ids = set()

    for product in products:
        normalized_product, error = validate_product(product)
        if error:
            raise InvalidStoredDataError(error)
        if normalized_product["id"] in product_ids:
            raise InvalidStoredDataError("Duplicate product ID in product data")
        product_ids.add(normalized_product["id"])
        normalized_products.append(normalized_product)

    return normalized_products


def save_products(products):
    state_file = _workspace_state_file()
    state = _load_json_state(state_file)
    state["products"] = products
    _persist_workspace_state(state, state_file)


def read_sales():
    if database_enabled():
        return DATABASE_STORE.list_sales(current_workspace_id())

    sales = _load_json_state()["sales"]
    for sale in sales:
        if not isinstance(sale, dict) or not isinstance(
            sale.get("items", []), list
        ):
            raise InvalidStoredDataError("Invalid sales data record")
    return sales


def save_sales(sales):
    state_file = _workspace_state_file()
    state = _load_json_state(state_file)
    state["sales"] = sales
    _persist_workspace_state(state, state_file)


def validate_product(data):
    if not isinstance(data, dict):
        return None, "Invalid product data"

    product_id = data.get("id")
    name = data.get("name")
    price = data.get("price")
    quantity = data.get("quantity")

    if not isinstance(product_id, str) or not product_id.strip():
        return None, "Product ID is required"

    product_id = product_id.strip()
    if len(product_id) > 64:
        return None, "Product ID cannot exceed 64 characters"

    if not isinstance(name, str) or not name.strip():
        return None, "Product name is required"

    name = name.strip()
    if len(name) > 120:
        return None, "Product name cannot exceed 120 characters"

    if isinstance(price, bool) or not isinstance(price, (int, float)):
        return None, "Price must be a valid number"

    if not math.isfinite(price) or price < 0:
        return None, "Price must be a non-negative number"

    try:
        decimal_price = Decimal(str(price))
    except (InvalidOperation, ValueError, TypeError):
        return None, "Price must be a valid number"

    if not decimal_price.is_finite() or decimal_price > Decimal("9999999999.99"):
        return None, "Price exceeds the supported maximum"

    if decimal_price != decimal_price.quantize(Decimal("0.01")):
        return None, "Price cannot have more than two decimal places"

    if isinstance(quantity, bool) or not isinstance(quantity, int):
        return None, "Quantity must be a whole number"

    if quantity < 0:
        return None, "Quantity cannot be negative"

    product = {
        "id": product_id,
        "name": name,
        "price": float(decimal_price.quantize(Decimal("0.01"))),
        "quantity": quantity
    }

    return product, None


def calculate_discount(subtotal, discount_type, discount_value):
    if discount_type not in ("percentage", "fixed"):
        raise ValueError("Invalid discount type")

    if isinstance(discount_value, bool) or not isinstance(
        discount_value, (int, float)
    ):
        raise ValueError("Invalid discount value")

    discount_value = Decimal(str(discount_value))

    if not discount_value.is_finite() or discount_value < 0:
        raise ValueError("Invalid discount value")

    if discount_type == "percentage" and discount_value > 100:
        raise ValueError("Percentage discount cannot exceed 100")

    if discount_type == "percentage":
        discount_amount = subtotal * discount_value / Decimal("100")
    else:
        discount_amount = discount_value

    discount_amount = discount_amount.quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP
    )

    if discount_amount > subtotal:
        raise ValueError("Discount cannot exceed the subtotal")

    total = (subtotal - discount_amount).quantize(
        Decimal("0.01"),
        rounding=ROUND_HALF_UP
    )

    return discount_value, discount_amount, total




# --------------------------------------------------
# CUSTOMER ACCOUNTS AND PUBLIC STOREFRONT
# --------------------------------------------------

def _customer_login_throttle_key(email):
    identifier = f"customer-login:{email.casefold()}:{request.remote_addr or 'unknown'}"
    secret = app.config["SECRET_KEY"]
    if isinstance(secret, str):
        secret = secret.encode("utf-8")
    return hmac.new(secret, identifier.encode("utf-8"), hashlib.sha256).hexdigest()


def _customer_registration_throttle_key():
    identifier = f"customer-register:{request.remote_addr or 'unknown'}"
    secret = app.config["SECRET_KEY"]
    if isinstance(secret, str):
        secret = secret.encode("utf-8")
    return hmac.new(secret, identifier.encode("utf-8"), hashlib.sha256).hexdigest()


def _load_local_customers():
    if not CUSTOMERS_FILE.exists():
        return []
    with open(CUSTOMERS_FILE, "r", encoding="utf-8") as file:
        customers = json.load(file)
    if not isinstance(customers, list):
        raise InvalidStoredDataError("Customer data must be a list")
    return customers


def _save_local_customers(customers):
    CUSTOMERS_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=CUSTOMERS_FILE.parent,
            prefix=".customers.", suffix=".tmp", delete=False
        ) as temporary_file:
            temporary_path = Path(temporary_file.name)
            json.dump(customers, temporary_file, indent=2)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
        os.replace(temporary_path, CUSTOMERS_FILE)
    except Exception:
        if temporary_path is not None:
            temporary_path.unlink(missing_ok=True)
        raise


def _create_customer(name, email, password):
    customer = {
        "id": str(uuid.uuid4()),
        "name": name,
        "email": email,
        # Customer workspaces use the account ID as their stable workspace ID.
        # Include it in the returned record as well as the database insert payload.
        "workspace_id": None,
        "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "last_login_at": None,
        "password_hash": generate_password_hash(password, method="scrypt"),
    }
    customer["workspace_id"] = customer["id"]
    if database_enabled():
        DATABASE_STORE.create_customer(customer)
        return {key: customer[key] for key in ("id", "name", "email", "workspace_id")}
    if _is_production_environment():
        raise DatabaseError("Customer accounts require DATABASE_URL in production")
    customers = _load_local_customers()
    if any(item.get("email") == email for item in customers):
        raise DatabaseConflictError("An account with this email already exists")
    customers.append(customer)
    _save_local_customers(customers)
    workspace_file = _workspace_state_file(customer["id"])
    _save_json_state({
        "schema_version": JSON_STATE_VERSION,
        "products": [dict(product) for product in DEFAULT_WORKSPACE_PRODUCTS],
        "sales": [],
        "starter_catalog_seeded": True,
    }, workspace_file)
    return {key: customer[key] for key in ("id", "name", "email", "workspace_id")}



def _record_customer_login(customer_id):
    """Persist the latest successful customer sign-in without exposing credentials."""
    if database_enabled():
        DATABASE_STORE.record_customer_login(customer_id)
        return
    if _is_production_environment():
        raise DatabaseError("Customer accounts require DATABASE_URL in production")
    customers = _load_local_customers()
    for customer in customers:
        if customer.get("id") == customer_id:
            customer["last_login_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
            _save_local_customers(customers)
            return
    raise DatabaseError("Customer account could not be updated")


def _format_account_timestamp(value, empty_label="Unavailable"):
    if not value:
        return empty_label
    try:
        if isinstance(value, str):
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if value.tzinfo is None:
            value = value.replace(tzinfo=ZoneInfo("UTC"))
        return value.astimezone(ZoneInfo("Asia/Kolkata")).strftime("%d %b %Y, %I:%M %p")
    except (TypeError, ValueError, OverflowError):
        return "Unavailable"


def _find_customer_by_email(email):
    if database_enabled():
        return DATABASE_STORE.get_customer_by_email(email)
    if _is_production_environment():
        raise DatabaseError("Customer accounts require DATABASE_URL in production")
    return next(
        (item for item in _load_local_customers() if item.get("email") == email),
        None
    )


def _find_customer_by_id(customer_id):
    if database_enabled():
        return DATABASE_STORE.get_customer_by_id(customer_id)
    if _is_production_environment():
        raise DatabaseError("Customer accounts require DATABASE_URL in production")
    customer = next(
        (item for item in _load_local_customers() if item.get("id") == customer_id),
        None
    )
    if customer is None:
        return None
    return {key: customer.get(key) for key in ("id", "name", "email", "workspace_id")}


@app.route("/")
@data_locked
def storefront():
    if is_authenticated() or is_customer_authenticated():
        return redirect(url_for("home"))
    return redirect(url_for("customer_login"))


@app.route("/shop")
def shop():
    return redirect(url_for("customer_login"))


@app.route("/account/register", methods=["GET", "POST"])
@app.route("/register", methods=["GET", "POST"])
@data_locked
def customer_register():
    if is_customer_authenticated():
        return redirect(url_for("home"))
    if request.method == "GET":
        return render_template("customer_auth.html", mode="register")
    if not secrets.compare_digest(
        session.get("csrf_token", ""), request.form.get("csrf_token", "")
    ):
        return render_template(
            "customer_auth.html", mode="register",
            error="Your form expired. Please try again."
        ), 400

    registration_key = _customer_registration_throttle_key()
    try:
        throttle = _login_throttle_status(registration_key)
        if throttle and throttle["attempts"] >= LOGIN_ATTEMPT_LIMIT:
            return render_template(
                "customer_auth.html", mode="register",
                error="Too many registration attempts. Please wait before trying again."
            ), 429
    except DatabaseError:
        app.logger.exception("Customer registration throttle storage unavailable")
        return render_template(
            "customer_auth.html", mode="register",
            error="Registration is temporarily unavailable. Please try again."
        ), 503

    name = request.form.get("name", "").strip()
    email = request.form.get("email", "").strip().casefold()
    password = request.form.get("password", "")
    confirm = request.form.get("confirm_password", "")

    if not name or len(name) > 100:
        error = "Enter your name (up to 100 characters)."
    elif len(email) > 254 or "@" not in email or email.startswith("@") or email.endswith("@"):
        error = "Enter a valid email address."
    elif len(password) < 10:
        error = "Choose a password with at least 10 characters."
    elif len(password) > 256:
        error = "Password must be 256 characters or fewer."
    elif password != confirm:
        error = "The passwords do not match."
    else:
        error = None

    if error:
        return render_template("customer_auth.html", mode="register", error=error), 400

    try:
        _record_login_failure(registration_key)
        customer = _create_customer(name, email, password)
    except DatabaseConflictError:
        return render_template(
            "customer_auth.html", mode="register",
            error="An account with that email already exists. Try signing in."
        ), 409
    except (DatabaseError, OSError, ValueError):
        app.logger.exception("Customer registration failed")
        return render_template(
            "customer_auth.html", mode="register",
            error="We couldn't create your account right now. Please try again later."
        ), 503

    session.clear()
    session["role"] = "customer"
    session["customer_id"] = customer["id"]
    session["workspace_id"] = customer.get("workspace_id") or customer["id"]
    session["customer_name"] = customer["name"]
    session["csrf_token"] = secrets.token_urlsafe(32)
    return redirect(url_for("home"))


@app.route("/account/login", methods=["GET", "POST"])
@app.route("/login", methods=["GET", "POST"])
@data_locked
def customer_login():
    if is_customer_authenticated():
        return redirect(url_for("home"))
    if request.method == "GET":
        return render_template("customer_auth.html", mode="login")
    if not secrets.compare_digest(
        session.get("csrf_token", ""), request.form.get("csrf_token", "")
    ):
        return render_template(
            "customer_auth.html", mode="login",
            error="Your form expired. Please try again."
        ), 400

    email = request.form.get("email", "").strip().casefold()
    password = request.form.get("password", "")
    throttle_key = _customer_login_throttle_key(email)

    try:
        throttle = _login_throttle_status(throttle_key)
        if throttle and throttle["attempts"] >= LOGIN_ATTEMPT_LIMIT:
            return render_template(
                "customer_auth.html", mode="login",
                error="Too many attempts. Please wait before trying again."
            ), 429
        customer = _find_customer_by_email(email) if len(email) <= 254 else None
        valid = bool(
            customer
            and isinstance(password, str)
            and check_password_hash(customer.get("password_hash", ""), password)
        )
        if not valid:
            failure = _record_login_failure(throttle_key)
            if failure["attempts"] >= LOGIN_ATTEMPT_LIMIT:
                return render_template(
                    "customer_auth.html", mode="login",
                    error="Too many attempts. Please wait before trying again."
                ), 429
            return render_template(
                "customer_auth.html", mode="login",
                error="Email or password is incorrect."
            ), 401
        _clear_login_failures(throttle_key)
        _record_customer_login(customer["id"])
    except DatabaseError:
        app.logger.exception("Customer authentication storage unavailable")
        return render_template(
            "customer_auth.html", mode="login",
            error="Sign-in is temporarily unavailable. Please try again."
        ), 503

    session.clear()
    session["role"] = "customer"
    session["customer_id"] = customer["id"]
    session["workspace_id"] = customer.get("workspace_id") or customer["id"]
    session["customer_name"] = customer["name"]
    session["csrf_token"] = secrets.token_urlsafe(32)
    return redirect(url_for("home"))


@app.route("/account")
@customer_required
def customer_account():
    return redirect(url_for("home"))


@app.route("/account/logout", methods=["POST"])
@app.route("/logout", methods=["POST"])
@customer_required
def customer_logout():
    session.clear()
    return redirect(url_for("customer_login"))


@app.route("/api/storefront/products", methods=["GET"])
@login_required
@data_locked
def storefront_products():
    try:
        return jsonify([
            {
                "id": product["id"],
                "name": product["name"],
                "price": product["price"],
                "available": product["quantity"] > 0,
            }
            for product in read_products()
        ]), 200
    except (DatabaseError, OSError, ValueError, json.JSONDecodeError):
        app.logger.exception("Public product catalogue read failed")
        return jsonify({"error": "Product catalogue is temporarily unavailable"}), 503


# --------------------------------------------------
# HOME ROUTE
# --------------------------------------------------

@app.route("/admin")
@login_required
def home():
    return render_template("index.html")


@app.route("/admin/customers")
@login_required
@data_locked
def admin_customers():
    # Customer sessions share the workspace UI, but must never inspect other accounts.
    if not is_authenticated():
        return jsonify({"error": "Administrator access required"}), 403
    try:
        if database_enabled():
            customers = DATABASE_STORE.list_customer_accounts()
        elif _is_production_environment():
            raise DatabaseError("Customer accounts require DATABASE_URL in production")
        else:
            customers = _load_local_customers()
        rows = []
        for customer in customers:
            rows.append({
                "name": customer.get("name", "—"),
                "email": customer.get("email", "—"),
                "registered_at": _format_account_timestamp(
                    customer.get("created_at"), "Registration date unavailable"
                ),
                "last_login_at": _format_account_timestamp(
                    customer.get("last_login_at"), "Not yet signed in"
                ),
            })
        return render_template(
            "admin_customers.html", customers=rows, account_count=len(rows)
        )
    except (DatabaseError, OSError, ValueError, json.JSONDecodeError):
        app.logger.exception("Administrator customer account list failed")
        return render_template(
            "admin_customers.html", customers=[], account_count=0,
            error="Customer accounts are temporarily unavailable."
        ), 503


# --------------------------------------------------
# PRODUCT LIST API
# --------------------------------------------------

@app.route("/api/products", methods=["GET"])
@login_required
@data_locked
def get_products():
    try:
        if database_enabled():
            return jsonify(DATABASE_STORE.list_products(current_workspace_id())), 200

        products = read_products()
        return jsonify(products), 200

    except FileNotFoundError:
        return jsonify({
            "error": "Product data file not found"
        }), 404

    except (json.JSONDecodeError, InvalidStoredDataError):
        return jsonify({
            "error": "Invalid product data"
        }), 500

    except OSError:
        return jsonify({
            "error": "Unable to access product data"
        }), 500

    except DatabaseError as error:
        app.logger.exception("Product database read failed")
        return jsonify({"error": str(error)}), 503


# --------------------------------------------------
# SALES AND DASHBOARD API
# --------------------------------------------------

@app.route("/api/sales", methods=["GET"])
@login_required
@data_locked
def get_sales():
    try:
        try:
            page = int(request.args.get("page", "1"))
            page_size = int(request.args.get("page_size", "50"))
        except (TypeError, ValueError):
            return jsonify({"error": "Page and page_size must be whole numbers"}), 400

        if page < 1 or page_size < 1:
            return jsonify({"error": "Page and page_size must be positive"}), 400

        page_size = min(page_size, 100)

        if database_enabled():
            result = DATABASE_STORE.list_sales(current_workspace_id(), page=page, page_size=page_size)
            sales = result["sales"]
            total = result["total"]
        else:
            all_sales = list(reversed(read_sales()))
            total = len(all_sales)
            start = (page - 1) * page_size
            sales = all_sales[start:start + page_size]

        response = jsonify(sales)
        response.headers["X-Total-Count"] = str(total)
        response.headers["X-Page"] = str(page)
        response.headers["X-Page-Size"] = str(page_size)
        response.headers["X-Total-Pages"] = str((total + page_size - 1) // page_size)
        return response, 200

    except FileNotFoundError:
        return jsonify({
            "error": "Sales data file not found"
        }), 404

    except (json.JSONDecodeError, ValueError):
        return jsonify({
            "error": "Invalid sales data"
        }), 500

    except OSError:
        return jsonify({
            "error": "Unable to access sales data"
        }), 500

    except DatabaseError as error:
        app.logger.exception("Sales database read failed")
        return jsonify({"error": str(error)}), 503


@app.route("/api/dashboard", methods=["GET"])
@login_required
@data_locked
def get_dashboard():
    try:
        if database_enabled():
            return jsonify(DATABASE_STORE.dashboard(current_workspace_id())), 200

        products = read_products()
        sales = read_sales()
        total_sales = Decimal("0.00")
        total_units_sold = 0

        for sale in sales:
            try:
                sale_total = Decimal(str(sale.get("total", "")))
            except (InvalidOperation, ValueError, TypeError):
                return jsonify({
                    "error": "Invalid sale total"
                }), 500

            if not sale_total.is_finite() or sale_total < 0:
                return jsonify({
                    "error": "Invalid sale total"
                }), 500

            total_sales += sale_total

            for item in sale.get("items", []):
                quantity = item.get("quantity", 0)

                if (
                    isinstance(quantity, bool)
                    or not isinstance(quantity, int)
                    or quantity < 0
                ):
                    return jsonify({
                        "error": "Invalid sale quantity"
                    }), 500

                total_units_sold += quantity

        return jsonify({
            "product_count": len(products),
            "low_stock_count": sum(
                product["quantity"] <= 10 for product in products
            ),
            "total_units_in_stock": sum(
                product["quantity"] for product in products
            ),
            "sale_count": len(sales),
            "total_units_sold": total_units_sold,
            "total_sales": str(total_sales.quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP
            )),
        }), 200

    except FileNotFoundError:
        return jsonify({
            "error": "Required dashboard data file not found"
        }), 404

    except (json.JSONDecodeError, ValueError):
        return jsonify({
            "error": "Invalid dashboard data"
        }), 500

    except OSError:
        return jsonify({
            "error": "Unable to access dashboard data"
        }), 500

    except DatabaseError as error:
        app.logger.exception("Dashboard database read failed")
        return jsonify({"error": str(error)}), 503


# --------------------------------------------------
# BILL CALCULATION API
# --------------------------------------------------

@app.route("/api/billing/calculate", methods=["POST"])
@login_required
@data_locked
def calculate_bill():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "Invalid billing data"}), 400

    items = data.get("items")
    discount = data.get(
        "discount",
        {"type": "percentage", "value": 0}
    )

    if not isinstance(items, list) or not items:
        return jsonify({
            "error": "At least one cart item is required"
        }), 400

    if not isinstance(discount, dict):
        return jsonify({"error": "Invalid discount data"}), 400

    discount_type = discount.get("type")
    discount_value = discount.get("value")

    try:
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
                return jsonify({
                    "error": "Invalid product price"
                }), 500

            if not price.is_finite() or price < 0:
                return jsonify({
                    "error": "Invalid product price"
                }), 500

            subtotal += price * quantity

        subtotal = subtotal.quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP
        )

        discount_value, discount_amount, total = calculate_discount(
            subtotal,
            discount_type,
            discount_value
        )

        return jsonify({
            "subtotal": str(subtotal),
            "discount_type": discount_type,
            "discount_value": str(discount_value),
            "discount_amount": str(discount_amount),
            "total": str(total)
        }), 200

    except InvalidStoredDataError as error:
        if str(error) == "Price must be a valid number":
            return jsonify({"error": "Invalid product price"}), 500

        return jsonify({"error": "Invalid product data"}), 500

    except ValueError as error:
        return jsonify({"error": str(error)}), 400

    except FileNotFoundError:
        return jsonify({
            "error": "Product data file not found"
        }), 404

    except (json.JSONDecodeError, KeyError):
        return jsonify({
            "error": "Invalid product data"
        }), 500

    except OSError:
        return jsonify({
            "error": "Unable to access product data"
        }), 500

    except DatabaseError as error:
        app.logger.exception("Billing calculation database read failed")
        return jsonify({"error": str(error)}), 503


# --------------------------------------------------
# CHECKOUT API
# --------------------------------------------------

@app.route("/api/billing/checkout", methods=["POST"])
@login_required
@data_locked
def checkout():
    data = request.get_json(silent=True)

    if not isinstance(data, dict):
        return jsonify({"error": "Invalid billing data"}), 400

    items = data.get("items")
    discount = data.get(
        "discount",
        {"type": "percentage", "value": 0}
    )
    payment_method = data.get("payment_method")
    idempotency_key = request.headers.get("Idempotency-Key") or data.get(
        "checkout_id"
    )

    if payment_method not in ("Cash", "UPI"):
        return jsonify({
            "error": "Payment method must be Cash or UPI"
        }), 400

    if (
        not isinstance(idempotency_key, str)
        or not idempotency_key.strip()
        or len(idempotency_key) > 128
    ):
        return jsonify({
            "error": "A valid Idempotency-Key is required"
        }), 400

    if not isinstance(items, list) or not items:
        return jsonify({
            "error": "At least one cart item is required"
        }), 400

    if not isinstance(discount, dict):
        return jsonify({"error": "Invalid discount data"}), 400

    discount_type = discount.get("type")
    discount_value = discount.get("value")

    if database_enabled():
        try:
            return jsonify(DATABASE_STORE.checkout(
                data, idempotency_key, calculate_discount, current_workspace_id()
            )), 200
        except DatabaseConflictError as error:
            return jsonify({"error": str(error)}), 409
        except DatabaseError as error:
            app.logger.exception("Checkout database operation failed")
            return jsonify({"error": str(error)}), 503
        except ValueError as error:
            return jsonify({"error": str(error)}), 400

    try:
        state_file = _workspace_state_file()
        state = _load_json_state(state_file)
        products = state["products"]
        sales = state["sales"]

        for existing_sale in sales:
            if existing_sale.get("idempotency_key") == idempotency_key:
                return jsonify({
                    "message": "Bill already finalized",
                    "bill": existing_sale,
                    "duplicate": True,
                }), 200

        product_lookup = {
            product["id"]: product for product in products
        }

        subtotal = Decimal("0.00")
        seen_ids = set()
        checkout_items = []

        # Validate all cart items before changing stock.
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
                return jsonify({
                    "error": "Invalid product price"
                }), 500

            if not price.is_finite() or price < 0:
                return jsonify({
                    "error": "Invalid product price"
                }), 500

            subtotal += price * quantity

            checkout_items.append({
                "product": product,
                "quantity": quantity,
                "price": price
            })

        # Calculate final bill.
        subtotal = subtotal.quantize(
            Decimal("0.01"),
            rounding=ROUND_HALF_UP
        )

        discount_value, discount_amount, total = calculate_discount(
            subtotal,
            discount_type,
            discount_value
        )

        # Create unique bill ID and timestamp.
        bill_id = f"BILL-{uuid.uuid4().hex[:10].upper()}"

        timestamp = datetime.now().astimezone().isoformat(
            timespec="seconds"
        )

        # Create an item snapshot for the receipt.
        sale_items = []

        for checkout_item in checkout_items:
            product = checkout_item["product"]
            quantity = checkout_item["quantity"]
            price = checkout_item["price"]

            line_total = (price * quantity).quantize(
                Decimal("0.01"),
                rounding=ROUND_HALF_UP
            )

            sale_items.append({
                "product_id": product["id"],
                "product_name": product["name"],
                "unit_price": str(price.quantize(
                    Decimal("0.01"),
                    rounding=ROUND_HALF_UP
                )),
                "quantity": quantity,
                "line_total": str(line_total)
            })

        sale_record = {
            "bill_id": bill_id,
            "timestamp": timestamp,
            "payment_method": payment_method,
            "idempotency_key": idempotency_key,
            "items": sale_items,
            "subtotal": str(subtotal),
            "discount_type": discount_type,
            "discount_value": str(discount_value),
            "discount_amount": str(discount_amount),
            "total": str(total)
        }

        # Prepare updated inventory.
        for checkout_item in checkout_items:
            checkout_item["product"]["quantity"] -= (
                checkout_item["quantity"]
            )

        # Persist the sale and all stock deductions in one atomic replacement.
        sales.append(sale_record)
        state["products"] = products
        state["sales"] = sales
        _persist_workspace_state(state, state_file)

        return jsonify({
            "message": "Bill finalized successfully",
            "bill": sale_record
        }), 200

    except InvalidStoredDataError:
        return jsonify({
            "error": "Invalid product or sales data"
        }), 500

    except ValueError as error:
        return jsonify({"error": str(error)}), 400

    except FileNotFoundError:
        return jsonify({
            "error": "Required product or sales data file not found"
        }), 404

    except (json.JSONDecodeError, KeyError):
        return jsonify({
            "error": "Invalid product or sales data"
        }), 500

    except OSError:
        return jsonify({
            "error": "Unable to access billing data"
        }), 500


# --------------------------------------------------
# ADD PRODUCT API
# --------------------------------------------------

@app.route("/api/products", methods=["POST"])
@login_required
@data_locked
def add_product():
    data = request.get_json(silent=True)

    product, error = validate_product(data)

    if error:
        return jsonify({"error": error}), 400

    if database_enabled():
        try:
            DATABASE_STORE.add_product(product, current_workspace_id())
            return jsonify({
                "message": "Product added successfully",
                "product": product
            }), 201
        except DatabaseConflictError as conflict:
            return jsonify({"error": str(conflict)}), 409
        except DatabaseError as database_error:
            app.logger.exception("Product database insert failed")
            return jsonify({"error": str(database_error)}), 503

    try:
        products = read_products()

        for existing_product in products:
            if existing_product["id"] == product["id"]:
                return jsonify({
                    "error": "Product ID already exists"
                }), 409

        products.append(product)
        save_products(products)

        return jsonify({
            "message": "Product added successfully",
            "product": product
        }), 201

    except FileNotFoundError:
        return jsonify({
            "error": "Product data file not found"
        }), 404

    except (json.JSONDecodeError, InvalidStoredDataError):
        return jsonify({
            "error": "Invalid product data"
        }), 500

    except OSError:
        return jsonify({
            "error": "Unable to access product data"
        }), 500


# --------------------------------------------------
# UPDATE PRODUCT API
# --------------------------------------------------

@app.route("/api/products/<product_id>", methods=["PUT"])
@login_required
@data_locked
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

    if database_enabled():
        try:
            if not DATABASE_STORE.update_product(product, current_workspace_id()):
                return jsonify({"error": "Product not found"}), 404

            return jsonify({
                "message": "Product updated successfully",
                "product": product
            }), 200
        except DatabaseError as database_error:
            app.logger.exception("Product database update failed")
            return jsonify({"error": str(database_error)}), 503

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
        return jsonify({
            "error": "Product data file not found"
        }), 404

    except (json.JSONDecodeError, InvalidStoredDataError):
        return jsonify({
            "error": "Invalid product data"
        }), 500

    except OSError:
        return jsonify({
            "error": "Unable to access product data"
        }), 500


# --------------------------------------------------
# DELETE PRODUCT API
# --------------------------------------------------

@app.route("/api/products/<product_id>", methods=["DELETE"])
@login_required
@data_locked
def delete_product(product_id):
    if database_enabled():
        try:
            deleted_product = DATABASE_STORE.delete_product(product_id, current_workspace_id())

            if deleted_product is None:
                return jsonify({"error": "Product not found"}), 404

            return jsonify({
                "message": "Product deleted successfully",
                "product": deleted_product
            }), 200
        except DatabaseError as database_error:
            app.logger.exception("Product database delete failed")
            return jsonify({"error": str(database_error)}), 503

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
        return jsonify({
            "error": "Product data file not found"
        }), 404

    except (json.JSONDecodeError, InvalidStoredDataError):
        return jsonify({
            "error": "Invalid product data"
        }), 500

    except OSError:
        return jsonify({
            "error": "Unable to access product data"
        }), 500


# --------------------------------------------------
# APPLICATION STARTUP
# --------------------------------------------------

if __name__ == "__main__":
    debug_enabled = os.environ.get("FLASK_DEBUG", "").lower() in {
        "1",
        "true",
        "yes",
    }
    app.run(debug=debug_enabled)
