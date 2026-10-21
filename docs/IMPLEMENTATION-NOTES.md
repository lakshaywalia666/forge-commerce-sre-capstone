# First UI/API slice: implementation evidence

Date: 2026-10-20. This is parallel application work while the Mac Linux server is prepared; it does not complete the infrastructure or business-application milestones.

## Delivered

- React/TypeScript/Vite dashboard: overview, applications, servers, deployments, lab guide and settings.
- Go HTTP API with explicit demo metadata, process health, typed inventory and session-local deployment simulations.
- Search, combined application filters, deployment filters, detail dialogs, stage logs and command search.
- Dark/light/system appearance, saved browser preference, mobile navigation, focus handling, and reduced-motion styling.
- A Windows launcher and a cross-platform Node launcher; executables and runtime caches stay outside source.
- OpenAPI contract, pinned JavaScript dependencies and a lockfile.

## Verified

- TypeScript check and Vite production build passed.
- Four frontend tests passed: combined filters, release search, completed-run success-rate calculation and relative-time display.
- Go tests passed: explicit demo metadata, invalid input/origin/body rejection, idempotent HTTP retry, lifecycle transitions, failed-release retention, concurrent retry ownership and environment separation.
- `go vet ./...` passed.
- The Windows `scripts/dev.cmd` launcher started both services; the dashboard returned HTTP 200 and the Go health endpoint returned `ok`. Owned listeners were stopped after verification.
- Browser interactions verified application search, combined-filter empty results, application details, successful and failed-readiness simulations, prior-version retention after failure, command navigation, search-field autofocus/Escape, and light-theme persistence across reload.
- Responsive checks used desktop 1440 x 1050 and narrow 390 x 844 viewports. An offscreen absolute table-header element initially expanded the document; positioning the table's scroll container fixed it. At the narrow check, document width was 375 CSS pixels for a 390-pixel viewport (no document-level horizontal overflow).
- Browser console checks reported no errors or warnings during the verified online flows.
- Stopping the owned development API produced the expected offline alert, explicitly labeled the retained snapshot, and disabled new deployment actions. Preview processes were stopped after QA; use the launcher to start a new session.

The native browser screenshot surface rendered an enlarged crop in one observation; the browser's page screenshot API was used for layout inspection and saved previews instead.

## Important regression fixes

1. Failed simulations now retain the most recent successful release, not the initial fixture version.
2. A staging simulation cannot replace the displayed production version of an application.
3. Automatic polling does not continually abort a slower pending request; a forced post-mutation refresh can replace an older request.
4. Command search focuses its input, and mobile icon-only search has an accessible name.
5. Skip-to-content focuses the main region without overwriting the hash-based page route.

## Limits

Dashboard inventory, resource values, historical events and traffic are sample data. Simulations execute no builds or infrastructure commands; their records reset on API restart. The APIs are unauthenticated and loopback-only. A separate commerce service now has PostgreSQL persistence and real order/inventory logic; see [COMMERCE.md](COMMERCE.md). Server agent enrollment, real monitoring and backup execution remain pending.

Ordinary Windows Go tests passed; no Linux/ARM runtime or race-detector result is claimed. Mac/server setup and physical-network tests remain pending.

## Local tools used

- Existing bundled Node.js 24.19.0 and pnpm 11.25.0.
- Go 1.27.3 Windows AMD64 archive downloaded from go.dev; SHA-256 checked against the official download metadata before extraction into the per-user cache. No global PATH or system installation was changed.

Use [DEVELOPMENT.md](DEVELOPMENT.md) for run commands and the next coding slice.

## Commerce slice: 2026-10-20

Implemented a separate Go API on 127.0.0.1:8081 with PostgreSQL 18, versioned embedded SQL migrations, synthetic product initialization and durable inventory/order transactions. Successful retry keys, orders and price snapshots are persistent. The API uses a restricted database role; migration credentials and runtime binaries are outside source. The Forge dashboard continues to use its demo API.

Full `scripts/commerce.cmd verify` execution passed against Docker Desktop's actual PostgreSQL container:

