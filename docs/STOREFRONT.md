# Forge Supply: a real local storefront

Forge Supply is a separate React/TypeScript application for the PostgreSQL commerce service. Browse the synthetic catalogue, build a kit, reserve inventory, and retrieve the committed order. No payment, account, name, email or address is collected.

The Mac's current container profile also runs [durable fake payments](PAYMENTS.md). A cart can choose approval, decline, temporary failure or retry exhaustion. The payment panel polls current state; failed payments release stock once, while approval confirms the practice order. No real money or payment information is collected. Older reservations are shown without a payment task. The Gateway native launcher below starts API/database only and needs a job runtime to advance new payments.

## Start everything needed for shopping

Docker Desktop must be running with Ubuntu WSL integration enabled on this Windows machine.

```powershell
cd 'C:\Users\hello\OneDrive\Desktop\LW\PROJECTS\Forge'
.\scripts\storefront.cmd
```

Open **http://127.0.0.1:5174**. This launcher starts the database, applies migrations without resetting stock, starts the commerce API and serves the storefront. If a healthy commerce API is already running, it reuses that process and leaves it running when the storefront exits. Ports 5174 and 8081 are checked before starting; unrelated listeners are not terminated.

Ctrl+C stops the processes owned by this launcher. PostgreSQL keeps its data and stays running until you stop it:

```powershell
.\scripts\commerce.cmd stop
```

The platform dashboard at port 5173 remains a separate application with its explicitly simulated infrastructure inventory. The storefront reads and writes real local commerce data.

For another supported development machine with Node, pnpm, Go and Docker installed:

```sh
pnpm install --frozen-lockfile
pnpm dev:storefront
```

The development launcher was verified on Windows with PostgreSQL in Docker's Linux environment. The separate [Mac deployment](MAC-SERVER.md) now serves the built storefront and real ARM64 Go API as a systemd service with native PostgreSQL. The Node development launcher itself is not installed on the server.

## What works

- Real catalogue, prices in INR and available inventory from PostgreSQL.
- Search, category filtering, in-stock filtering, explicit empty/loading/error states and manual stock refresh.
- Automatic stock refresh every ten seconds while the page is visible, plus refresh when the window regains focus.
- Add/remove products, quantity controls, clear cart and estimated cart totals using integer paise.
- Stock validation before starting checkout, with authoritative validation inside the PostgreSQL transaction.
- Order confirmation with the committed price snapshot, UUID, timestamp, item totals and copy-ID action.
- Order lookup by UUID, missing-order errors and access to the most recent confirmation in the current tab.
- Durable retry identity through reloads, explicit retry after uncertain outcomes, and disabled cart edits until that attempt resolves.
- Light, dark and system appearance; the preference is saved locally.
- Responsive layouts, labeled controls, keyboard focus, a skip link, live announcements and reduced-motion support.

Catalogue prices and availability can change after an item is added. The order response is authoritative. The UI validates order lines and totals, and checks they match the exact saved cart before showing checkout as confirmed.

## Development request path

```mermaid
flowchart LR
  Browser[Browser: Forge Supply] --> Vite[Loopback Vite: 5174]
  Vite -->|/api proxy| API[Loopback Go commerce API: 8081]
  API -->|Restricted forge_app connection| DB[PostgreSQL: host 55432]
  DB --> Volume[Docker named volume]
```

The Vite proxy keeps browser requests on the storefront origin. The API permits browser writes from the exact loopback storefront origins on port 5174; unrelated origins, including the dashboard's port 5173, are rejected. There is no broad CORS allowance. Owner credentials remain in the migration process, and no database credentials are sent to the browser.

The generated build is a static bundle. On the Mac it is served by the Go API from a protected release directory, on the same origin, through an SSH local forward over Tailscale. Vite remains the local development server. Multi-user production hosting, identity and direct browser HTTPS remain later milestones.

## Retry behavior and storage boundaries

