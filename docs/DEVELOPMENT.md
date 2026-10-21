# Development: first functional slice

Implemented on 2026-10-20. This is a local development application, not the finished learning capstone.

## Start on this Windows machine

From PowerShell:

```powershell
cd 'C:\Users\hello\OneDrive\Desktop\LW\PROJECTS\Forge'
.\scripts\dev.cmd
```

The Windows launcher uses Node from PATH or the available bundled Codex runtime. The Go launcher uses `FORGE_GO_BINARY`, the downloaded per-user Forge toolchain, or `go` from PATH. It builds the API executable in the system temporary directory, then starts both processes. Ctrl+C stops them.

- Dashboard: http://127.0.0.1:5173
- API health: http://127.0.0.1:8080/healthz
- API snapshot: http://127.0.0.1:8080/api/v1/snapshot

For another machine, install Node 22.12+ (Node 24 is used here), pnpm, and Go 1.26+, then:

```sh
pnpm install --frozen-lockfile
pnpm dev
```

The Vite server proxies `/api` and `/healthz` to the loopback Go API. The unauthenticated API and development server bind to loopback intentionally. Authentication, server enrollment, production hosting, and public-network access are future work.

## What works

- Overview with API-sourced sample inventory, traffic, deployment history and activity.
- Applications with combined search, environment/status filtering, empty states and detail panels.
- Servers with sample capacity bars, architecture information and detail panels.
- Deployments with search/status filtering, timed success/failure simulations and stage logs.
- A successful run updates the displayed version for that application's matching environment. A failed subsequent run retains its preceding successful version.
- Idempotency keys prevent duplicate simulation creation; conflicting in-flight runs for an application are rejected.
- Command search (Ctrl/Cmd+K), dialog focus handling/Escape, responsive navigation, and light/dark/system themes saved per browser.
- Lab guide and settings show which capabilities are available versus planned.
- API disconnects are visible; cached snapshots are labeled and simulation actions are paused.

## What is explicitly simulated

Server identity/health, CPU/memory/storage values, application state, historical deployments, activity, and chart points are fixtures. Interactive simulations advance through a deterministic timeline in the Go service. They do not run builds, Git operations, containers, agents or infrastructure changes.

All dashboard simulation records are in process memory and disappear when the API restarts. Up to 100 runs are allowed per API session. The separate [commerce service](COMMERCE.md) now provides PostgreSQL-backed orders and inventory on port 8081. Persistent platform jobs, real metrics, backups and authentication remain pending.

## Code map

```text
apps/web/src/App.tsx          Routes, pages, forms and detail views
apps/web/src/components.tsx   Shared accessible controls and dialogs
apps/web/src/hooks.ts         API polling and appearance preference
apps/web/src/lib.ts           HTTP client, filters and display calculations
apps/web/src/styles.css       Theme tokens, layouts and responsive styles
cmd/forge-api/main.go         Loopback HTTP service and graceful shutdown
internal/controlplane/        Demo model, store, HTTP handlers and tests
api/openapi.yaml             HTTP contract for this slice
scripts/dev.mjs               Build/run orchestration without repo-local runtime data
```

## Checks

```sh
pnpm check
pnpm build
pnpm test:web
go test ./...
go vet ./...
```

Windows Go concurrency tests run without a race detector in this setup. A Linux race-detector run is a separate check when the required compiler/toolchain is available; do not infer that it passed from ordinary tests. Browser acceptance is exercised through the connected browser tooling and recorded in the implementation notes.

## Next coding slice

The PostgreSQL order/inventory slice is implemented; use [COMMERCE.md](COMMERCE.md) to run and verify it. [Forge Supply](STOREFRONT.md) provides a real shopping interface on port 5174; `scripts/storefront.cmd` starts its Gateway development dependencies. A separate [Mac-native release](MAC-SERVER.md) now serves the built storefront and API through `scripts/mac.cmd tunnel` on local port 8081. Next, introduce asynchronous fake-payment events and workload containerization. Keep demo endpoints visibly separate from actual deployments; persistent platform jobs and server enrollment remain pending.