- 32 concurrent HTTP buyers for one unit: one creation, 31 stock conflicts, inventory zero.
- 32 concurrent HTTP attempts using one key: one creation, 31 replays, a single stock deduction; a changed cart with that key returned conflict.
- Partial cart failure restored earlier stock deductions and discarded the uncommitted key; the same key succeeded after restocking.
- Canonical cart retries, immutable price snapshots, new-pool persistence, malformed-input rejection and restricted-role permissions passed.
- Concurrent migration runners, migration checksum drift detection and non-restocking seed reruns passed.
- An actual API process restart retained the exact order.
- During a real PostgreSQL outage, `/healthz` remained HTTP 200 while `/readyz` and order submission returned HTTP 503. The same API process recovered when PostgreSQL restarted; retrying returned the original order.
- Replacing the PostgreSQL container with its named volume retained the exact order, successful retry key and inventory. Initialization was rerun without resetting data.
- Existing control-plane Go tests also passed; `go vet ./...` and Node syntax checks passed.
- The Windows `scripts/commerce.cmd` start command returned healthy process/readiness endpoints and three real products. Its owned API was stopped after the check.

The initial integration harness used `ConnConfig.ConnString()` after changing copied configuration fields. pgx preserves the original string, so that harness reached the normal synthetic database. The harness now constructs an explicit temporary-database URL and verifies both `current_database()` and `current_user` before starting runtime tests. The one synthetic order and permission-probe table created by the failed run were identified and removed, and its single stock deduction restored, before the passing run. Subsequent integration tests used their isolated database and cleaned it up.

Each successful verification retained an intentional synthetic order in the normal database as persistence evidence, then stopped its API and database. The two verification runs for that slice left two such orders; the second was `001c14ec-5bb2-4bf7-b035-b0f47cef6dc3`. Later storefront checks below added further synthetic evidence. The volume and generated credentials remain available for the next launcher run. See [COMMERCE.md](COMMERCE.md) for commands, constraints and transaction semantics. These results do not claim a backup restore, race-detector run, production capacity or Mac/Linux API execution.

## Forge Supply storefront: 2026-10-20

Implemented the real shopping application in `apps/storefront`, with live PostgreSQL inventory, search/category/stock filters, cart editing, reservation confirmation and order lookup. Appearance supports light/dark/system preferences. The separate storefront launcher on port 5174 starts the commerce API and database or reuses an already healthy API. It does not replace or start the platform demo on port 5173.

The browser checkout protocol saves its key and exact payload together in per-tab session storage before POST. Uncertain outcomes lock that attempt for an explicit retry, including after reload. Storage failures and malformed/mismatched successes do not silently create a fresh attempt. This is reload recovery; closing a tab or clearing browser storage is outside the guarantee.

Verification completed:

- Root `pnpm check` and `pnpm build` passed for both web applications. `pnpm -r test` passed all 12 frontend tests: eight storefront protocol tests and four existing dashboard tests.
- `go vet ./...` and Node syntax checks passed. The full real PostgreSQL verification was rerun after permitting the exact local storefront origins: all Go tests, 32-buyer competition, 32-retry deduplication, migrations/permissions and API/database outage/replacement checks passed.
- The Windows `scripts/storefront.cmd` launcher started PostgreSQL, initialized the existing schema and served the API/UI without resetting existing stock.
- Browser search plus category filtering produced the correct empty state, and reset restored the collection. Additions, quantity changes and totals worked.
- The browser placed order `94e2af17-af82-4d09-9d2a-4a49c3db7f1c`: two notebooks plus one cable, total 129700 paise. Its confirmation and exact price snapshot survived a page reload.
- Order lookup rejected an invalid ID and displayed a clear 404 state for a nonexistent UUID.
- A controlled row lock from a session named `forge_storefront_qa` caused the API's lock timeout and HTTP 503. The browser retained its pending key/cart and disabled edits. PostgreSQL was then stopped, the page reloaded, and the pending checkout remained available with offline catalogue feedback. After PostgreSQL restarted, explicit Retry created exactly one adapter reservation, order `40a68796-b855-4e25-8bbb-4e6993ba86cd`, total 149900 paise. Adapter stock moved from seven to six. The fault session was terminated by database shutdown; no QA lock sessions remained.
- At a 390 x 844 viewport, both root client width and content scroll width were 375 CSS pixels: no horizontal document overflow. Entering a quantity above available stock disabled a new checkout and showed the limit. The kit link focused the kit heading. The collection link focused its heading as well.
- Light/dark changes worked, and dark appearance survived reload. A final online browser console read reported no errors/warnings after reload. Reduced motion is implemented in CSS; no assistive-technology audit is claimed.

