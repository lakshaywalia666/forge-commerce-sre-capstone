# Lab inventory and placement

**Office return, 22 October:** SSH uses Tailscale `100.64.68.77`; the guest's
office DHCP lease is `192.168.1.106`. A planned guest reboot exposed Docker
endpoint changes affecting monitoring. A bounded host timer now reconciles the
existing private endpoints through local GitOps. See the
[incident and recovery runbook](INCIDENT-2026-10-22-TOPOLOGY.md).

**Monitoring placement, 22 October:** the bounded K3s node additionally hosts
three `forge-observe` pods and a separate 1 GiB requested Prometheus PVC: 15 pods
and four PVCs overall. Only the K3d node also joins the existing internal Docker
telemetry network; no new host port was published. The existing Grafana queries a
separate Kubernetes data source. See [placement and verified incidents](KUBERNETES-MONITORING.md).

**Add-on update, 22 October:** the same bounded K3s node now runs the reviewed
ARM64 Argo CD Core derivative and newer pinned Redis. Both passed fresh zero
High/Critical scans and live acceptance. No extra long-running service was added;
primary Compose and all three Kubernetes PVC identities were retained. Native
builds/artifacts consume additional VM disk space; root had about 15 GiB free
after the recorded build. See [maintenance/evidence](KUBERNETES-ADDONS.md).

**Kubernetes profile, late 21 October:** the Mac additionally hosts one isolated
Docker-contained K3s node, capped at 4 GiB/3 CPUs. Helm/Argo CD Core run separate
synthetic data and local Git reconciliation; primary Compose remains unchanged.
See [ownership, verification and current vendor findings](KUBERNETES.md).

**Latest placement, evening of 21 October 2026:** the Mac returned home. At the user's request it was cleanly rebooted; Tailscale stayed `100.64.68.77`, DHCP became `192.168.1.27`, all nine containers returned and the ten-table fingerprint remained unchanged. Continue using Tailscale, including file transfers. Earlier office addresses below are historical. [Private DNS/local-CA HTTPS](PRIVATE-ACCESS.md) adds a separate bounded native service; its live acceptance is recorded in that runbook.

