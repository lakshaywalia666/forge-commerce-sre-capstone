# Forge Lab

Status: implementation underway, updated 2026-10-21. Forge Supply now includes real PostgreSQL reservations and a durable fake-payment workflow with transactional outbox, RabbitMQ, relay/worker, payment ledger and inbox deduplication. ARM64/AMD64 containers use mounted credentials, private networking and resource limits. The separate Forge platform dashboard remains simulated; automated server enrollment is pending. See [payment workflow](docs/PAYMENTS.md) and [container operations](docs/CONTAINERS.md).

The [local CI and artifact trust pipeline](docs/CI.md) now passes real AMD64/ARM64 database suites, race/frontend checks, dependency/runtime security gates, SBOM generation, signing and rejection controls. Run `scripts\ci.cmd` on Gateway; the office Mac is reached only over Tailscale. Git-backed triggers, registry admission and promotion remain separate work.

Build and operate a private application platform, an event-driven commerce workload, and an isolated failure lab across the existing local machines. The objective is demonstrable DevOps, DevSecOps, platform engineering, distributed-systems, and SRE skill.

The user has explicitly deferred selling, customer discovery, and commercial product selection. Resource optimization remains an engineering exercise inside this capstone.

## Active plan

1. [Final learning capstone](docs/LEARNING-CAPSTONE.md): system, scope, architecture, tools, and acceptance targets.
2. [Build roadmap](docs/LEARNING-ROADMAP.md): dependency-ordered milestones and passing demonstrations.
3. [Failure exercises](docs/FAILURE-EXERCISES.md): controlled incidents and final examinations.
4. [Lab inventory](docs/LAB-INVENTORY.md): verified specifications, unknowns, and placement constraints.
5. [Mac server runbook](docs/MAC-SERVER.md): Tailscale/SSH access, native Linux deployment, directories, logs and restore checks.
6. [Container runbook](docs/CONTAINERS.md): current commerce runtime, multi-platform builds, data migration, security checks and operations.
7. [Payment workflow](docs/PAYMENTS.md): asynchronous processing, crash windows, retries, stock recovery and isolated failure tests.
8. [Fresh VM recovery](docs/RECOVERY-2026-10-20.md): replacement server at `100.64.68.77`, fresh data and an independently verified Gateway database backup.
9. [Runtime observability](docs/OBSERVABILITY.md): live Grafana dashboards, OpenTelemetry traces/metrics, alerts and controlled failure/load checks.
10. [Suspend/resume network recovery](docs/INCIDENT-2026-10-21-NETWORK.md): Docker bridge repair, VMware power-script mitigation and current IP evidence.
11. [Local CI and artifact trust](docs/CI.md): Gateway builds/scans, native AMD64/ARM64 tests over Tailscale, SBOMs, signed bundles and rejection controls.

These documents govern the current work. Earlier commercial recommendations are historical references.

## Primary languages

- Go: platform API, worker, agent/controller, CLI, and commerce services.
- TypeScript, React, Vite: platform dashboard and small storefront.
- SQL: schema, migrations, queries, and correctness checks.
- Bash, YAML, and HCL: automation, deployment, and infrastructure configuration.

## Engineering rules

- Use synthetic data and fake payments; do not store personal data on the Mac server.
- Run host, storage, security, and network fault experiments only in explicitly identified disposable lab targets.
- Keep heavyweight components in separate profiles and measure their resource use.
- Store source here; locate active VM disks, databases, telemetry, caches, keys, and backup archives outside the synced source directory when configuring the lab.
- Pin compatible versions and validate ARM64/AMD64 support as each component is introduced.
- A stage passes through a working demonstration, an explained failure/recovery, and recorded evidence.
- No cloud account is required for the core capstone. AWS is an optional later exercise; Azure/GCP are deferred.

## Starting point

While the Mac is prepared, the local UI/API slice can run independently. Follow [development instructions](docs/DEVELOPMENT.md), or from the project folder on this Windows machine run:

```powershell
.\scripts\dev.cmd
```

The dashboard is at http://127.0.0.1:5173 and the API at http://127.0.0.1:8080. Inventory, telemetry and deployment runs are explicitly simulated and held in memory. Nothing is deployed to the Mac by this slice.

The real commerce workload has a separate launcher:

```powershell
.\scripts\commerce.cmd
# Full database/concurrency/restart verification:
.\scripts\commerce.cmd verify
```

Its API is at http://127.0.0.1:8081, backed by PostgreSQL with persistent inventory, atomic orders and durable retry keys. Follow [commerce instructions and examples](docs/COMMERCE.md). The dashboard remains a demonstration and is not yet wired to these commerce endpoints.

For the real shopping interface, start the storefront and its dependencies with one command:

```powershell
.\scripts\storefront.cmd
```

Open http://127.0.0.1:5174 to browse products, build a cart, reserve real synthetic stock and look up orders. Reload-safe checkout retries protect uncertain outcomes. Follow [storefront instructions and design](docs/STOREFRONT.md).

Use `scripts\mac.cmd tunnel` and open http://127.0.0.1:8081 for the Mac-hosted storefront. Its database is separate from Gateway's local development database. New checkouts offer four fake-payment outcomes; older reservations are preserved without payment backfill. Follow [PAYMENTS.md](docs/PAYMENTS.md) for current behavior and recovery, [CONTAINERS.md](docs/CONTAINERS.md) for builds and [MAC-SERVER.md](docs/MAC-SERVER.md) for host history. The replacement VM and an independent Gateway database restore have passed verification. Use `scripts\mac.cmd monitor` for the live [observability dashboard](http://127.0.0.1:3000/d/forge-runtime); it is separate from the platform demo's simulated telemetry. Remaining work includes upstream image findings, full GitHub-to-Mac delivery acceptance and registry admission, Ansible host recreation, DNS/HTTPS, full host/key recovery and PITR, and persistent platform jobs/enrollment. Full milestones are not yet complete.

## Historical references

Private GitHub CI with local Gateway execution and verified Mac patch promotion are documented in [DELIVERY.md](docs/DELIVERY.md). CI produces a signed candidate; promotion independently verifies it before changing live app images.

- [Earlier feature catalogue](docs/SCOPE-AND-REQUIREMENTS.md)
- [Earlier product comparison](docs/PRODUCT-REVIEW.md)
- [Earlier customer strategy](docs/CUSTOMER-STRATEGY.md)