Screen evidence is saved outside source in `%USERPROFILE%\.cache\forge-lab\screenshots`: `forge-supply-desktop.png`, `forge-supply-mobile.png` and `forge-supply-order.png`. Browser screenshot capture failed once and succeeded through the documented viewport screenshot alternative; no app error was involved.

Synthetic orders are retained as lab evidence. The QA cart was cleared. Owned Gateway preview processes and its database were stopped after that verification, preserving the named volume and credentials. Run [STOREFRONT.md](STOREFRONT.md)'s launcher to start that independent environment again. Later native Mac deployment evidence follows.

## Native ARM64 server deployment: 2026-10-20

Verified `mac-svr` Ubuntu 26.04.1 ARM64 over Tailscale `100.65.71.77`: 7 visible CPUs, approximately 10 GiB RAM, 60 GiB virtual disk, 28.5 GiB root LV with approximately 19 GiB free, and approximately 28.47 GiB unallocated VG space. No disk resize or LAN/static-IP/router changes were made. `tailscale ping` observed a direct path through `192.168.1.13:41641` in 7 ms. Windows and WSL each use a separate private Ed25519 key outside source and a pinned SSH host identity; both `ssh forge-mac` paths passed.

Added versioned scripts under `infra/hosts/mac-svr`, `scripts/build-mac-release.mjs` and `scripts/mac.cmd`. Created service/operator accounts, explicit code/config/runtime/log/backup directories, SSH validation/reload, bounded journald settings, native PostgreSQL 18.6 and a hardened systemd application service. The runtime receives only a restricted database URL through a systemd credential; privileged migrations use PostgreSQL's local peer-authenticated maintenance account. No owner password or credential entered source or release artifacts.

Release `20261020T072935Z-7a2b8be215ae` contains cross-compiled Linux ARM64 Go binaries, the static storefront and SHA-256 manifest. The protected release is selected through `/srv/forge/current`. Its HTTP service and PostgreSQL listen only on Ubuntu loopback; Windows OpenSSH forwards local 8081 for the browser. The Mac database is new and independent of Gateway's Docker volume.

Verification evidence:

- `go test ./...`, `go vet ./...`, root `pnpm check` and all 12 frontend tests passed. The release's storefront build passed. Ordinary Go tests do not silently count skipped database integration tests as a new Linux concurrency result.
- Shellcheck and Python/Node syntax checks passed for the added operational scripts.
- The cross-compiled storefront boundary/origin tests ran on Linux ARM64, including a real outside-root symlink escape rejection. Windows may skip symlink creation when permission is unavailable; Linux executed it successfully.
- Baseline rerun converged without resetting state. The first promotion caught an unsupported `Path.open(opener=...)` call before starting the service; this was corrected to built-in `open` with explicit creation permissions, then promotion and all operational checks passed.
- Host verifier passed service state, protected credential/release permissions, unprivileged application identity, actual systemd isolation/memory limit, loopback listeners, catalogue and built HTML response.
- Scoped incident created order `3cc256fa-06c7-4e16-9196-c752a8901b8b`; identical retries returned the original order. A real API restart preserved it. Stopping PostgreSQL left process liveness 200 while readiness and writes returned 503. Starting PostgreSQL recovered the same API process. All retries/restarts together consumed one stock unit.
- The custom-format dump `/var/backups/forge/commerce_20261020T073500Z_79e01a40.dump` restored successfully into a separately named temporary database. All six business/migration tables matched the pre-dump fingerprint; only the generated restore database was removed. The matching root-only `.verified.json` report is retained.
- Incident evidence: `/srv/forge/artifacts/acceptance-23ae2e6961424faba0edd5a9c7938b13.json`.
- Browser testing through the actual SSH tunnel loaded all three catalogue products and created one notebook reservation, order `d72b0c3c-a0b3-4a9a-a4b2-12563b47fb3f`. The confirmation survived a browser reload. Screenshot: `%USERPROFILE%\.cache\forge-lab\screenshots\mac-native-checkout.png`.

