# Stationery Shop — Phase 0 Engineering Audit

**Audit date:** 2026-12-28  
**Repository:** https://github.com/nrx86/stationery-shop-system  
**Audited branch:** `feature/nr86-reimagined-identity`  
**Audited commit:** `eabda5d0cecc75d9d1e6384dd60ce2739b971690`  
**Scope:** Static source inspection of the Flask application, PostgreSQL adapter, templates, CSS, JavaScript, tests, requirements and Vercel configuration.

> This is a source-level baseline, not a claim that runtime, production environment variables, live database state, or deployed security controls have been verified. Those require separate checks.

## Executive summary

The project already has several sound foundations: Werkzeug password hashing, HTTP-only and SameSite session cookies, CSRF validation on authenticated state-changing routes, parameterized SQL, PostgreSQL transactions, row locks during database checkout, unique checkout idempotency keys, and receipt construction through DOM text nodes.

The audit also found security-hardening gaps, operational risks, avoidable database work, and frontend maintainability issues. These should be addressed before the visual redesign is considered complete.

## Findings

| ID | Severity | Finding | Evidence / impact | Planned correction |
|---|---|---|---|---|
| SEC-01 | High | Login has no rate limiting or progressive abuse protection. | `/login` accepts repeated credential attempts; no limiter or attempt policy appears in the application. | Add a rate-limit strategy suitable for serverless deployment. Prefer a shared durable store or platform-level control; do not use per-process memory as if it were global. Add tests for throttling and recovery. |
| SEC-02 | High | Secret key silently falls back to a new random value at process startup. | `SECRET_KEY=os.environ.get("SECRET_KEY") or secrets.token_hex(32)`. In a multi-instance/serverless deployment, different instances can invalidate each other's signed sessions; restarts invalidate sessions. | Require a configured stable secret in deployed environments and fail safely at startup when missing. Keep a clearly isolated development/test path. Verify Preview and Production configuration without exposing values. |
| SEC-03 | Medium | Secure-cookie setting defaults to false. | `SESSION_COOKIE_SECURE` is enabled only when an environment value is explicitly truthy. | Make secure cookies the safe deployment default; allow an explicit local-development override. Test cookie flags. Confirm deployment settings. |
| SEC-04 | Medium | No explicit application security response headers are configured in the inspected Flask app. | No `after_request` security-header policy was found. | Add appropriate nosniff, frame protection, referrer policy, permissions policy and a carefully designed CSP. Move inline login JavaScript to a static file before enforcing a restrictive script policy. Verify print flow and all pages. |
| VAL-01 | Medium | Product text fields have no explicit length limits. | Product ID and name validation checks only non-empty strings. Database schema uses unconstrained TEXT. | Define sensible maximum lengths, trim/normalise values, and enforce the same constraints in server validation and database schema where appropriate. Add boundary tests. |
| VAL-02 | Medium | Monetary input is accepted as Python float and rounded before persistence. | `validate_product` accepts int/float and calls `round(price, 2)`; PostgreSQL stores NUMERIC(12,2). | Parse/validate monetary input through Decimal, reject values outside supported precision/range, and preserve consistent JSON/API response contracts. Add rounding, NaN, infinity and upper-bound tests. |
| DB-01 | Medium | Sales history is unbounded and has an N+1 query pattern. | `list_sales` loads every sale; `_sale_from_row` issues a separate item query for each sale. | Add deterministic pagination and fetch sale items in a bounded query for the selected page. Preserve newest-first order and receipt reprint behaviour. |
| DB-02 | Low | Schema DDL runs during every database connection setup. | `_connection()` executes the full `CREATE TABLE IF NOT EXISTS` schema and commits on each call. | Move schema initialisation to an explicit deployment/startup migration step or a safely guarded one-time initialisation path. Do not introduce a migration framework without need; preserve existing schema. |
| DATA-01 | Medium (JSON/local mode) | JSON checkout spans two files and is not truly atomic. | Sales are saved first, inventory second; a failed rollback can leave a sale without matching stock changes. `DATA_LOCK` only protects one Python process. | Keep JSON as a local-development mode, document its single-process limitation, and ensure deployed production uses PostgreSQL. Strengthen local write/rollback tests; do not treat a process lock as distributed concurrency control. |
| UI-01 | Medium | Stylesheet has accumulated repeated/overlapping rules. | `static/css/style.css` is approximately 1,900 lines with repeated component and media-query sections. | Consolidate into a coherent tokenised stylesheet during the redesign, preserving behaviour and testing each workspace. |
| UI-02 | Low | Billing search filters the already-loaded in-memory product array synchronously. | The input handler filters locally; no remote request is sent per keystroke. | No debounce is needed in the current architecture. Revisit only if search becomes remote or expensive. |
| TEST-01 | Medium | Test-count documentation is inconsistent with the current source. | Current `tests/test_app.py` contains 36 test functions; the merged security PR description reports 39 passing tests. | Run the current suite in a reproducible environment, record the real result, and reconcile the README/PR claims. Add targeted tests for the findings above. |