**Current replacement VM:** the original Mac VM was destroyed; the user requested fresh synthetic data. The rebuilt Ubuntu ARM64 VM is `mac-svr`, Tailscale `100.64.68.77`, office Wi-Fi DHCP `192.168.1.108` (verified 2026-10-21), with seven CPUs, approximately 10 GiB RAM and a 60 GiB virtual disk. On 2026-10-21 the user authorized growing the root LV from 28.47 GiB to 56.95 GiB using its existing free LVM extents; `df` then reported 56 GiB usable and 33 GiB free. See [storage growth evidence](HOST-AUTOMATION.md#mac-root-storage-expansion--21-october-2026). Gateway is at home and the Mac is at the office: all cross-site SSH/file transfers use Tailscale, never the office LAN IP. Windows/WSL aliases use the new pinned host key. All five commerce services and the CLI profile were reconstructed. A transferred database copy was restored with a working API on Gateway; full host/PITR recovery remains separate. See [current recovery evidence](RECOVERY-2026-10-20.md) and the [suspend/resume network incident](INCIDENT-2026-10-21-NETWORK.md). Original IPs, native data and earlier storage observations below are historical.

**Current delivery:** private GitHub code hosting and the Gateway WSL runner are active. Git commit `62fd489` passed native AMD64/ARM64 CI and promoted through the Mac root-owned verification gate. Nine containers retain synthetic data; a separate bounded native Caddy service provides [private local-CA HTTPS](PRIVATE-ACCESS.md). See [DELIVERY.md](DELIVERY.md) for exact identities and limits.

The runtime now also has four bounded [observability services](OBSERVABILITY.md): collector, Prometheus, Tempo and Grafana. Their live dashboards/traces, controlled incidents and scoped load baseline passed. An earlier point observation showed about 419 MiB combined monitoring-container memory and 6.2 GiB free root space; the later root expansion above supersedes that storage reading. Upstream image scan findings remain documented; these are local lab services, not a production deployment.

Initial inventory: 2026-10-19. Updated 2026-10-20 after SSH access and native Linux host configuration; see [Mac server runbook](MAC-SERVER.md).

## Gateway - verified locally

| Item | Observation |
| --- | --- |
| Model | GPU Company GWTN141-4 |
| CPU | Intel Core i5-1035G1, 4 cores / 8 logical processors |
| RAM | Approximately 15.8 GiB reported by Windows |
| OS | Microsoft Windows 10 Home, build 19045 |
| Fixed drive | C: approximately 237.8 GiB total, 173.7 GiB free at inspection |
| Virtualization | Windows reports a hypervisor present; the backend and guest capabilities are not established |
| Commands found in this shell PATH | wsl.exe |

Git, Go, Node/npm, Docker, kubectl and Helm were not found by the Windows command lookup in this tool's current PATH. This alone does not prove they are absent from bundled runtimes or other locations.

Follow-up Linux inspection:

- Default distribution is Ubuntu using WSL 2; Ubuntu and docker-desktop distributions are running.
- Ubuntu reports 26.04.1 LTS, x86_64, 8 visible logical processors, approximately 7.6 GiB guest memory and 2 GiB swap.
- Direct command lookups in the Ubuntu shell found Git at `/usr/bin/git`, Docker at `/usr/bin/docker`, and kubectl at `/usr/local/bin/kubectl`; Go, Node/npm and Helm were not found in that shell's PATH.
- Follow-up version checks succeeded: Git 2.53.0, Docker CLI/Engine 29.9.1 through Docker Desktop 4.96.0, and kubectl client v1.36.1. Docker's server responded from Ubuntu; no container or Kubernetes workload was created by these checks.
- The requested Forge source directory is reachable through `/mnt/c/Users/hello/OneDrive/Desktop/LW/PROJECTS/Forge`.
- The guest filesystem advertises approximately 1 TB virtual capacity. Its underlying Windows C: drive has approximately 173.7 GiB free at inventory time; the virtual capacity is not additional physical storage.

Intended role: workstation and Linux tooling; a small additional Linux node when measurements allow. Do not assume the Windows Home machine exposes full Hyper-V management tooling. Choose a supported compatible setup during M0.

## MacBook host / verified Ubuntu VM

- Apple Silicon M1 Pro; dedicated use as a Linux VM server is permitted.
- Do not place personal data on it; use synthetic lab data.
- Host user report: 16 GB RAM and approximately 90 GB intended lab storage budget. VMware Fusion was selected and installed. Actual macOS/Fusion versions and host free SSD space remain unverified.
- VM verified by SSH: hostname `mac-svr`, Ubuntu 26.04.1 LTS, aarch64, kernel 7.0.0-38-generic, 7 visible processors, approximately 10 GiB guest RAM and 4 GiB swap. These differ from the earlier proposed settings; no VM resources were changed remotely.
- Virtual NVMe disk: 60 GiB. Root LV: 28.5 GiB (about 28 GiB in `df`), approximately 19 GiB free after baseline packages. Ubuntu VG: approximately 28.47 GiB unallocated. No filesystem/LVM resize was performed.
- Main guest interface `enp2s0`: DHCP `192.168.1.13/24`, default gateway `192.168.1.1`. Tailscale address `100.65.71.77`; MagicDNS `mac-svr.tail4b0f9e.ts.net`. Windows and WSL have verified separate SSH keys and pinned host identity.
- NTP synchronized and guest timezone `Etc/UTC`. Dedicated runtime account `forge`, operator group `forge-ops`, root-owned releases/configuration and nonsynced runtime paths are configured by the versioned bootstrap.
- Main ARM64 Linux workload host; first workload profile uses native PostgreSQL 18 and systemd. Docker Engine 29.9.1, Compose 5.6.0, Buildx 0.38.0, containerd 2.4.2, Ansible Core 2.20.1 and Make 4.4.1 are installed. ARM64 container/Compose/build smoke checks and Ansible local ping passed. Installing these tools did not migrate the native workload. K3s remains pending. Long-duration availability, host-loss recovery and physical backup independence remain unverified.
- After tooling and smoke checks, root filesystem used approximately 8.5 GiB with approximately 19 GiB free. Guest reported approximately 825 MiB used RAM and 8.8 GiB free (9+ GiB available); these are idle observations, not capacity guarantees.
- Later prerequisite setup on the same day applied 24 Ubuntu updates and installed build/Python/lint/diagnostic/encryption/recovery packages. Ten systemd-related updates remain deferred by Ubuntu's phased rollout; `apt-get --simulate --with-new-pkgs upgrade` proposes no currently eligible upgrade. Ubuntu did not require a kernel reboot. One planned clean VM reboot was then performed to reload updated libraries and test recovery; SSH/Tailscale, Docker, PostgreSQL, Forge and the existing order all recovered. Docker group access was explicitly granted to operator `lw`; the `forge` service account remains outside that group.
- The pinned CLI inventory in `infra/hosts/mac-svr/tools.lock.json` includes Go 1.27.3, Node.js 24.22.0, pnpm 11.25.0, kubectl 1.36.5, Helm 4.3.1, Argo CD CLI 3.5.5, OpenTofu 1.13.1, TFLint 0.64.0, OPA 1.21.3, Conftest 0.71.1, Trivy 0.76.0, Syft 1.55.0, Gitleaks 8.30.1, SOPS 3.13.3 and k6 2.3.0. Semgrep 1.181.0 and Checkov 3.3.29 use isolated Python environments; govulncheck uses x/vuln v1.9.0. Cosign, age, restic and pgBackRest come from Ubuntu packages. Version/startup and scoped functional checks passed; cluster/server integrations remain separate exercises.
- After tool downloads, native build/race checks and Trivy database warmup, root filesystem used approximately 14 GiB with approximately 13 GiB free. Approximately 787 MiB RAM was used and about 10 GiB remained available including reclaimable cache. The earlier free-space reading above precedes these additions. Recheck storage before enabling new runtime profiles.
- Subsequent container builds added multi-platform commerce and isolated test images. Root usage reached approximately 17 GiB with 9.9 GiB free; the VG remains unexpanded. The container API has a 256 MiB budget and PostgreSQL 512 MiB; images/caches/backups share the root disk. See [current container operations](CONTAINERS.md). Both Mac ARM64 and Gateway AMD64 ran the real isolated database suite. Earlier native workload/storage readings above are historical.

## Network decision - verified 2026-10-20

- Gateway Windows: Wi-Fi DHCP `192.168.1.7/24`, gateway/DNS `192.168.1.1`, Tailscale `100.86.227.25`.
- Gateway Ubuntu WSL2: NAT `172.18.34.219/20`, Windows NAT gateway `172.18.32.1`, Tailscale `100.79.123.107`. WSL is not a separately bridged LAN host.
- Requested LAN addresses `.18` for Windows/forwarded WSL services and `.19` for the Mac VM were checked by ping/neighbor discovery but router DHCP reservations/range could not be verified. Lack of a ping reply does not establish that an address is free.
- User subsequently chose Tailscale and abandoned LAN static-IP changes. Netplan, Windows adapter configuration and router settings were left unchanged. No WSL portproxy was created.
- Current application/database listeners are Ubuntu loopback only. SSH over Tailscale carries a local browser forward; no public router ports or cloud accounts are needed.
- DHCP later changed Mac to `192.168.1.14` and Gateway Windows to `192.168.1.2`; Tailscale rediscovered the direct path. No static address was applied. The container API publishes only Mac loopback 8081, while container PostgreSQL has no host port and joins only its internal backend. Retained native PostgreSQL still listens on loopback as the pre-cutover archive.

## Dell - user-reported

- Intel i5 11th generation, 8 GB RAM, 256 GB SSD, 1 TB HDD, 4 GB graphics card, Windows 10 Pro.
- Exact CPU, free drive space, virtualization capability and network connectivity remain to be verified.
- Intended role: independent backup archives, load generation and selected recovery workloads. Active database/etcd storage should use appropriate SSD capacity. The GPU is not required for the core capstone.

## Placement decisions to complete in M0

1. Confirm all machines can communicate through a validated VM network; document Wi-Fi/Ethernet and available isolation mechanisms.
2. Select supported Linux images and compatible free VM tooling; do not replace an existing OS as a planning step.
3. Reserve resources for the host OS, one current profile, load generation and recovery. Measure before committing VM allocations.
4. Assign stable node names and addresses; document private DNS, PKI trust and allowed ports.
5. Keep source in the requested Forge directory. Choose nonsynced runtime paths for VM disks, active databases, keys and telemetry.
6. Put backup copies on an independent physical machine and verify restore/key access. A second directory or partition on one machine is not an independent host backup.
7. Record shared router/power failure domains and which host-loss demonstrations the actual placement can support.

The plan is locally complete without AWS/Azure/GCP. Any future cloud exercise needs fresh plan/expiry, service and cost checks.