The native service remains enabled and running. The browser tunnel is session-owned; `scripts/mac.cmd tunnel` recreates it later if closed. No VM reboot, host-loss/PITR/off-host restore, Linux race detector, production capacity or failed-release rollback result is claimed. Native logs and archives remain outside synced source. See [MAC-SERVER.md](MAC-SERVER.md) for commands and limitations. Fake payments/outbox, application containerization, identity/HTTPS, CI and platform enrollment remain pending.

## Mac Docker and operator tools: 2026-10-20

At the user's request, installed Docker's official signed stable apt repository for Ubuntu 26.04 ARM64. Exact selected package versions are recorded in `/etc/forge/docker-packages.txt`: Engine/CLI 29.9.1, containerd 2.4.2, Buildx 0.38.0 and Compose 5.6.0. Ubuntu packages add Ansible Core 2.20.1 and GNU Make 4.4.1. The installer initially stopped when an early-exiting `awk` in a `pipefail` pipeline closed `apt-cache` output; the parser now consumes its input, and the corrected installation completed. Conflicting distro engines were absent and no existing engine was removed.

Docker/containerd are enabled and active. The Unix socket remains privileged; the `docker` group has no users and neither `lw` nor `forge` was added. Bounded local container logs are configured. No Docker TCP listener, application container, application volume or public port was created.

Verification passed:

- ARM64 `hello-world` ran with no network, read-only filesystem, dropped capabilities, no-new-privileges and small memory/PID limits.
- Resolved hello-world digest `sha256:11a3eb1597e864c51b3f56733cb2e8a90bf0c284bfc05f9444d81c558bc848aa` was used for an isolated Compose job; it exited zero.
- Buildx built/loaded `forge-build-smoke:local` from scratch and Docker reported `arm64`.
- Scoped cleanup removed test containers; the two tiny test images and a small BuildKit cache remain for inspection. No global pruning or application-data deletion was performed.
- Ansible local execution returned `SUCCESS`, `changed: false`, `ping: pong` as the operator. There is not yet an Ansible host playbook.
- The native commerce API stayed ready through installation and container tests; its database and service did not migrate. Its browser tunnel still returned readiness success afterward. Docker introduced no TCP listener; HTTP and PostgreSQL remained loopback-only.
- Idle observation afterward: root filesystem used approximately 8.5 GiB, approximately 19 GiB free; approximately 825 MiB guest RAM used. These observations do not establish load capacity.

Repeatable source: `infra/hosts/mac-svr/install-docker.sh` and `verify-docker.sh`. Kubernetes/Helm, CI/security scanner profiles, an image registry and application container deployment remain next-stage work.

## Ubuntu update and full CLI prerequisites: 2026-10-20

The user requested server updates, all project prerequisites and Docker operator access. Applied 24 available Ubuntu updates, installed 73 dependency/prerequisite packages plus ripgrep, and retained Ubuntu's normal phased rollout for ten deferred systemd-related packages. A normal simulated upgrade then proposed zero eligible changes. No Ubuntu release upgrade, automatic package/kernel removal, disk resize, network change or reboot occurred. `/var/run/reboot-required` was absent and `dpkg --audit`/failed-unit checks were clean. The maintenance unit completed successfully.