Before the first POST, the UI saves one document in `sessionStorage` under `forge.supply.session.v1`. It contains the cart, exact checkout payload and key, and most recent confirmed order. Saving happens synchronously before the network write. A synchronous in-flight guard prevents repeated clicks from starting a second checkout.

```mermaid
stateDiagram-v2
  Editing --> Sending: Save exact cart and key
  Sending --> Confirmed: Valid success and saved confirmation
  Sending --> Editing: Definitive request rejection
  Sending --> Uncertain: Timeout, outage or unreadable response
  Uncertain --> Sending: Explicit retry using saved cart and key
  Uncertain --> Uncertain: Reload restores the same attempt
  Confirmed --> Editing: Start another kit
```

An uncertain response could hide a committed order. The UI freezes the cart, preserves the successful-retry identity and offers **Retry saved checkout**. Reload never submits an order automatically. A replay is allowed even if the current stock has fallen to zero, because the saved order may already have reserved it. PostgreSQL decides whether to return an existing order or create one after a previous rollback.

Known validation, origin, missing-product and stock rejections release the attempt for editing. Dependency errors, unknown error formats, invalid success data and timeouts retain it. If initial storage persistence fails, no order is sent. If saving a successful confirmation fails, the previously saved attempt remains available for recovery. Corrupted storage pauses checkout rather than silently discarding a possible reservation.

Session storage is isolated by tab, so separate shopping tabs can create independent checkout keys. Duplicating a tab can copy browser session state; a copied pending attempt intentionally retains its key and recovers the same order. Reloads preserve this storage. Closing the tab or clearing browser data can remove it; the implementation does not promise recovery after that. Keep the confirmed order ID to look up a persistent order later. Only one last confirmation is stored per tab; this is not a customer account or order-history system.

Appearance uses the separate, noncritical `forge-supply-theme` local-storage preference. Failure to save appearance does not block shopping. Browser storage contains synthetic data only. PostgreSQL remains the source of truth for orders and stock.

## Checks

```sh
pnpm check
pnpm build
pnpm -r test
go vet ./...
```

The frontend suite tests the checkout protocol with injected storage and transport failures. It proves save-before-send, double-click and edit guards, lost-response/reload recovery with one reservation, uncertain versus definitive failure handling, storage failure before and after a request, response-contract validation, and refusal to discard corrupt saved state.

For real PostgreSQL concurrency, migrations, permissions, outages and process/container restart checks, stop the storefront/API first and run:

```powershell
.\scripts\commerce.cmd verify
```

See [COMMERCE.md](COMMERCE.md) for the API contract, test-database isolation and retained synthetic persistence evidence. Verification consumes synthetic stock intentionally and never resets existing orders.

## Source map

| Path                                   | Purpose                                                            |
| -------------------------------------- | ------------------------------------------------------------------ |
| `apps/storefront/src/App.tsx`          | Catalogue, cart, themes, navigation and order screens              |
| `apps/storefront/src/domain.ts`        | Contracts, cart validation, integer totals and response validation |
| `apps/storefront/src/session.ts`       | Save-before-send checkout protocol and reload recovery             |
| `apps/storefront/src/client.ts`        | Same-origin HTTP client and bounded timeouts                       |
| `apps/storefront/src/session.test.ts`  | Checkout/storage/failure acceptance tests                          |
| `apps/storefront/src/Illustration.tsx` | Project-native SVG lab gear illustrations                          |
| `apps/storefront/src/styles.css`       | Responsive light/dark layouts and focus/motion styles              |
| `apps/storefront/vite.config.ts`       | Loopback development server and commerce proxy                     |
| `scripts/storefront.mjs`               | Safe startup, existing-API reuse and owned-process shutdown        |

Fake payment events, an outbox/worker, workload container images and CI security scans remain later work. The first native Mac/Linux deployment and operational checks are described in [MAC-SERVER.md](MAC-SERVER.md).
