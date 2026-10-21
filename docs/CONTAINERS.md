# Commerce container operations

**Current host:** rebuilt fresh at Tailscale `100.64.68.77` after the original VM was destroyed. The user explicitly chose new synthetic data. See [rebuild and independent restore evidence](RECOVERY-2026-10-20.md); older migration/reboot artifacts below refer to the previous VM.

The current profile includes a RabbitMQ broker plus relay/worker and durable fake payments; follow [PAYMENTS.md](PAYMENTS.md) for those additions and their recovery evidence. The initial container migration evidence below is retained as history. Backups now quiesce all three application processes and compare ten tables, including ledger/inbox/outbox. The broker uses a second external volume, `forge-runtime-rabbitdata`, and is not published to the host.

Implemented 2026-10-20. This profile packages the real Forge Supply storefront, Go API and PostgreSQL. The separate Forge platform dashboard remains simulated. Source is in `C:\Users\hello\OneDrive\Desktop\LW\PROJECTS\Forge`; image archives, credentials, database files and evidence stay outside OneDrive.

## Architecture and budgets

```mermaid
flowchart LR
  Browser[Gateway browser :8081] --> SSH[SSH over Tailscale]
  SSH --> Loopback[Mac 127.0.0.1:8081]
  Loopback --> API[Non-root Go API + static storefront]
  API -->|Restricted forge_app role| DB[PostgreSQL 18 / internal backend]
  DB --> Volume[External named volume: forge-runtime-pgdata]
  Migration[One-shot migration job] -->|Owner credential / never mounted in API| DB
```

The API also joins a normal frontend bridge so Docker can publish its loopback port. PostgreSQL joins only the internal backend and has no host port. This is network separation, not application identity or a tenant boundary. The API's frontend bridge can provide outbound access; no egress-denial claim is made. Gateway's independent development database is unchanged.

| Component | Limits and execution |
| --- | --- |
| API | UID/GID 10001, 256 MiB RAM, 1.5 CPUs, 128 PIDs, read-only root, all capabilities dropped, no-new-privileges |
| Database | 512 MiB RAM, 1 CPU, 200 PIDs, 40 connections, read-only root with explicit writable volume/tmpfs; entrypoint retains only its required initialization capabilities |
| Migration | Non-root one-shot job, 128 MiB, 0.5 CPU, owner URL and application password mounted only here |
| Integration job | Separate test image, 256 MiB, 1.5 CPUs, private network; creates and removes its uniquely named test database |

These are learning budgets, not measured production capacity. Both long-running containers use `restart: unless-stopped`. An unhealthy status alone does not restart a Docker container; process exits invoke the restart policy. A deliberately stopped container remains stopped until an operator starts it.

## Build inputs and images

`Dockerfile` builds the static storefront and cross-compiles Go on the native builder. Pinned Node/Go/PostgreSQL manifest digests support Linux ARM64 and AMD64. The final scratch image contains three Go executables, CA certificates and static files; no shell, package manager or test executable. The `integration-test` target adds the compiled database suite and its runner. Runtime and test images are separate artifacts.

The deny-by-default `.dockerignore` admits only required build inputs. `scripts/pack-container-source.py` creates a curated source archive and SHA-256 manifest in `%USERPROFILE%\.cache\forge-lab\container-builds`. Its identifier hashes source files; it is **not** a Git commit or signed provenance claim. The archive includes Compose/operations sources for inspection even though those are excluded from Docker's build context.

From the project on Gateway, using Python on PATH or the bundled runtime:

```powershell
python scripts/pack-container-source.py
# Read the printed archive/id; upload that exact archive.
scp '<archive-path>' forge-mac:/srv/forge/workspaces/container-builds/
```

On the Mac, verify the printed archive SHA-256, extract into a new operator-owned directory, then run there with a new source tag:

```sh
docker buildx build --platform linux/arm64,linux/amd64 --target final \
  --load --tag forge-commerce:<source-tag> .
docker buildx build --platform linux/arm64,linux/amd64 --target integration-test \
  --load --tag forge-commerce-tests:<source-tag> .
trivy image --severity HIGH,CRITICAL --exit-code 1 forge-commerce:<source-tag>
syft forge-commerce:<source-tag> -o cyclonedx-json > /srv/forge/artifacts/container-images/sbom.json
```