Before updating, root-only host configuration/package inventories were archived in `/var/backups/forge/maintenance/20261020T074937Z`, and a fresh logical dump passed the separate-database restore check. Existing systemd services remained operational after maintenance.

Explicitly added `lw` to the `docker` group. A fresh SSH session ran Docker client/server queries and an ARM64 hello-world container without sudo. Socket permissions remained `srw-rw---- root:docker`; no world-writable socket or passwordless sudoers entry was created. The `forge` account is still outside the Docker group. The baseline Docker installer now reports existing membership accurately when rerun.

Added `maintain.sh`, `resolve-tools.py`, `tools.lock.json`, `install-project-tools.py` and `verify-project-tools.py` under `infra/hosts/mac-svr`. The locked native release binaries/archives use official HTTPS sources and verified SHA-256 values before extraction/execution. Executables are in root-owned version directories under `/opt/forge/tools`, with `/usr/local/bin` links; approximately 2.1 GiB is installed there. Python scanners use isolated virtual environments and recorded resolved requirements. Installation required an explicit task-specific GOPATH for Go checksum-database state in the transient systemd unit; this was fixed without disabling checksum verification, and the rerun completed successfully. An initial Windows-side metadata lookup encountered a CA-chain error; metadata resolution was completed on Ubuntu with normal TLS validation, without bypassing it.

Installed Go 1.27.3, Node.js 24.22.0 LTS, pnpm 11.25.0, kubectl 1.36.5, Helm 4.3.1, Argo CD CLI 3.5.5, OpenTofu 1.13.1, TFLint 0.64.0, OPA 1.21.3, Conftest 0.71.1, Trivy 0.76.0, Syft 1.55.0, Gitleaks 8.30.1, SOPS 3.13.3 and k6 2.3.0. Semgrep 1.181.0, Checkov 3.3.29 and govulncheck (x/vuln v1.9.0) are also available. Ubuntu provides Cosign 2.6.2, age, restic, pgBackRest, native GCC/build dependencies, Python venv/pip/pipx, Ansible/YAML linting and system/network diagnostics.

Final operator tool report: `/srv/forge/artifacts/tool-verification-1792483507.json`. Checks passed for all command startup/version invocations, OPA/Conftest positive/negative policy fixtures, a Semgrep code finding, redacted Gitleaks synthetic-token detection, Checkov root-user rejection and non-root acceptance, CycloneDX SBOM generation, SOPS/age encryption/decryption using a temporary key, OpenTofu/TFLint validation, Helm lint, kubectl client dry-run and three successful k6 health reads. The Checkov smoke initially selected the user-presence check; after inspecting the tool's policy listing it now selects `CKV_DOCKER_8` for root-user rejection. No application policy was changed to make a test pass.

Trivy downloaded its vulnerability database into the operator cache and scanned Docker's local hello-world image. JSON evidence: `/srv/forge/artifacts/trivy-hello-world-smoke.json`, schema version 2. No claim of a vulnerability finding or comprehensive application scan is made from this tiny image check.

Native toolchain verification on a synthetic source copy in `/srv/forge/workspaces/prerequisite-check` passed `go test -race ./...`, `go vet ./...`, frozen pnpm installation, type checks, all 12 frontend tests and both production builds on Linux ARM64. Windows source directory mode bits initially imported read-only application folders; operator write permission was restored only on the verification copy's app directories, then dependency installation/builds passed. This native Go command did not enable PostgreSQL integration tests; earlier real DB evidence is separate. The deployed release and its data were not replaced by these checks.

Final observed storage: about 14 GiB used and 13 GiB free in root; approximately 28.47 GiB VG space remains unallocated. Idle RAM used was approximately 787 MiB with about 10 GiB available including reclaimable cache. Source remains on Windows; server tool caches, source-check artifacts and runtime data are outside OneDrive. The app, PostgreSQL, Docker and Tailscale remained active, and no failed systemd units remained. No Kubernetes/Argo CD server, identity/secrets server, message broker, registry or observability stack was activated by CLI installation. Those are resource-profile deployments, not completed milestones.

