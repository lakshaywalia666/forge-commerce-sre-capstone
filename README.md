<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/hero-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/readme/hero-light.svg">
  <img src="docs/assets/readme/hero-dark.svg" alt="Forge Lab: local infrastructure, real failure modes. Gateway builds and verifies; the Mac deploys and operates." width="1200">
</picture>

# Build it. Break it. Prove the recovery.

**An evolving local capstone in DevOps, DevSecOps, platform engineering and SRE.**

A real commerce workload. Native AMD64 and ARM64 execution. Signed releases. Controlled failures. Evidence you can inspect.

[Architecture](#architecture) · [Gallery](#gallery) · [Quick start](#quick-start) · [Delivery](#delivery) · [Security](#security) · [Roadmap](#roadmap) · [Runbooks](#runbooks)

[**↗ GitHub Actions**](https://github.com/lakshaywalia666/forge-commerce-sre-capstone/actions/workflows/forge-ci.yml) &nbsp; / &nbsp; [**↗ Latest acceptance**](docs/PRIVATE-ACCESS.md#acceptance) &nbsp; / &nbsp; [**↗ Learning capstone**](docs/LEARNING-CAPSTONE.md)

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/stack-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/readme/stack-light.svg">
  <img src="docs/assets/readme/stack-dark.svg" alt="Implemented tools: Go, React, TypeScript, PostgreSQL, RabbitMQ, Docker, GitHub Actions, Tailscale, OpenTelemetry, Prometheus, Grafana, Tempo, Trivy, Gitleaks, Syft, Cosign and OPA." width="1200">
</picture>

</div>

> **Implementation in progress.** The commerce application, container runtime, telemetry, private GitHub CI and controlled patch promotion have working acceptance evidence. The separate platform dashboard uses simulated inventory and operations. Full infrastructure milestones and production readiness are not claimed.

| 🖥️ Two CPU architectures | 📦 Nine runtime containers | 🔐 A verified release path | 💾 Preserved application data |
| :---: | :---: | :---: | :---: |
| Native **AMD64 + ARM64** tests | **5 workload + 4 monitoring** | **Build → sign → verify → promote** | **Before/after DB fingerprints match** |

<sub>Acceptance snapshot: **21 October 2026**. These are recorded results, not live availability or security indicators. [Inspect the evidence →](docs/DELIVERY.md#acceptance-on-2026-10-21)</sub>

---

<a id="the-lab"></a>

## 🧭 What is Forge?

Forge is a learning platform built around one question: **can you explain what happens when the system fails, recover it, and prove that its data is still correct?**

The application is intentionally useful enough to make operations matter. **Forge Supply** lets a visitor browse synthetic products, reserve stock, choose a fake payment outcome and recover an uncertain checkout. Underneath, Go services coordinate PostgreSQL transactions, an outbox, RabbitMQ delivery, idempotent processing and bounded retries. Around that workload, the lab adds secure builds, telemetry, Linux operations and recovery exercises.

| Part | What exists today | Boundary |
| --- | --- | --- |
| **🛍️ Forge Supply** | Responsive storefront, light/dark/system appearance, cart, search/filtering, order lookup and fake-payment status | Synthetic products; no real payments or customer accounts |
| **⚙️ Commerce services** | Go API, atomic stock reservation, persistent retry keys, outbox relay and payment worker | Single PostgreSQL and RabbitMQ failure domain |
| **📊 Observability** | Real OTel metrics/traces, Prometheus rules, Tempo and provisioned Grafana panels | Bounded lab retention; no centralized Loki pipeline yet |
| **🚦 Delivery** | Private GitHub push/manual CI, native tests, scanning, SBOMs, signatures and independent Mac verification | Trusted single-operator runner; reviewed patch promotion |
| **🧪 Failure lab** | Disposable integration targets, process-crash/retry tests, outage exercises and restoration evidence | Host/storage faults belong in explicitly disposable targets |
| **🖥️ Platform dashboard** | React/Go interface for exploring a future developer platform | Inventory, telemetry and deployment operations are **simulated**; enrollment is pending |

**The core lab needs no AWS, Azure or GCP account.** Builds run on existing Gateway hardware; the workload runs in a Linux VM on the Mac. Cloud integration is a later optional exercise. Current GitHub hosting/runner choices and their limits are documented in [delivery operations](docs/DELIVERY.md).

<a id="architecture"></a>

## 🏗️ The architecture

**Gateway and the Mac communicate through Tailscale**, including when placed on different home/office networks. The Mac returned home on 21 October; its current LAN address is inventory, not a replacement connection target. The Mac runs Ubuntu ARM64 in VMware Fusion; Gateway's Ubuntu WSL runs the AMD64 builder and repository-scoped GitHub Actions runner. The architecture artwork records the earlier home/office placement.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/readme/architecture-dark.svg">
  <source media="(prefers-color-scheme: light)" srcset="docs/assets/readme/architecture-light.svg">
  <img src="docs/assets/readme/architecture-dark.svg" alt="Large implemented architecture: GitHub triggers Gateway builds and scans; unsigned archives cross Tailscale for native ARM64 tests; Gateway signs passing evidence; the Mac independently verifies and promotes it. The commerce path connects storefront, API, PostgreSQL, relay, RabbitMQ and worker. OpenTelemetry feeds Prometheus, Tempo and Grafana." width="1380">
</picture>

[Open the full-size architecture →](docs/assets/readme/architecture-dark.svg) · [Host inventory →](docs/LAB-INVENTORY.md) · [Current implementation and limits →](docs/DELIVERY.md)

<details>
<summary><strong>🔎 Expand the technical flowchart — delivery, trust boundaries and data paths</strong></summary>

```mermaid
flowchart TB
  subgraph SOURCE["SOURCE — private GitHub"]
    Engineer["Engineer / reviewed code"] --> Git["Push main or manual dispatch"]
  end
  subgraph GATEWAY["HOME — Gateway / Ubuntu WSL / AMD64"]
    Runner["Repository-scoped Actions runner"] --> Snapshot["Clean Git checkout + source byte binding"]
    Snapshot --> Checks["Go race / vet + React type / unit / build"]
    Checks --> OCI["Build OCI runtime + test archives for both CPUs"]
    OCI --> AMD["Native AMD64 PostgreSQL / RabbitMQ tests"]
    AMD --> Scans["Trivy / Gitleaks / Syft / OPA gates"]
    Sign["Sign release + acceptance with Cosign"] --> Candidate["Accepted release candidate"]
  end
  Git --> Runner
  subgraph MACCI["OFFICE — Mac / Ubuntu VM / ARM64"]
    Transfer["Tailscale SSH / hash-checked archives"] --> ARM["Native ARM64 disposable acceptance"]
  end
  Scans --> Transfer
  ARM --> Controls["Seeded failure + artifact rejection controls"]
  Controls --> Sign
  subgraph PROMOTION["MAC — independently installed delivery gate"]
    Verify["Root-owned key / verifier / policy"] --> Plan["Bind commit / source / release / schema / OCI identities"]
    Plan --> Backup["Dump + restore into a separate temporary database"]
    Backup --> Apply["Replace only API / relay / worker"]
    Apply --> Evidence["Readiness + security + unchanged idle DB fingerprint"]
    Apply -. "On failed candidate health" .-> Rollback["Previous app images / same authoritative database"]
  end
  Candidate --> Verify
  subgraph APP["MAC — commerce runtime"]
    Browser["Forge Supply / browser"] --> API["Go commerce API"]
    API --> DB[("PostgreSQL: orders / inventory / outbox / inbox / fake charges")]
    DB --> Relay["Outbox relay"]
    Relay --> MQ["RabbitMQ: durable queue + dead letters"]
    MQ --> Worker["Payment worker + simulated provider"]
    Worker --> DB
    API -. "Current order/payment state" .-> Browser
  end
  Apply --> API
  subgraph OBS["MAC — observability"]
    Collector["OTel Collector"] --> Prometheus["Prometheus: metrics + alert rules"]
    Collector --> Tempo["Tempo: traces"]
    Prometheus --> Grafana["Provisioned Grafana dashboard"]
    Tempo --> Grafana
  end
  API & Relay & Worker -. "Metrics / traces" .-> Collector
  Backup -. "Verified dump copied off host" .-> GatewayBackup["Gateway backup storage"]
```

The diagram shows logical data flow. Prometheus scrapes the collector's metrics endpoint; the collector exports traces to Tempo. The worker's fake provider is part of the lab implementation, not an external payment processor. A single-node queue or disk is not high availability.

</details>

<a id="gallery"></a>

## 📸 A look inside the lab

Recorded screenshots from the implemented application and lab. Click an image for the original. Product stock, timestamps, charts and request rates are capture-time values; they are not current telemetry.

<table>
  <tr>
    <td width="50%" valign="top">
      <strong>01 / Forge Supply — desktop</strong><br><br>
      <a href="docs/assets/readme/storefront-desktop.png"><img src="docs/assets/readme/storefront-desktop.png" alt="Light-theme Forge Supply storefront with synthetic products, search, inventory and cart." width="700"></a><br>
      <sub>Real catalogue and reservation flow. Synthetic goods; no personal or payment details.</sub>
    </td>
    <td width="50%" valign="top">
      <strong>02 / Runtime observability</strong><br><br>
      <a href="docs/assets/readme/runtime-observability.png"><img src="docs/assets/readme/runtime-observability.png" alt="Recorded Grafana dashboard displaying real API request rate, latency and response metrics during a lab exercise." width="700"></a><br>
      <sub>Real OTel → Prometheus/Tempo → Grafana signals, captured during a lab exercise.</sub><br><br>
      <strong>03 / Durable fake-payment outcome</strong><br><br>
      <a href="docs/assets/readme/payment-approved.png"><img src="docs/assets/readme/payment-approved.png" alt="Dark-theme order confirmation showing a simulated payment approved after a retry; no real money is taken." width="700"></a><br>
      <sub>Retry-once scenario reaches an approved simulated payment without a duplicate successful charge.</sub>
    </td>
  </tr>
</table>

<details>
<summary><strong>📱 More captures — mobile, Kubernetes monitoring and the platform demo</strong></summary>

### Mobile storefront

<a href="docs/assets/readme/storefront-mobile.png"><img src="docs/assets/readme/storefront-mobile.png" alt="Full mobile Forge Supply page with product cards and a cart containing one synthetic item." height="650"></a>

Responsive product browsing, cart controls, theme switching and keyboard focus. This full-page capture can be opened at its original resolution.

### Kubernetes monitoring — live lab

<a href="docs/assets/readme/kubernetes-monitoring.png"><img src="docs/assets/readme/kubernetes-monitoring.png" alt="Recorded Grafana Kubernetes view showing three healthy scrape targets and six ready workload pods." width="480"></a>

Recorded on 22 October 2026 after controlled outages. Separate Kubernetes metrics,
real workload traces and verified persistence; [runbook and evidence →](docs/KUBERNETES-MONITORING.md).

### Platform dashboard — simulated workspace

<a href="docs/assets/readme/platform-demo.png"><img src="docs/assets/readme/platform-demo.png" alt="Forge platform demo dashboard with sample applications, inventory, deployment events and simulated charts, explicitly marked as demo data." width="1100"></a>

This interface explores the platform's intended user experience. Its inventory, deployment events and charts are simulated; the live Grafana runtime view above is separate. [Run the demo →](docs/DEVELOPMENT.md)

</details>

<a id="workload"></a>

## 🛍️ A small storefront with difficult failure cases

The storefront makes correctness visible. A button click can reserve stock, commit a payment task, lose its response, survive a page reload, produce a duplicate message and still need to show a defensible result.

| Capability | Implemented behavior |
| --- | --- |
| **Browse and choose** | Product search, category filtering, stock filtering, cart quantities and integer minor-unit totals |
| **Use it comfortably** | Responsive layouts, light/dark/system appearance, accessible focus states and clear loading/error/empty states |
| **Reserve atomically** | PostgreSQL commits inventory, order, request key, payment and initial outbox event together |
| **Recover uncertain checkout** | Save-before-send session state preserves the exact cart/key; retry or reload can recover the original reservation |
| **Inspect current state** | Persistent order lookup and polling for current fake-payment status |
| **Exercise outcomes** | Approve, decline, fail once then approve, or exhaust bounded retries |
| **Handle duplicate delivery** | Stable provider key, transactional inbox and idempotent settlement protect the tested business effects |
| **Release failed stock** | Failure settlement returns stock once; retries are durably scheduled rather than held in process memory |

**Delivery is at least once.** Tested idempotent effects are not an exactly-once network guarantee. The simulated provider does not demonstrate the guarantees of a real external payment processor. [Read the payment contract and crash windows →](docs/PAYMENTS.md)

<details>
<summary><strong>🔁 Follow one checkout through the services</strong></summary>

```mermaid
sequenceDiagram
  autonumber
  participant UI as Forge Supply
  participant API as Commerce API
  participant DB as PostgreSQL
  participant R as Outbox relay
  participant Q as RabbitMQ
  participant W as Payment worker
  UI->>UI: Save exact cart, payment scenario and retry key
  UI->>API: POST order with Idempotency-Key
  API->>DB: Transaction: reserve stock + order + payment + outbox
  DB-->>API: Commit
  API-->>UI: Original reservation receipt
  R->>DB: Lock due outbox work
  R->>Q: Persistent publish
  Q-->>R: Publisher confirmation
  R->>DB: Record publication
  Q->>W: Deliver event (redelivery possible)
  W->>DB: Idempotent fake-provider transaction
  W->>DB: Commit inbox + settlement or durable retry
  W-->>Q: ACK after settlement commit
  UI->>API: GET current order and payment state
  API->>DB: Query current state
  API-->>UI: Current outcome
```

Checkout does not depend on broker availability: the committed outbox can be published later. The original POST receipt remains a reservation receipt; GET endpoints return the current settled state.

</details>

<a id="delivery"></a>

## 🚦 From one commit to a verified release

<picture>
  <source media="(prefers-reduced-motion: reduce)" srcset="docs/assets/readme/delivery-flow-static.svg">
  <img src="docs/assets/readme/delivery-flow.gif" alt="Illustrated workflow: commit, test, scan, sign, verify and promote. Animation is not a live build-status indicator." width="1200">
</picture>

[Static version / reduced motion →](docs/assets/readme/delivery-flow-static.svg) · [GitHub Actions →](https://github.com/lakshaywalia666/forge-commerce-sre-capstone/actions/workflows/forge-ci.yml)

The recorded release runs used the original lab repository. The private repository created for this checkout skips the release job because the workflow still requires the original repository ID. [Runner trust and repository binding →](docs/DELIVERY.md#trigger-and-trust)

| Gate | What must be demonstrated |
| --- | --- |
| **1 · Bind the source** | The selected source bytes match the exact clean Git checkout and triggering commit |
| **2 · Check behavior** | Go race/vet checks, both React type/test/build suites, and native AMD64 integration pass |
| **3 · Build and inspect** | Both OCI architectures carry provenance; dependency and per-platform High/Critical gates pass; SBOMs identify their subjects |
| **4 · Prove native ARM64** | Exact transferred archives pass SHA256 checks and real disposable tests on the Mac |
| **5 · Prove rejection** | Seeded secrets, broken code, secret-copy attempts and wrong/modified/replayed artifact evidence are denied |
| **6 · Sign the evidence** | Cosign signs the release; a separately signed acceptance receipt binds the trust-rejection results |
| **7 · Independently plan** | The Mac uses installed root-owned code/key/policy to verify source, release, commit, schema and immutable OCI identities |
| **8 · Back up and promote** | Restore-check the dump separately; replace API/relay/worker; require readiness and the unchanged idle database fingerprint |

**A successful build does not automatically deploy.** GitHub coordinates the job; Gateway does the work. Promotion is a separate reviewed CLI operation. The existing patch procedure assumes an idle lab and matching migration checksums. It briefly stops consumers and does not provide zero-downtime deployment or general schema migration automation.

If candidate health fails, the controller selects the previous app images against the **same authoritative database**. It never overwrites newer data with an older dump. A live stale-budget check exercised image rollback; [its verifier repair and successful retry](docs/PRIVATE-ACCESS.md#corrections-verified-during-rollout) are recorded. Isolated controller tests also pass. A deliberately injected live health failure and abrupt-power-loss recovery remain future work.

[CI internals and artifact format →](docs/CI.md) · [Plan/apply commands and trust model →](docs/DELIVERY.md)

<a id="security"></a>

## 🛡️ DevSecOps that makes a decision

| Layer | Controls in the current implementation |
| --- | --- |
| **Source** | Gitleaks scans, redacted findings, curated source snapshots and credential/cache exclusions |
| **Build** | Pinned base images/tools, controlled build inputs, public-only Docker credential context and no operational-secret or Docker-socket mounts in build stages |
| **Dependencies and images** | Trivy gates, Syft CycloneDX SBOMs and checks against the actual selected CPU architecture |
| **Release integrity** | External enrolled public key, signed artifact hashes, expected source/commit checks, OCI/provenance inspection and signed rejection evidence |
| **Delivery policy** | OPA checks; root-owned verifier; protected candidate copies; stale-plan and schema mismatch rejection |
| **Application runtime** | Non-root application processes, read-only roots, dropped capabilities, limits, mounted scoped credentials and private backend networking |
| **Telemetry** | Bounded labels/export queues, redaction, failure visibility and no order IDs or request keys in metric labels |

The trusted lab operator controls Docker, the runner and the signer. These are **not independent security principals**. Private signing uses a managed lab key without public transparency, and no SLSA security level is claimed. Root/Docker administrators can bypass the delivery CLI. Vendor monitoring-image findings remain tracked in [OBSERVABILITY.md](docs/OBSERVABILITY.md), and one native proxy advisory in [PRIVATE-ACCESS.md](docs/PRIVATE-ACCESS.md); an application scan does not clear the whole fleet.

<a id="observability"></a>

## 📈 Observe the failure, then explain it

The real commerce processes emit metrics and traces through OpenTelemetry. Prometheus scrapes the collector's metrics endpoint; Tempo stores traces; Grafana provisions the runtime dashboard from source.

- **Requests:** rate, route/status response counts, latency distributions and API error ratio.
- **Durable work:** pending payments, unprocessed/due-unpublished outbox work and oldest pending age.
- **Outcomes:** publication/processing results and fake-payment transitions.
- **Freshness:** missing/stale observations remain visible rather than becoming a fabricated healthy zero.
- **Trace correlation:** follow a checkout through API, SQL reservation, relay, broker, worker and simulated settlement.

Backlog panels measure the database view of pending work, not RabbitMQ's ready/unacknowledged depth. With no traffic, some latency/error measurements are unknown. Telemetry is bounded and best effort; losing the collector must not stop checkout or settlement. [Dashboards, alert rules and load/incident evidence →](docs/OBSERVABILITY.md)

<a id="failure-lab"></a>

## 🧪 The hard part: defend the invariants

| Exercise | The result that matters |
| --- | --- |
| Concurrent reservations | Stock constraints hold under competing orders |
| Lost response or reload | Retrying the same saved attempt recovers the original reservation |
| Broker unavailable | Checkout commits; the outbox keeps the work recoverable |
| Relay/worker crash windows | Redelivery does not create a second successful fake charge or settlement |
| Temporary provider failure | A bounded durable retry can survive process restart |
| Invalid signature or modified artifact | Verification denies it before live container/configuration changes |
| Failed candidate health | The tested controller restores app images without restoring over the primary DB |
| Data recovery | A dump restores into a separate target and matches the source fingerprint |
| Missing telemetry | Monitoring distinguishes a measurement gap from a healthy observation |

Real native suites and recorded incident checks cover a defined set of failures. Some controller cases use isolated test doubles; larger host, cluster and disaster-recovery examinations remain on the roadmap. [Exercise catalogue →](docs/FAILURE-EXERCISES.md)

<a id="quick-start"></a>

## 🚀 Run the part you want to explore

The launchers below target the configured **Gateway Windows + Ubuntu WSL lab**. Follow [development setup](docs/DEVELOPMENT.md) for tool/runtime prerequisites; [commerce](docs/COMMERCE.md) and [server operations](docs/MAC-SERVER.md) describe their separate persistent data and credentials. Keep source in the checkout and active runtime data, keys, build caches and backups outside synced source.

<details open>
<summary><strong>Option A — open the real Mac-hosted application</strong></summary>

From the existing Gateway checkout, with the Mac VM and Tailscale online:

Configured clients can open [Forge Supply over private HTTPS](https://mac-svr.tail4b0f9e.ts.net/) and [Grafana](https://mac-svr.tail4b0f9e.ts.net:8443/d/forge-runtime) after [pinning the public lab root](docs/PRIVATE-ACCESS.md#pin-and-trust-the-public-root). The SSH-forward commands remain available:

```powershell
.\scripts\mac.cmd tunnel
# Keep this terminal open: http://127.0.0.1:8081
```

In a second terminal:

```powershell
.\scripts\mac.cmd monitor
# Grafana: http://127.0.0.1:3000/d/forge-runtime
# Prometheus alerts: http://127.0.0.1:9090/alerts
```

These commands use the previously configured `forge-mac` SSH alias and pinned host key. If a forwarded port is already occupied, reuse its existing tunnel or stop the owning local launcher. The Mac and local-development databases are separate.

</details>

<details>
<summary><strong>Option B — develop the real storefront locally</strong></summary>

After obtaining private repository access and completing the [development prerequisites](docs/DEVELOPMENT.md):

```powershell
.\scripts\storefront.cmd
# Storefront: http://127.0.0.1:5174
# Commerce API: http://127.0.0.1:8081
```

For the API/database slice without the storefront:

```powershell
.\scripts\commerce.cmd
```

Stop the local storefront/API before the full database/concurrency/restart exercise:

```powershell
.\scripts\commerce.cmd verify
```

Verification intentionally consumes synthetic stock and preserves existing orders. [Storefront protocol and setup →](docs/STOREFRONT.md)

</details>

<details>
<summary><strong>Option C — explore the platform dashboard demo</strong></summary>

```powershell
.\scripts\dev.cmd
# Dashboard: http://127.0.0.1:5173
# Demo API:  http://127.0.0.1:8080
```

Applications, server inventory, deployment runs and telemetry in this slice are simulated/in-memory. It does not enroll real servers or replace the commerce API or live Grafana dashboard. [Demo implementation →](docs/IMPLEMENTATION-NOTES.md)

</details>

<details>
<summary><strong>Option D — run the full local release pipeline</strong></summary>

Gateway needs its configured Docker runtime, WSL tools, signing identity and Tailscale/SSH access to the online ARM64 Mac:

```powershell
.\scripts\ci.cmd
```

In the original lab setup, trusted pushes to `main` triggered the verified release job. CI stores candidate artifacts outside the checkout, and GitHub's job summary points to their local location. Keep untrusted PR/fork code off this shared operator runner. [Full instructions →](docs/CI.md) · [GitHub runner and promotion →](docs/DELIVERY.md)

</details>

<a id="stack"></a>

## 🧰 Tools with a job to do

| Responsibility | Implemented tools | Why they are here |
| --- | --- | --- |
| Application and contracts | **Go · TypeScript · React · Vite · SQL · OpenAPI** | Behavior, durable state and inspectable API contracts |
| Correctness checks | **Go tests/race/vet · Vitest · type checks · native integration suites** | Verify boundaries under concurrency, crashes and storage/transport uncertainty |
| Runtime and builds | **Ubuntu Linux · systemd · Docker Compose · BuildKit · OCI** | Understand processes, identity, namespaces, storage and artifact formats |
| Kubernetes and GitOps lab | **K3s · k3d · containerd · Helm · Argo CD Core** | Separate synthetic workload, local Git reconciliation, scoped networking/RBAC and real recovery exercises; [profile and current evidence](docs/KUBERNETES.md) |
| Host configuration and rehearsal | **Ansible Core · cloud-init · QEMU** | Guard the target, recreate a host baseline, detect/repair drift and rehearse real database/API recovery |
| Durable data and events | **PostgreSQL · RabbitMQ** | Transactional state, outbox/inbox processing, acknowledgements and retry schedules |
| Private connectivity | **Tailscale · OpenSSH** | Pinned private access between home Gateway and office VM |
| Private web access | **MagicDNS · Caddy · local PKI · Windows trust store** | Certificates and renewal on the Mac, exact browser origins and private HTTPS; [rollout and current evidence](docs/PRIVATE-ACCESS.md) |
| Delivery | **Git · GitHub Actions · self-hosted runner · Python/Bash tooling** | Bind code to evidence; separate candidate creation from promotion |
| Source and artifact security | **Gitleaks · Trivy · Syft · Cosign · OPA** | Detect, inventory, authenticate and deny invalid evidence |
| Telemetry and load | **OpenTelemetry · Prometheus · Grafana · Tempo · k6** | Explain request paths, latency, backlog, missing data and bounded load |
| Recovery | **pg_dump/pg_restore · fingerprints · off-host copies** | Demonstrate readable restores and preserved synthetic business state |

Versions/digests live in the Dockerfiles, lockfiles, `ci/tools.lock.json` and deployment configuration. Future tools below are learning profiles, not software already running on the machines.

<a id="roadmap"></a>

## 🗺️ Where the lab gets harder

The roadmap is dependency-driven. Heavy profiles run separately within the verified CPU, memory and disk budgets; adding every tool at once would hide the systems lessons.

| Track | Current foundation | Next substantive work |
| --- | --- | --- |
| **Host reproducibility** | Guarded Ansible baseline; fresh AMD64 VM provisioning, drift checks and real DB/API restore | ARM64 cold rebuild, enrollment/key recovery and broader tool/host coverage |
| **Network and ingress** | MagicDNS, local-CA HTTPS, exact origins, private listeners and certificate failure/restart checks | CA recovery/rotation, identity, traffic policy and packet-level troubleshooting |
| **CI and supply chain** | Both native suites, signed evidence and independent patch gate | Registry publication/admission and a separately authorized release signer |
| **Kubernetes and GitOps** | Separate K3s/Helm/Argo CD Core profile; scoped controls, recovery, [Core/Redis remediation](docs/KUBERNETES-ADDONS.md) and [live Kubernetes telemetry with outage tests](docs/KUBERNETES-MONITORING.md) | Remaining node findings, team environments, admission signatures and progressive delivery |
| **Identity and secrets** | Scoped service roles and mounted operational credentials | Keycloak/OIDC, SOPS/age, OpenBao and rotation/recovery exercises |
| **Runtime and application security** | Source/image gates, constrained containers and policy tests | Semgrep CE, OWASP ZAP, Falco/auditd, Kyverno and posture profiles |
| **Telemetry and SRE** | Live metrics/traces, alert rules and a k6 baseline | Loki/Alertmanager, declared SLOs, richer incident drills and profiling |
| **Data and disaster recovery** | Verified DB restores, off-host copies and preserved fingerprints | pgBackRest/WAL/PITR, replication, full host/key recovery and measured RTO/RPO |
| **Capacity and specialist systems** | Resource ceilings and a measurable workload | OpenCost/VPA, Toxiproxy/tc, Kafka/CDC, Temporal, mesh/identity and storage comparisons |

Single-host replicas demonstrate mechanics, not physical host-failure resilience. A local volume or VM snapshot is not an independently tested application backup. Full milestones require working results, explained failure/recovery and recorded evidence.

[Full learning capstone →](docs/LEARNING-CAPSTONE.md) · [Milestones and acceptance targets →](docs/LEARNING-ROADMAP.md)

<a id="source-map"></a>

## 📁 Find your way through the source

```text
Forge/
├── apps/
│   ├── storefront/       # Real shopping / reservation / fake-payment UI
│   └── web/              # Platform dashboard demo
├── cmd/                  # Go API, jobs, migrations, demo and test commands
├── internal/             # Commerce rules, persistence, instrumentation, tests
├── api/                  # OpenAPI contracts
├── ci/                   # Build, scan, sign, verify and native acceptance
├── policies/             # OPA release policy and rejection tests
├── deploy/
│   ├── containers/       # Runtime Compose profile and operational controller
│   ├── observability/    # Collector, metrics, traces, dashboards and rules
│   ├── private-access/   # Local certificate authority, HTTPS and client checks
│   └── promotion/        # Independently installed Mac verification/patch gate
├── infra/                # Ansible baseline, guarded inventory and host/recovery tools
├── experiments/          # Scoped load/observability exercises
├── scripts/              # Local launchers, packaging and documentation assets
└── docs/                 # Runbooks, architecture, acceptance and screenshot assets
```

<a id="runbooks"></a>

## 📚 The operator's bookshelf

| Start with | Continue with |
| --- | --- |
| [🧭 Final learning capstone](docs/LEARNING-CAPSTONE.md) | System scope, engineering tracks and operating boundaries |
| [🗺️ Learning roadmap](docs/LEARNING-ROADMAP.md) | Dependencies, passing demonstrations and remaining work |
| [🖥️ Lab inventory](docs/LAB-INVENTORY.md) | Hardware, architecture, placement and cross-site access |
| [🚀 Development guide](docs/DEVELOPMENT.md) | Gateway setup and demo entry points |
| [🛍️ Storefront guide](docs/STOREFRONT.md) | Cart/retry state, themes and browser failure behavior |
| [⚙️ Commerce guide](docs/COMMERCE.md) | Database/API contracts and concurrency checks |
| [🔁 Payment workflow](docs/PAYMENTS.md) | Outbox, retries, deduplication, ledger and crash windows |
| [📦 Container operations](docs/CONTAINERS.md) | Images, mounts, networks, budgets and maintenance |
| [📈 Observability](docs/OBSERVABILITY.md) | Metrics, traces, alerts, load checks and known findings |
| [🔐 Local CI and trust](docs/CI.md) | Tool pins, artifact format and rejection evidence |
| [🚦 GitHub delivery](docs/DELIVERY.md) | Runner identity, independent verification, promotion and accepted release IDs |
| [💾 Fresh VM recovery](docs/RECOVERY-2026-10-20.md) | Reconstructed server and independent Gateway restore |
| [🧱 Host automation](docs/HOST-AUTOMATION.md) | Ansible, fresh-VM convergence/drift/recovery and verified root storage growth |
| [🔒 Private HTTPS](docs/PRIVATE-ACCESS.md) | Local CA, client trust, renewal, network restrictions and incident corrections |
| [☸️ Kubernetes and GitOps](docs/KUBERNETES.md) | Isolated K3s/Helm/Argo profile, resource/security boundaries and recovery evidence |
| [🧪 Failure exercises](docs/FAILURE-EXERCISES.md) | Controlled incident targets and final examinations |
| [🛠️ Network incident](docs/INCIDENT-2026-10-21-NETWORK.md) | Suspend/resume diagnosis, bridge repair and mitigation |
| [🐧 Mac server](docs/MAC-SERVER.md) | Host history, services, tooling and operational layout |

<details>
<summary><strong>🎨 About the README visuals</strong></summary>

The banners, architecture map, tool icons and 6.5-second GIF are original repository assets. Dark/light variants use GitHub's supported `picture` element. The delivery animation is an illustration; a reduced-motion static alternative is included. All gallery images are original, unaltered lab captures. No third-party badge generator or animated SVG service is required.

With Pillow available, regenerate vector assets and the GIF locally:

```sh
python scripts/build-readme-assets.py
```

GitHub supports [embedded images and theme-aware pictures](https://docs.github.com/en/get-started/writing-on-github/getting-started-with-writing-and-formatting-on-github/basic-writing-and-formatting-syntax), [Mermaid diagrams](https://docs.github.com/en/get-started/writing-on-github/working-with-advanced-formatting/creating-diagrams) and GIF images. SVG animation is not supported, so the moving asset uses GIF. [GitHub rendering reference](https://docs.github.com/en/repositories/working-with-files/using-files/working-with-non-code-files).

</details>

<details>
<summary><strong>🗃️ Earlier product exploration</strong></summary>

Customer discovery and commercialization were deferred in favor of engineering practice. The [feature catalogue](docs/SCOPE-AND-REQUIREMENTS.md), [product comparison](docs/PRODUCT-REVIEW.md) and [customer strategy](docs/CUSTOMER-STRATEGY.md) remain historical references, not implementation promises.

</details>

---

<div align="center">

**Built on local machines. Understood through evidence.**

[Back to top ↑](#build-it-break-it-prove-the-recovery)

</div>