## Confirmed strengths to preserve

- Password verification uses Werkzeug `check_password_hash`; no plaintext password storage is present in the inspected code.
- Authenticated state-changing API routes validate a session CSRF token using constant-time comparison.
- SQL operations use parameterized values. The dynamic `IN` placeholder list is built from the number of validated product IDs; user values remain parameters.
- PostgreSQL checkout runs in a transaction, locks selected product rows with `FOR UPDATE`, and has a unique database constraint for idempotency keys.
- Receipt content is constructed with DOM APIs and `textContent`, not by interpolating product names into HTML.
- Existing reduced-motion CSS rules are present and must be retained/centralised.
- Existing checkout and inventory regression tests cover several important stock and idempotency cases.

## Applicability decisions for the 20-point engineering checklist

| Checklist item | Initial decision | Reason |
|---|---|---|
| Performance / Redis | Not required now | Profile first; no evidence justifies Redis for this app. |
| Debounced search | Not required now | Current search is local in-memory filtering. |
| Lazy-load images | Not applicable | Current product interface does not load product imagery. |
| Pagination | Required for sales history | Sales are currently loaded without a bound; inventory pagination can wait until data volume warrants it. |
| Beautiful UI | Required | Implement the approved Midnight Paper design. |
| Skeleton loaders | Applicable only if waits justify them | Current loading is asynchronous but must be measured; do not fake delays. |
| Optimistic UI | Not required for checkout | Never display stock deduction or completed payment before server confirmation. |
| Responsive layout | Required | Verify desktop, tablet and mobile billing/inventory workflows. |
| Password hashing | Required and present | Preserve; verify configured hash and login behaviour. |
| Secrets management | Required | Fix stable secret configuration and inspect deployment variable presence without exposing values. |
| User roles | Not applicable currently | Single admin role is the current product scope; enforce server-side authentication. |
| SQL injection | Required and currently well addressed | Keep parameterized SQL; add tests around any new queries. |
| Rate limiting | Required | Login abuse protection is missing. |
| Load balancing | Not applicable | No current multi-instance scale requirement beyond managed platform routing. |
| Background queue | Not applicable | No long-running asynchronous jobs identified. |
| Circuit breaker | Not applicable | No external service dependency requiring one identified. |
| Idempotency keys | Required and present in DB path | Preserve and test concurrent/retry behaviour. |
| Automatic backups | Required operationally | Verify provider backup/PITR configuration and restore procedure separately; do not alter production data. |
| API timeouts | Applicable to DB connection | Add explicit connection timeout and assess statement timeout against actual request needs. |
| Automatic rollback | Required operationally | Use preview-first releases and documented Vercel rollback; do not promote production automatically. |

## Implementation order

1. **Security and configuration:** stable secret key enforcement, secure cookie defaults, login rate limiting, security headers/CSP.
2. **Data correctness:** Decimal/range validation and stronger tests; confirm production database configuration and JSON-mode limitations.
3. **Database performance:** paginated sales history, eliminate N+1 reads, remove per-request schema DDL, set bounded connection behaviour.
4. **UI foundation:** consolidate CSS, implement Midnight Paper tokens and layout, then inventory, billing, dashboard, sales and login.
5. **Selected effects:** Bold Typography Reveal, Ink Reveal, Liquid Glass, Dark Mode Wipe only if a theme transition is retained, Number Odometer, Toast Stack and Checkmark Draw.
6. **Verification:** full test suite, targeted regression/security tests, JS syntax checks, responsive/accessibility/reduced-motion review, and preview deployment inspection.

## Out of scope unless evidence or a separate approval changes it

- Redis, load balancers, background queues, microservices, or a new ORM.
- Database migrations or data imports.
- Changes to production data, production environment variables, or production deployment.
- New payment gateways or additional staff roles.
- Feature changes to the existing business workflows.

## Verification status

- [x] Repository source and configuration statically inspected.
- [x] Current test functions enumerated (36).
- [ ] Test suite executed against this exact commit.
- [ ] Live Vercel environment settings verified.
- [ ] Live PostgreSQL backup/PITR and restore verified.
- [ ] Runtime security headers and rate limiting verified.
- [ ] UI redesign and selected effects implemented.
- [ ] Preview end-to-end workflows verified.

No finding is marked fixed by this audit document. Corrections must be implemented and verified in subsequent commits.