## Clean VM restart after maintenance: 2026-10-20

Although Ubuntu did not require a kernel reboot, `needrestart` identified older libraries in persistent processes. Per the planned maintenance/recovery workflow, performed one clean Ubuntu VM reboot after confirming Tailscale, Docker/containerd, PostgreSQL and Forge boot enablement and the enabled SSH socket. The `ssh.service` is socket-activated rather than directly enabled.

Boot ID changed from `1e8068f9-14ea-404b-890d-8a913c1217bb` to `882cc156-aab9-4c23-9139-24d6da824a79`. SSH/Tailscale, Docker/containerd, PostgreSQL and Forge all returned active with zero failed systemd units. Forge readiness returned 200 under new instance `ecec9183-d70e-45ca-84c9-37aa76127e2c`. Browser order `d72b0c3c-a0b3-4a9a-a4b2-12563b47fb3f` retained reserved status, one notebook, INR total 49900 paise and the exact timestamp/line data observed before reboot. Windows and WSL each reconnected using their pinned keys; fresh operator sessions used Docker without sudo. The browser tunnel was recreated and Windows loopback readiness returned the same new instance ID. Root usage remained approximately 14 GiB with 13 GiB free.

This verifies a clean same-VM reboot and automatic service/data recovery. It does not change the pending independent backup/PITR/host-loss or full milestone acceptance claims above. The earlier statement that no reboot occurred describes the apt phase before this planned restart.

## Commerce containers and safe data migration: 2026-10-20

Added multi-stage Docker builds for Linux ARM64/AMD64, a minimal non-root scratch runtime, shell-free health check, distinct database test image, deny-by-default build context and curated source packer. Database credentials now support mounted files; tests reject ambiguous/missing/blank sources and redact read errors. The final application image includes the compiled storefront and API/migration/health binaries, while compiled test code stays in its separate target. Local source tags are hashes of packaged files, not Git commits or signed provenance.

The dedicated Mac Compose profile enforces a read-only application root, dropped capabilities, no-new-privileges, memory/CPU/PID budgets, only loopback HTTP publishing and no database host port. PostgreSQL joins only an internal backend network and retains data in external named volume `forge-runtime-pgdata`. Mounted secret files use explicit numeric ownership; owner credentials and Docker's socket are absent from the runtime container. The API needs a second normal frontend bridge: Docker 29 had recorded a requested port binding but did not actually publish it while the API joined only an internal network. Runtime verification now checks both requested and actual port mappings.

The initial image scan identified two High x/text advisories, GO-2026-6629 and GO-2026-5970. Updated x/text to 0.41.0 and its required x/sync to 0.22.0, rebuilt both platforms and passed Windows Go unit/vet checks. The patched image is `sha256:e45b2ee9273a8c4a03124254df2edff7eabe5cda2e99dbce9e8b8189597f4710`, tag `20261020t085225z-53bac1a5e2bd`. Trivy High/Critical gates passed for ARM64 and AMD64, and Syft generated each platform's CycloneDX SBOM. Gitleaks found no leaks in the curated source snapshot. Reports remain under `/srv/forge/artifacts/container-images`. This is automated scan evidence, not a comprehensive security assessment.

Native acceptance ran on Mac ARM64 and Gateway WSL/Docker AMD64, using freshly named private databases. Both passed the full real PostgreSQL suite: 32 buyers/one winner, 32 retries/one creation, multi-item rollback, immutable prices, restricted roles, migration serialization/drift, non-restocking initialization and HTTP validation. A first Gateway migration job raced the image's temporary socket-only initialization server; waiting on TCP readiness fixed the harness. The independent legacy Gateway launcher encountered a Docker Desktop port-forward error on 55432; its existing data was retained, and the new private-network acceptance flow passed without host ports.

The Mac staging profile passed API container replacement, database outage with liveness 200/readiness+writes 503, recovery in the same API process, database replacement with volume/order/key/stock preserved, and separate-database restore of all six business/migration tables. Evidence: `/srv/forge/artifacts/container-exercise-20261020T090016Z.json`. The verifier's initial role check incorrectly selected a database named after the owner role; it now explicitly selects `forge_commerce`.

