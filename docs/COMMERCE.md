# Real commerce service: orders and inventory

Current Mac access also includes [private DNS/local-CA HTTPS](PRIVATE-ACCESS.md). Its API accepts one explicitly configured canonical HTTPS origin alongside development origins. The historical Gateway-only reservation slice below predates TLS and durable fake payments; it does not describe the full current container deployment.

Current behavior also includes [asynchronous fake payments](PAYMENTS.md) in the Mac container profile. New orders reserve stock and enqueue a task transactionally. POST retries retain the original reservation receipt; GET shows current `reserved`, `confirmed` or `payment_failed` state, with a separate payment-status endpoint. The older Gateway launcher starts API/database only; a worker is required to advance payments there. Historical reservation-only details below describe the first slice.

The second coding slice runs a Go API and PostgreSQL on Gateway. A separate native ARM64 Ubuntu deployment now runs on the Mac: see [MAC-SERVER.md](MAC-SERVER.md). The environments have independent databases. The three products and all orders are synthetic. This workload gives the future platform something with real correctness and recovery requirements to operate.

## Run on this Windows machine

Docker Desktop must be running with its Ubuntu WSL integration enabled. Node and Go use the same per-user tools as the dashboard launcher.

```powershell
cd 'C:\Users\hello\OneDrive\Desktop\LW\PROJECTS\Forge'
.\scripts\commerce.cmd
```

The launcher starts PostgreSQL, compiles two Go binaries outside source, applies migrations, creates the restricted API database role, initializes missing catalogue entries, and starts the API. Subsequent runs preserve stock and orders.

| Endpoint                                       | Behavior                                                    |
| ---------------------------------------------- | ----------------------------------------------------------- |
| `GET http://127.0.0.1:8081/healthz`            | Process liveness and instance ID; does not query PostgreSQL |
| `GET http://127.0.0.1:8081/readyz`             | Database connection and required schema migration           |
| `GET http://127.0.0.1:8081/api/v1/products`    | Real catalogue and available inventory                      |
| `POST http://127.0.0.1:8081/api/v1/orders`     | Reserve stock and create an order atomically                |
| `GET http://127.0.0.1:8081/api/v1/orders/{id}` | Retrieve a persistent order and price snapshot              |

The Forge dashboard still uses its separate demonstration API on port 8080. It does not yet display commerce orders. The services can run together. The real shopping interface is now implemented: run `scripts/storefront.cmd` to start [Forge Supply](STOREFRONT.md) on port 5174 with its API/database dependencies.

## Place an order and retry it

In another PowerShell terminal:

```powershell
$products = Invoke-RestMethod http://127.0.0.1:8081/api/v1/products
$products.products | Format-Table sku, id, unit_price_minor, available

$headers = @{ 'Idempotency-Key' = 'my-first-order-001' }
$body = @{ items = @(@{
    product_id = '11111111-1111-4111-8111-111111111111'
    quantity = 1
}) } | ConvertTo-Json -Depth 4

$result = Invoke-RestMethod -Method Post `
    -Uri http://127.0.0.1:8081/api/v1/orders `
    -ContentType application/json -Headers $headers -Body $body
$result | ConvertTo-Json -Depth 8

# The exact same retry returns the original order and uses no more stock.
Invoke-RestMethod -Method Post `
    -Uri http://127.0.0.1:8081/api/v1/orders `
    -ContentType application/json -Headers $headers -Body $body