This lab's Docker 29 containerd image store supports loading multiple platforms. A host with an older/classic store needs an appropriate image store or registry workflow. These artifacts are currently local; GitHub Actions, registry publication, signatures and attestations have not been implemented.

Native acceptance on a second Docker host uses the same image archive (`docker image save` / transfer / checksum / `docker image load`) and no published host ports:

```sh
bash scripts/test-container-native.sh forge-commerce:<source-tag> forge-commerce-tests:<source-tag>
```

It creates fresh uniquely named containers/network/volume and private generated credentials; cleanup removes only those resources. Public acceptance output stays in `~/.cache/forge-lab/container-tests/run-*/acceptance.txt`. Waiting for PostgreSQL's TCP listener avoids accepting the entrypoint's temporary socket-only initialization server too early.

## Server configuration and first migration

Root-owned helper: `/opt/forge/bin/container-stack`, sourced from `deploy/containers/stack.py`. Configuration is under `/etc/forge/containers`: metadata/Compose are root-owned and readable by `forge-ops`; credential files are 0400. Docker administrators can access these files/data through the daemon and are trusted operators.

Application and migration commands accept either their existing environment value or a `*_FILE` path, reject ambiguous or empty input, and redact configuration errors. The API receives only `app_url`; it never receives owner credentials or the Docker socket. Local Compose secrets are bind-mounted files, not an encrypted vault. Their numeric host ownership is set explicitly for UID 10001; local Compose UID/GID remapping is not assumed. Do not print files or dump process environments for troubleshooting.

For a **new dedicated Mac profile only**, stage the inspected helper and Compose under `/srv/forge/workspaces`, install the helper root-owned/executable, then:

```sh
sudo /opt/forge/bin/container-stack setup forge-commerce:<source-tag> forge-commerce-tests:<source-tag> /srv/forge/workspaces/<source-directory>/deploy/containers/compose.yaml
sudo /opt/forge/bin/container-stack up
sudo /opt/forge/bin/container-stack verify
sudo /opt/forge/bin/container-stack exercise
sudo /opt/forge/bin/container-stack cutover
```

**Do not run setup again on the current server.** It refuses existing configuration or an orphaned retained volume. Staging binds loopback 18081; the native service continues on 8081 until cutover. `select-images APP TEST` changes images only while staging. Configuration resolves image references to immutable local image IDs; tags alone do not select a running release afterward.

The staging exercise checks concurrent transactions and permissions, exact retry behavior across API replacement, real dependency outage and recovery in the same API process, PostgreSQL replacement retaining its volume, and a dump/restore into a separate database. It consumes one synthetic staging stock unit. It refuses to inject faults after promotion.

Cutover stops both APIs, saves a native custom-format dump, replaces only the explicitly owned **staging** database, restores native data, reapplies migrations/grants, and compares canonical fingerprints of all six business/migration tables. Staging must become ready before the helper records the container database as primary, disables the retired native API and publishes loopback 8081. There is a brief maintenance outage.

The native database and old executable release remain as a pre-cutover archive. Once containers can accept new writes, restarting the native API would expose stale data. The helper never automatically falls back after promotion; repair the container profile or explicitly reconcile/restore current data. Native deploy/incident entry points refuse this retired path, and the general verifier/backup command dispatches to the container profile. There is not yet a general production image-upgrade/rollback command.

## Daily operations

```powershell
.\scripts\mac.cmd status
.\scripts\mac.cmd tunnel
# Keep the tunnel running; open http://127.0.0.1:8081
```

On the Mac:

```sh
/opt/forge/bin/container-stack status
sudo /opt/forge/bin/verify
sudo /opt/forge/bin/container-stack up
docker logs --tail 60 forge-runtime-api-1
docker logs --tail 60 forge-runtime-db-1
docker stats --no-stream forge-runtime-api-1 forge-runtime-db-1
curl -fsS http://127.0.0.1:8081/readyz
df -h /
docker system df
sudo /opt/forge/bin/backup-restore
```

`up` reapplies safe migrations and starts the selected profile without clearing data. PostgreSQL health includes TCP readiness; application `/healthz` reports process liveness, `/readyz` checks the database/schema. Readiness reports 503 during dependency failure while the live API can remain running. Bounded Docker logs use the daemon's local log driver.

