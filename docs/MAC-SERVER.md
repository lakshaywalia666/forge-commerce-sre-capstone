# Mac server: host setup and native deployment history

**Replacement VM:** the original server was destroyed; the user requested a fresh data set. Current Tailscale endpoint is `100.64.68.77`, and `ssh forge-mac` has been rebound in Windows/WSL. Follow [fresh rebuild and Gateway restore evidence](RECOVERY-2026-10-20.md). Earlier IPs, native releases, orders and backup paths below describe the destroyed VM.

**Current runtime:** follow [CONTAINERS.md](CONTAINERS.md) for the commerce container profile. The access/tunnel and host prerequisite instructions here still apply. Native deployment, logs and incident commands below document the earlier systemd profile. After cutover its API is disabled and its database is a retained pre-cutover archive. `verify` and `backup-restore` route to the primary container profile; native `deploy` and `exercise` refuse to revive the retired path.

**Host automation and storage update, 2026-10-21:** the [Ansible baseline and clean-VM recovery profile](HOST-AUTOMATION.md) versions the current host configuration separately from the historical Bash bootstrap. At the user's request, the existing root LV was grown online from 28.47 to 56.95 GiB after a verified off-host database copy; root free space increased from 6.1 to 33 GiB. The 60 GiB virtual disk was not changed. Earlier unallocated-LVM/storage readings below are historical.

The selected workflow is Gateway development and tests -> ARM64 build -> SSH upload over Tailscale -> root-owned release -> systemd service -> health, order/retry, restart and restore checks. The application is synthetic commerce: three catalogue products, real PostgreSQL inventory/orders and fake goods. No personal data or payments belong here.

## Access and packet path

**Office return, 22 October 2026:** the guest was rebooted over Tailscale and its
LAN lease became `192.168.1.106`; Tailscale remains `100.64.68.77`. The full guest
reboot exposed stale private Docker monitoring endpoints. Follow the
[diagnosis and automatic recovery runbook](INCIDENT-2026-10-22-TOPOLOGY.md).
Earlier placement paragraphs below are historical.

**Home return, 21 October 2026:** the user moved the Mac home and requested a clean reboot. Its new DHCP address is `192.168.1.27`; Tailscale remains `100.64.68.77`. A new boot ID, all nine running containers, API/Grafana readiness and the unchanged ten-table fingerprint were verified. The new [private CA/HTTPS profile](PRIVATE-ACCESS.md) has passed its client/restart/convergence acceptance; the SSH forward below remains available. The following office placement paragraph describes the earlier session.

Current placement, verified 2026-10-21: Gateway is at home; `mac-svr` is on office Wi-Fi. The office-only LAN address `192.168.1.108` is inventory information, not the Gateway connection target. Use Tailscale `100.64.68.77` through `forge-mac` for SSH, SCP and browser tunnels. An observed DERP relay path works across these networks; do not assume a direct LAN path or configure router forwarding.

```mermaid
flowchart LR
  Browser[Gateway browser: 127.0.0.1:8081] --> Tunnel[Windows OpenSSH local forward]
  Tunnel -->|Encrypted SSH over Tailscale| Server[Office mac-svr: 100.64.68.77:22]
  Server --> App[Ubuntu loopback:8081 / commerce container]
  App --> UI[Versioned static storefront]
  App -->|Restricted forge_app role| PG[Private Docker backend / PostgreSQL 18]
```

Open a PowerShell terminal in the project and leave this command running:

```powershell
.\scripts\mac.cmd tunnel
```

Then open <http://127.0.0.1:8081>. This is the Mac's built storefront and API, not Gateway's development database. The tunnel must keep local port 8081 to match the API's current exact browser-origin allowlist. If that port is occupied, stop the local commerce/storefront launcher first. The launcher refuses a failed forward; it never terminates unrelated processes. Tailscale must be connected and the Ubuntu VM running. Ctrl+C closes the tunnel; the server workload stays up.