Cutover quiesced native and staging APIs, saved the native dump, replaced only the explicitly owned staging database, restored native rows, reapplied grants and checked canonical fingerprints. All six tables matched; native API was disabled and the container API promoted to loopback 8081. Native PostgreSQL and the old executable release remain a pre-cutover archive. After accepting container writes, automatic fallback to the stale native database is forbidden. Native deploy/incident tools now refuse the retired path; general verification and backup commands dispatch to the primary profile.

Cutover evidence: `/srv/forge/artifacts/container-cutover-20261020T090129Z.json`. Fresh primary archive `/var/backups/forge/containers/20261020T090141Z_b796b5.dump` restored with matching rows in a temporary database. Existing browser order `d72b0c3c-a0b3-4a9a-a4b2-12563b47fb3f` retained its exact state, notebook line, 49900-paise total and timestamp. Gateway native acceptance output: `/home/lw/.cache/forge-lab/container-tests/run-MPP1ATYt/acceptance.txt`. Shellcheck passed new acceptance/deploy scripts; nine Python operational sources parsed successfully.

DHCP changed the Mac LAN address to 192.168.1.14 and Gateway Windows to 192.168.1.2 during this work; Tailscale rediscovered the direct path and SSH recovered. No LAN configuration was changed. Root use reached about 17 GiB with 9.9 GiB free; idle Docker readings were approximately 3.7 MiB for API and 47.6 MiB for PostgreSQL. No disk expansion or global cache/volume pruning occurred. [CONTAINERS.md](CONTAINERS.md) records current operations, limits and remaining work. GitHub/Docker Hub publication, CI/signatures, fake-payment worker, Ansible recreation, direct HTTPS and independent recovery are not complete.

After promotion, one clean VM reboot verified Docker/container startup with no manual `up`: boot ID became `fed2c333-09a4-415d-9f67-1bdf813050eb`, both containers returned healthy, API instance changed and the exact retained browser order matched. No failed systemd units remained, and the privileged general verifier passed again on the primary profile. Evidence: `/srv/forge/artifacts/container-reboot-before.json` and `container-reboot-after.json`. Recreated Windows tunnel and browser reload showed the existing notebook reservation. Same-VM restart success does not establish off-host recovery, PITR, power-loss durability or capacity. Public exercise/cutover evidence files use 0640 for operator-group inspection; credential and database backup files remain restricted.

## Durable fake payments and replacement VM: 2026-10-20

Added a second checksummed SQL migration, a transactional order/payment/outbox write, a publisher-confirm relay and a manual-ack RabbitMQ worker. The simulated provider has its own durable ledger transaction; the worker settles through a unique inbox event, bounded retries and a single stock release on final failure. Duplicate delivery and three real process-crash windows are tested. Network delivery remains at least once, and the provider is a simulation in the same PostgreSQL system. The storefront now presents approve, decline, retry-once and exhausted-retry scenarios, preserves uncertain checkout keys across reloads, and polls current payment state without remounting its payment panel. See [PAYMENTS.md](PAYMENTS.md) for guarantees and limits.

The runtime now contains API, PostgreSQL, RabbitMQ, relay and worker with private dependency networking, mounted role-specific credentials and resource budgets. Multi-platform application/test images passed native ARM64/AMD64 database and broker acceptance. The isolated suite covers concurrent duplicates, poison dead letters, worker/broker interruption, durable backlog, retry scheduling and final stock state. Go race/unit/vet checks, 14 frontend tests, both type checks/builds and fresh High/Critical application/broker scans passed. A silent-peer AMQP handshake regression is covered by a bounded-dial test; runtime binaries expose no process-crash test hooks.