Invoke-RestMethod "http://127.0.0.1:8081/api/v1/orders/$($result.order.id)"
```

`49900` means ₹499.00: prices are integer paise in INR, never floating-point amounts. Clients cannot set a price. New requests use a new key; retries keep the same key and cart. A first success is HTTP 201; a replay is HTTP 200 with `idempotency.replayed: true`. Changing a cart while reusing a successful key returns HTTP 409. An unavailable product returns 404; insufficient inventory returns 409 and reserves nothing.

Keys accept 8-128 ASCII letters, digits, underscores and hyphens. A cart accepts 1-20 input lines, at most 100 units per product after duplicate lines are combined, valid UUIDs and no unknown fields. Cart line order and UUID letter case do not affect retry identity. JSON bodies are bounded to 16 KiB.

## Stop, restart and inspect

Ctrl+C stops the API. PostgreSQL stays running until explicitly stopped:

```powershell
.\scripts\commerce.cmd status
.\scripts\commerce.cmd stop
.\scripts\commerce.cmd
```

`stop` preserves the named volume `forge-commerce-pgdata`. Do not delete the volume to troubleshoot a startup failure. Container replacement and restarts keep data; deletion of the volume loses it. The startup seed uses insert-if-missing and cannot replenish purchased stock.

Runtime files are outside OneDrive:

- PostgreSQL files: Docker-managed named volume in Docker Desktop's Linux storage.
- Credentials and Compose environment: `%USERPROFILE%\.cache\forge-lab\commerce\credentials.json` and `compose.env`.
- Compiled binaries: the same per-user cache folder.

Credentials are generated randomly, never checked into source, and passed to Go processes through their environment. Unix cache/files use owner-only mode; on Windows they inherit the user-profile ACL. Keep the credentials paired with the volume. Replacing the credential file cannot change an existing PostgreSQL owner's password. The database owner credential is available to the migration tool only; the API receives the restricted `forge_app` connection. This local exercise does not claim protection from an administrator or other processes running as your user. Docker administrators can inspect container configuration.

PostgreSQL listens on host loopback port 55432; the API listens on 127.0.0.1:8081. Browser writes accept only the exact local API/storefront origins on ports 8081 and 5174. The storefront uses a same-origin development proxy. There is no authentication, TLS, customer information, payment integration, cancellation or stock expiry in this slice. The `reserved` status is a durable reservation, not a payment or completed sale. Do not expose these listeners to the LAN or internet before the authentication/deployment milestone.

## Verify correctness and persistence

Stop any existing commerce API first, then run:

```powershell
.\scripts\commerce.cmd verify
```

The command starts PostgreSQL and runs all Go tests. Commerce integration tests create a uniquely named temporary database, apply the actual embedded SQL migrations, use the restricted runtime role over HTTP, then remove only that temporary database. They never truncate the normal commerce database.

The verification also creates one synthetic order in the normal database, restarts the API, replaces the database container while retaining its volume, reruns initialization, and checks the exact order, retry key and stock survived. This consumes one unit from an in-stock seeded product each run; it is intentional persistence evidence. It then stops its API and database, preserving the volume. An already running API on 8081 causes an early refusal.

Acceptance checks:

- 32 simultaneous buyers competing for one unit: exactly one order, 31 stock conflicts, no negative stock.
- 32 simultaneous attempts with the same key: one new order, 31 original-order replays, stock decremented once.
- A later cart line without stock rolls back earlier reservations and the new retry key.
- Equivalent carts replay; changed carts with the same key conflict.
- Price changes do not alter previously committed order totals or lines.
- A new connection pool can read the committed order.
- The runtime role cannot create tables, change product prices, delete retry records or modify migration metadata.
- Migration runners serialize, detect changed history, and do not reapply successful migrations.
- Reinitialization never resets stock; invalid HTTP requests cannot modify it.
- API restart and database container replacement preserve order data.
- During a real database outage, process liveness stays healthy while readiness and writes return 503; the same API process recovers when PostgreSQL returns, and retrying returns the original order.

Ordinary `go test ./...` skips PostgreSQL integration tests unless `COMMERCE_TEST_ADMIN_DATABASE_URL` is set. Use `verify` for the full Gateway checks. The separate Mac native acceptance exercise now verifies real ARM64 API execution, process restart, database outage/recovery and a same-host logical backup restore. No race-detector, sudden host-power-loss, independent disaster-recovery or production-load result is implied.

## Why the transaction is difficult

One PostgreSQL transaction inserts the request key, locks inventory rows in sorted product-ID order, checks and decrements stock, stores the order and its price snapshots, then commits. The unique request key makes competing retries wait for one outcome. Its order foreign key is deferred until commit because the key is claimed before the order exists.

Sorted row locks prevent opposite cart order from introducing a lock-order deadlock. A guarded decrement and database nonnegative-stock constraint provide additional checks. All failures before commit roll back stock, order lines and the request key together. A successful key is retained indefinitely for this milestone; retention policy comes later. Validation and rolled-back failures are not cached, so the same key can succeed after stock is replenished.

If a connection fails during commit, the client cannot assume failure means no order. The API returns 503 for dependency/transaction failures and instructs the client to retry with the same key. That retry discovers the committed order or safely creates it after rollback. This provides retry safety within this database; it does not claim exactly-once delivery across future payment or message systems.

Migrations are embedded in the executable, tracked with SHA-256 checksums and protected by an advisory lock. Add a new numbered SQL file for future changes; do not edit an applied migration. The migration tool uses the owner connection; routine API traffic cannot perform schema changes.

## Resource and source map

PostgreSQL is pinned to PostgreSQL 18 Alpine at the image digest in `deploy/commerce/compose.yaml`, with a 512 MiB memory limit, one CPU budget and a 150-PID limit. The PostgreSQL 18 volume mounts `/var/lib/postgresql` as documented for that image. The API pool is bounded to eight connections. These are initial lab budgets, to be measured under load later.

| Path                                    | Purpose                                                       |
| --------------------------------------- | ------------------------------------------------------------- |
| `cmd/commerce-api`                      | Loopback HTTP server and graceful shutdown                    |
| `cmd/commerce-db`                       | Migration/seed/role initialization using the owner connection |
| `internal/commerce/store.go`            | Transactions, queries and durable retries                     |
| `internal/commerce/schema.go`           | Serialized/checksummed migrations and restricted grants       |
| `internal/commerce/migrations`          | Versioned schema                                              |
| `internal/commerce/integration_test.go` | Real PostgreSQL and HTTP acceptance checks                    |
| `api/commerce.openapi.yaml`             | Commerce HTTP contract                                        |
| `scripts/commerce.mjs`                  | Start, stop, status and verification orchestration            |

The [storefront](STOREFRONT.md) now uses these real endpoints. The next application milestone adds an outbox and worker for fake payment/order events. Deployment pipelines, telemetry, backups and controlled incidents will operate on this workload as the lab expands.