Windows and WSL each have their own Ed25519 identity outside the repository. `ssh forge-mac` uses a dedicated SSH include and the pinned server host key. Keys were tested separately from both environments. No private keys or passwords belong in source. The service uses ordinary OpenSSH over Tailscale, not Tailscale SSH. No LAN static address, router forwarding, WSL forwarding or public listener is required.

Tailscale normally retains the node's address while it remains registered; deleting/re-enrolling the node or an administrative change can change its identity/address. Account/key expiry can still interrupt access. See [Tailscale address documentation](https://tailscale.com/docs/concepts/ip-and-dns-addresses).

## Locations and ownership

| Path | Purpose / owner |
| --- | --- |
| `/srv/forge/workspaces`, `incoming`, `artifacts`, `runbooks` | Operator workspace and uploads; `lw:forge-ops`, setgid 2750 |
| `/srv/forge/releases/<id>` | Installed, checksum-checked release; root-owned, readable/executable by service |
| `/srv/forge/current` | Atomically selected release symlink |
| `/etc/forge/env/commerce-database-url` | Root-only 0600 credential source; directory 0700 |
| `/var/lib/forge/app`, `/var/cache/forge` | Service-owned runtime locations, outside synced source |
| `/var/lib/postgresql/18/main` | PostgreSQL-managed native data; owned by `postgres` |
| `/etc/postgresql/18/main` | PostgreSQL configuration and host authentication rules |
| `/var/log/forge/app` | Reserved file-log location; current API uses the systemd journal |
| `/var/log/postgresql` | Distribution-managed PostgreSQL logs |
| `/var/backups/forge` | Root-only local dump/config archive staging; same-disk failure domain |
| `/opt/forge/bin` | Root-owned deployment, verification and restore tools |

Do not move a running PostgreSQL data directory, recursively change its permissions, or use 777 as a fix. Source remains in `C:\Users\hello\OneDrive\Desktop\LW\PROJECTS\Forge`. Build artifacts remain in `%USERPROFILE%\.cache\forge-lab\releases`. Server credentials are generated on the server. Gateway's preexisting Docker database remains a separate environment and is not migrated by this deployment.

## Bootstrap and release

The inspected source lives in `infra/hosts/mac-svr`. Bootstrap requires Ubuntu ARM64 with hostname `mac-svr` and operator `lw`. It creates explicit directories/accounts, bounds journal retention, validates the SSH drop-in before reload, installs diagnostics and Ubuntu PostgreSQL 18, and installs the Forge unit/tools. It preserves LAN settings, Tailscale settings, disk/LVM layout and the operator's password. The base bootstrap does not install Docker or Kubernetes; Docker is a separate, user-requested tool profile below. Reruns retain database state and credentials; base apt packages receive the currently available Ubuntu security fixes rather than pretending that apt versions are permanently locked.

Upload the bootstrap files, then run them with normal interactive sudo:

```powershell
ssh forge-mac 'mkdir -p ~/.cache/forge-bootstrap; chmod 700 ~/.cache/forge-bootstrap'
scp infra/hosts/mac-svr/* forge-mac:.cache/forge-bootstrap/
ssh -t forge-mac 'sudo bash /home/lw/.cache/forge-bootstrap/bootstrap.sh'
```

Check source and build a new release:

```powershell
pnpm check
pnpm -r test
go test ./...
go vet ./...
pnpm build:mac
```

The existing Windows wrappers locate bundled Node/Go; an interactive shell may need those tools on PATH. The release builder locates the per-user Go toolchain itself. It builds the Vite storefront and two Go executables with `GOOS=linux GOARCH=arm64 CGO_ENABLED=0`, plus a SHA-256 manifest, outside source. Checksum integrity over authenticated SSH is implemented; signatures, SBOM, provenance and CI are later M4 work. Draft artifacts are retained for diagnosis and need manual retention management as the lab grows.

Use the actual identifier printed by the builder:

```powershell
scp -r 'C:\Users\hello\.cache\forge-lab\releases\<release-id>' forge-mac:/srv/forge/incoming/
ssh -t forge-mac 'sudo /opt/forge/bin/deploy <release-id>'
```

Deployment serializes with a lock, copies the upload into root ownership before checking its exact file set/architecture/checksums, refuses links/special files, configures/migrates/seeds without resetting stock, promotes the symlink and checks readiness. On a readiness failure it restores the previous executable when available. Migrations are forward-only: an executable rollback does **not** roll back the database. Compatibility and migration rehearsal are required before future destructive/schema changes. This is a restart deployment with a brief outage, not rolling or zero-downtime deployment. A failure before a switch leaves the current application in place, but a successful migration may already have changed the database.

PostgreSQL's local peer-authenticated `postgres` account is used only by privileged maintenance tools. The application has no database-owner connection/password, receives only the restricted `forge_app` URL through a [systemd credential](https://www.freedesktop.org/software/systemd/man/latest/systemd.exec.html), and runs as the `forge` account with a read-only filesystem view, no Linux capabilities and a 256 MiB memory ceiling. That initial ceiling is a lab budget, not a load-tested capacity claim. The distribution PostgreSQL cluster retains its own defaults; the app ceiling does not limit PostgreSQL's memory.

## Inspect and troubleshoot

```sh
ssh forge-mac
sudo /opt/forge/bin/verify
systemctl status forge-commerce postgresql@18-main --no-pager
sudo journalctl -u forge-commerce -n 60 --no-pager
sudo journalctl -u postgresql@18-main -n 60 --no-pager
ss -lnt
curl -fsS http://127.0.0.1:8081/healthz
curl -fsS http://127.0.0.1:8081/readyz
df -h /
free -h
```

`/healthz` checks the process; `/readyz` checks PostgreSQL/schema. Readiness must fail during a database outage even if the process stays alive. Startup refuses an unavailable database; systemd retries with a rate limit. After correcting a prolonged startup failure, use `sudo systemctl reset-failed forge-commerce` followed by `sudo systemctl start forge-commerce`. Do not print credential files, dump process environments or put passwords into command arguments when collecting evidence.

The guest currently has a 60 GiB disk, a 28.5 GiB root logical volume and approximately 28.47 GiB unallocated in the Ubuntu volume group. Leave expansion for a measured storage exercise; the host disk and virtual-disk limits still apply. No repartitioning or root expansion was performed.

## First backup/restore check

```sh
sudo /opt/forge/bin/backup-restore
sudo /opt/forge/bin/verify
```