During final verification the original VM was destroyed. The user confirmed that no disk/snapshot/backup survived and requested new synthetic data. Reconstructed Ubuntu at `100.64.68.77` from versioned host scripts, pinned CLI manifests and surviving image/source archives. Earlier endpoint, order and same-VM backup evidence above describes the retired VM. Fresh credentials were generated, separate Windows/WSL keys enrolled and the new SSH host identity pinned. No historical orders were invented or recovered from partial receipts. [RECOVERY-2026-10-20.md](RECOVERY-2026-10-20.md) is the current identity and recovery record.

The fresh host passed operator tool fixtures, native builds, isolated real payment acceptance, staging replacement/outage/restore exercises and primary activation. Two fresh browser orders verified retry-once approval and decline with stock release. A clean reboot automatically brought all five services back healthy while preserving exact orders, payments and stock; evidence is `/srv/forge/artifacts/fresh-reboot-verified.json`. Ubuntu had zero eligible normal upgrades after maintenance; ten phased packages were deferred by apt.

Added `export-backup` and `scripts/verify-offhost-backup.sh`. Export `20261020T162636Z_75e884` was copied outside OneDrive to Gateway, restored in a unique private PostgreSQL container, recredentialed and checked through the real API. All ten tables matched the canonical fingerprint. Public restore evidence is retained at `/home/lw/.cache/forge-lab/offhost-restore/check-hMhBSG27/verified.json`; generated test resources/credentials were removed. This establishes independent functional database recovery, not scheduled backup, full host/key recovery, PITR, HA or a production RPO/RTO. OpenTelemetry and measured load/backlog/latency/error visibility are the next coding slice.

## Live runtime observability: 2026-10-20

Implemented OpenTelemetry Go tracing/metrics with bounded asynchronous export and payload-free HTTP/log instrumentation. Migration 003 persists W3C traceparent atomically with outbox events and scheduled retries; AMQP transports the publication context. A relay callback measures authoritative pending work using existing read permissions. Added private collector, Prometheus, Tempo and Grafana profiles, versioned dashboards, short lab alerts and a read-only trace panel for Viewer access. [OBSERVABILITY.md](OBSERVABILITY.md) records operations, evidence and limits. The platform UI's simulated telemetry remains separate.

ARM64/AMD64 builds and full isolated SQL/broker/crash acceptance passed. The first image scan caught x/net CVE-2026-78669; upgraded to 0.60.0 and rebuilt. Live signal checks then caught the SDK endpoint path behavior; explicit signal paths and a positive protobuf-delivery regression fixed it. The final patched build passed Go unit/vet checks, native ARM64 race checks and its High/Critical scan. Both frontend type checks and all 14 frontend tests passed. Current application tag is `20261020t172157z-684e1b93347c`; full SQL acceptance before the final endpoint-only patch and patched live/restore evidence are distinguished in the runbook.

Backup-first migration retained all pre-existing business data, independently compared against a separately restored old dump. A Grafana temporary-mount YAML issue was repaired forward; preflight now validates resolved mounts before maintenance. The exporter image patch retained the full database fingerprint. Primary remains the container database; no stale native fallback or volume reset occurred.

The live experiment stopped the worker, measured two pending payments and observed freshness/backlog alerts firing and clearing. A five-attempt exhausted-retry trace contains 22 spans across all three application services. Checkout and settlement worked with the collector stopped. All four synthetic incident orders reached terminal failure/decline and restored stock exactly. The 10-user, 30-second Mac-loopback k6 profile completed 2,890 requests at 96.17 requests/second with zero failures and 5.98 ms p95, passing every gate. These figures are a scoped baseline, not maximum capacity or WAN performance.

Current seven-order database export `20261020T172751Z_c60333` was copied to Gateway and independently restored with new credentials and a working API; all ten tables matched, including twelve inbox/outbox events and three migrations. The current ARM64 application/test archive and public evidence also survive outside the VM and OneDrive. Monitoring-image scans retain eight High findings in Prometheus, four in Tempo and 61 in Grafana; the collector and final application passed High/Critical gates. No Critical findings were reported in those monitoring scans. These upstream findings, CI publication/signing, host automation, identity/TLS, centralized logs, production SLO/capacity and full host/PITR recovery remain separate work.