The external volume `forge-runtime-pgdata` is mounted at `/var/lib/postgresql`, as required by this PostgreSQL 18 image layout. It survives container replacement and normal Compose removal. External status is not a backup and does not protect against explicit volume deletion, disk failure or privileged access. Never use global volume pruning as a repair step.

The backup command briefly pauses the API, dumps current container data under root-only `/var/backups/forge/containers`, resumes the API, restores into a new temporary database and compares all six tables before removing only that test database. Retained `.verified.json` reports record same-host verification. Backups have no automatic schedule/retention yet; independent copies, credential/host recovery, PITR and measured RTO/RPO remain pending.

## Delivered evidence and remaining work

Selected patched tag: `20261020t085225z-53bac1a5e2bd`; local multi-platform image ID `sha256:e45b2ee9273a8c4a03124254df2edff7eabe5cda2e99dbce9e8b8189597f4710`. Source snapshot and security reports are under `/srv/forge/workspaces/container-builds` and `/srv/forge/artifacts/container-images`.

The initial image scan caught two High-severity `golang.org/x/text` findings. Updating to 0.41.0 resolved the reported findings; `x/sync` moved to its required 0.22.0. Patched ARM64 and AMD64 Trivy HIGH/CRITICAL scans passed with zero reported findings, and each has a CycloneDX SBOM. Gitleaks found no leaks in the curated source snapshot. These are feed/version-specific automated checks, not a security audit. Primary advisories: [GO-2026-6629](https://pkg.go.dev/vuln/GO-2026-6629), [GO-2026-5970](https://pkg.go.dev/vuln/GO-2026-5970).

Both physical CPU targets ran the real isolated PostgreSQL suite: 32 buyers for one stock unit gave one winner, and 32 retries gave one creation with 31 replays. Permission/migration drift, rollback, price immutability, seed rerun and HTTP validation cases passed. Mac staging incident evidence is `/srv/forge/artifacts/container-exercise-20261020T090016Z.json`; Gateway native evidence is `/home/lw/.cache/forge-lab/container-tests/run-MPP1ATYt/acceptance.txt`. The existing Gateway development launcher encountered Docker Desktop's 55432 host-forwarding error during this slice; its database/credentials were retained. The private-network acceptance suite above passed independently.

Cutover completed with matching canonical data fingerprints: `/srv/forge/artifacts/container-cutover-20261020T090129Z.json`. A fresh primary-container archive `/var/backups/forge/containers/20261020T090141Z_b796b5.dump` then passed separate-database restore verification. The retired native API is inactive/disabled; the existing browser order `d72b0c3c-a0b3-4a9a-a4b2-12563b47fb3f` retained its exact notebook line, reserved status, 49900-paise total and timestamp. At idle, Docker reported about 3.7 MiB API and 47.6 MiB database memory usage; these are point observations, not load results.

A clean Ubuntu VM reboot then proved automatic Docker/container startup. Boot ID changed from `882cc156-aab9-4c23-9139-24d6da824a79` to `fed2c333-09a4-415d-9f67-1bdf813050eb`, with a new API instance, both containers healthy and zero failed systemd units. The exact existing order survived, and the browser loaded it again through a recreated SSH tunnel. Evidence: `/srv/forge/artifacts/container-reboot-before.json` and `container-reboot-after.json`. General verification passed again after boot. This is same-VM clean reboot recovery, not independent-host disaster recovery or sudden power-loss testing.

The transactional outbox, RabbitMQ worker and idempotent fake-payment slice is documented in [PAYMENTS.md](PAYMENTS.md). [OBSERVABILITY.md](OBSERVABILITY.md) adds four monitoring services, live metrics/traces, alerts and a scoped load baseline; its upstream-image findings remain open. Next work is CI artifact trust and security remediation. Ansible host recreation, direct HTTPS/identity, Kubernetes/GitOps and full host/PITR recovery are later milestones. These slices alone do not complete M0, M1, M2 or M4.

References: [Compose secrets](https://docs.docker.com/compose/how-tos/use-secrets/), [multi-platform builds](https://docs.docker.com/build/building/multi-platform/), [Compose networking](https://docs.docker.com/compose/how-tos/networking/), [official PostgreSQL image](https://hub.docker.com/_/postgres).