This briefly stops the API so a business-table fingerprint and dump refer to the same quiescent state, takes a PostgreSQL custom-format dump, restarts the API, restores into a uniquely named temporary database and compares all six business/migration tables. It removes only that temporary database and retains the root-only archive plus JSON success report. It restarts a previously active API in cleanup even after failure. Allow a brief interruption; do not run during a load test. See [PostgreSQL dump/restore documentation](https://www.postgresql.org/docs/18/backup-dump.html).

This proves a same-host logical restore, including the synthetic order/retry state. It does not prove off-host disaster recovery, credential/role/host recovery, PITR, sudden power loss or a backup schedule. No automatic deletion/retention is configured for dumps yet; monitor disk space. The independent Dell backup exercise remains pending.

## Scoped acceptance incident

```sh
sudo /opt/forge/bin/exercise
```

This deliberately consumes one unit of synthetic stock, restarts the API, stops/starts only the dedicated native PostgreSQL cluster, verifies liveness/readiness/retry recovery and performs the dump/restore check. It refuses a cluster containing databases other than `forge_commerce` and `postgres`, and restarts PostgreSQL in cleanup. It records synthetic evidence under `/srv/forge/artifacts`. Do not run it during another exercise or against shared workloads. A successful run is still not a VM reboot or host-loss test.

## Docker and operator tools

The separate `install-docker.sh` follows [Docker's Ubuntu apt installation](https://docs.docker.com/engine/install/ubuntu/) for supported Ubuntu 26.04 ARM64. It uses the official signed stable repository, selects exact package versions and records them in `/etc/forge/docker-packages.txt`. Reruns reuse those versions; review that file and available security updates before a deliberate upgrade. It refuses conflicting existing distro engines rather than uninstalling their workloads. No downloaded installation script is piped into a shell.

```powershell
scp infra/hosts/mac-svr/install-docker.sh infra/hosts/mac-svr/verify-docker.sh forge-mac:.cache/forge-bootstrap/
ssh -t forge-mac 'sudo bash /home/lw/.cache/forge-bootstrap/install-docker.sh'
ssh -t forge-mac 'sudo bash /home/lw/.cache/forge-bootstrap/verify-docker.sh'
```

Installed tool profile: Docker Engine/CLI, containerd, Compose plugin, Buildx plugin, Ansible Core and Make. Git, curl, jq, rsync, shellcheck, dig, lsof, tree and ACL tools are available from the host baseline. Ansible is installed for the next host-automation stage; the current bootstrap is Bash/Python, not yet an Ansible playbook. Gateway remains the primary workstation; the later prerequisite profile below also installs native Go/Node and build tools on the VM. Kubernetes and monitoring services are introduced as separate runtime profiles.

On 2026-10-20 the user explicitly requested Docker access for `lw`; maintenance added that operator to the root-equivalent `docker` group. Reconnect SSH once to refresh group membership, then `docker ps`, `docker compose` and `docker buildx` work without `sudo`. The `forge` application account remains outside that group. Normal sudo still uses its existing password policy; no passwordless sudoers entry was created. See [Docker's group-access documentation](https://docs.docker.com/engine/install/linux-postinstall/).

The daemon exposes its Unix socket only, uses bounded `local` container logs (10 MiB x 3 per container), and keeps its state in distribution defaults under `/var/lib/docker` and `/var/lib/containerd`. These paths share the root filesystem budget; use `docker system df` and `df -h /` before large image builds. Image/build-cache retention is manual; avoid global volume deletion when troubleshooting.

The smoke script runs a small ARM64 hello-world container, resolves its digest for a one-shot isolated Compose job, builds a scratch image through Buildx and checks that the native commerce API remains ready. It exposes no ports and mounts no application/database volumes. Test containers are removed by its scoped cleanup; the two small test images/build cache remain inspectable. Future published lab ports must bind explicitly to loopback until the identity/network stage; Docker's port publishing needs its own firewall analysis.

At this installation stage the storefront/API/PostgreSQL remained native systemd services. The subsequent [container migration](CONTAINERS.md) is a separate measured M2 slice with its own recovery checks and data-authority rules.

## Ubuntu maintenance and project CLI installation

`maintain.sh` applies normal Ubuntu package updates without changing the Ubuntu release, removing packages/old kernels, altering networking or rebooting automatically. It first saves root-only host configuration/package inventories under `/var/backups/forge/maintenance` and performs a verified logical database backup. It installs build, Python isolation, lint, diagnostics, encryption and recovery prerequisites, grants the explicitly requested Docker membership to `lw`, then checks the live service. Ubuntu's phased updates retain the distribution's normal rollout policy. Inspect `/var/run/reboot-required` before a planned reboot. Configuration/dump archives are not a full-machine rollback or an independent physical backup.

`resolve-tools.py` resolves official ARM64 release metadata. `tools.lock.json` records the selected versions, URLs and SHA-256 values. Regenerate it only when intentionally reviewing upgrades. The installer checks each downloaded archive/binary before unpacking, uses safe archive extraction, installs into root-owned `/opt/forge/tools/<tool>/<version>` directories and exposes commands through `/usr/local/bin`. An existing unmanaged command is not overwritten. Downloads/build caches remain in root-only `/var/cache/forge-tools` outside source.

The CLI profile covers Go, Node.js LTS, pnpm, kubectl, Helm, Argo CD CLI, OpenTofu, TFLint, OPA, Conftest, Trivy, Syft, Gitleaks, Cosign, Semgrep, Checkov, govulncheck, SOPS/age, k6, restic and pgBackRest, plus Ansible and baseline Linux diagnostics. Python scanners use separate virtual environments, with resolved package lists retained alongside them. Their top-level versions are pinned; transitive packages follow PyPI's resolver and are recorded after installation. Go audit tooling uses an explicit module version and Go's checksum-database verification. This initial setup does not claim independent release-signature verification or a hermetic dependency mirror.

The operator can repeat the CLI checks with `python3 ~/.cache/forge-bootstrap/verify-project-tools.py` (or `/opt/forge/bin/verify-project-tools` once installed). They check native command startup, local policy allow/deny cases, seeded code/secret/container-policy findings, SBOM generation, ephemeral-key encryption/decryption, IaC validation, client-only Kubernetes/Helm operations and three read-only application health requests. No live cluster/cloud is required. The Trivy vulnerability database was also downloaded for `lw`, and a local hello-world image scan completed; feed freshness still needs checking for future scans.

Native build verification used a synthetic source snapshot under `/srv/forge/workspaces/prerequisite-check`. `go test -race ./...`, `go vet ./...`, frozen pnpm dependency installation, frontend type checks, all 12 frontend tests and both application production builds passed on Linux ARM64. PostgreSQL integration tests were not enabled by that Go command; the earlier native operational DB exercise and Gateway integration evidence remain separate. This workspace is a verification copy; the primary source remains the requested Windows Forge directory.

After maintenance, one planned VM reboot reloaded updated libraries and verified startup recovery. SSH is socket-activated (`ssh.socket` enabled), so `ssh.service` being disabled alone is not a failed boot configuration. Tailscale, Docker/containerd, PostgreSQL and Forge returned automatically; the existing browser order retained its exact ID, status and total. Both Windows and WSL reconnected with their pinned keys and used Docker without sudo. The local browser forward was recreated after the reboot. This is a clean same-VM restart result, not sudden power-loss or independent-host recovery.

```powershell
scp infra/hosts/mac-svr/maintain.sh infra/hosts/mac-svr/install-project-tools.py infra/hosts/mac-svr/tools.lock.json forge-mac:.cache/forge-bootstrap/
ssh -t forge-mac 'sudo bash /home/lw/.cache/forge-bootstrap/maintain.sh'
ssh -t forge-mac 'sudo python3 /home/lw/.cache/forge-bootstrap/install-project-tools.py /home/lw/.cache/forge-bootstrap/tools.lock.json'
```

Kubernetes/Argo CD cluster services, OIDC/secrets servers, queues/cache, registry, telemetry, runtime detection and specialist rotations remain separate runtime profiles. CLI availability does not mean a cluster is running or its version compatibility has been exercised. kubectl is pinned to the 1.36 client line; check supported version skew when selecting K3s. Helm 4 chart/workflow compatibility must be validated as charts are introduced. No kubeconfig, cloud credential, certificate authority, encryption recovery key or identity provider is invented by tool installation.

## Learning order from here

1. Follow the packet path and identify processes/users, current release, socket listeners, logs and PostgreSQL files.
2. Place one synthetic order, retry its key and inspect the same persistent result.
3. Rehearse a scoped service/dependency failure and recovery; explain liveness versus readiness using evidence.
4. Verify a backup restore and then rehearse a planned VM reboot when the operator is ready.
5. Follow the current container runbook, then add fake-payment outbox/worker, instrumentation, measured load and host automation. CI artifact trust, Kubernetes/GitOps, identity, runtime security and off-host recovery follow the dependency-ordered roadmap.

The platform dashboard is still simulated. This deployment serves the real **Forge Supply** application; it does not turn demo inventory into enrolled infrastructure. HTTP is carried inside the encrypted SSH/Tailscale path for this private lab. App authentication, direct browser HTTPS and multi-user exposure remain later work.
