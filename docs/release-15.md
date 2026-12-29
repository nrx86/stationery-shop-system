# Stationery Desk release 15

## Deploy

1. Set a fresh random DESK_SIGNING_KEY of at least 64 characters in each Vercel environment. Use different secret records for production and preview. The legacy SECRET_KEY is only used outside managed Vercel deployments. Rotating the deployed key invalidates cookies.
2. Scope DATABASE_URL to the intended database. Only grant preview branches access to an isolated database and separate administrator credentials. A preview without a database displays a setup notice. Never use a production connection for PR tests.
3. Back up PostgreSQL. Confirm each account owns its workspace, each line points to an existing product in that workspace, and totals match. Repair inconsistent records through a reviewed process before applying constraints. Run python database.py migrate in the target environment. Migration 7 preserves product and receipt history. Migrate before switching the application.
4. Deploy and verify GET /ready returns HTTP 200. This check inspects schema availability without returning business data. Use the public login pages for smoke tests. Run sign-in, registration, checkout and concurrency tests only against fixtures.
5. To roll back the app, pause writes and deploy a compatible build with the current key and schema. Older builds cannot enforce revocation or hide archived products. Reconcile any new sales before considering a database restore.

## Operational notes

- Sessions expire after eight hours. To revoke one customer's sessions, increment the matching account's session_version. Logout removes the server ticket. Use an authenticated operator path for account maintenance.
- Product edits must supply the current revision returned by GET /api/products. A 409 requires a fresh read. Quantity changes create an adjustment record. Removing an item reserves its ID. Starter IDs remain in customer inventories even when stock is zero.
- Repeat an uncertain checkout with its original Idempotency-Key and same items, prices, discount and payment method. A different payload with the same key returns 409. The browser keeps an unconfirmed bill in tab storage scoped to the sign-in and never submits it automatically.
- Browser and database integration tests run in the release-checks job against an ephemeral loopback database. The ordinary suite skips these two integration cases.
