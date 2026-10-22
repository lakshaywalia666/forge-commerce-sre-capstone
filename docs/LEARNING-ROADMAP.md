# Forge learning roadmap

Kubernetes monitoring, 22 October 2026: a separate Prometheus/KSM/OTel profile
feeds a real Grafana dashboard and Kubernetes-labelled Tempo traces. Controlled
worker and collector outages, idempotent payment recovery, scoped access and
Prometheus PVC persistence passed. See [the monitoring runbook](KUBERNETES-MONITORING.md).
Team environments, signature admission and progressive delivery remain separate
M5 work; the capstone is not complete.

Kubernetes security update, 22 October 2026: the locked Argo CD Core derivative
and newer Redis passed zero High/Critical ARM64 scans and live drift-repair/data
preservation acceptance. Repeat builds matched reviewed output digests; OCI
tampering controls and a chart-only publication boundary were added. K3s node
findings remain open; Kubernetes telemetry is now recorded above. See the
[add-on maintenance runbook](KUBERNETES-ADDONS.md).

Kubernetes progress, late 21 October 2026: an isolated ARM64 K3s/containerd profile
now runs the real workload through Helm and Argo CD Core with a local Git source.
Live permission, admission, network, commerce, drift/rollout, new-commit delivery,
PVC recovery and corrected whole-node recovery checks passed. Full native CI for
`72a4a6b` also passed. Vendor-image findings remain open.
See [the Kubernetes runbook](KUBERNETES.md).
This is a substantive M5 slice, not full M5 or capstone completion.

Private access update, evening of 21 October 2026: [MagicDNS/local-CA HTTPS](PRIVATE-ACCESS.md) now serves Forge Supply and Grafana. Windows/WSL TLS, origin/route rejection, repeat convergence and proxy restart checks passed, with a final zero-change Ansible check. Signed `62fd489` passed full native CI and promoted after correcting the stale Grafana budget verifier. One proxy advisory remains documented. Full CA recovery/rotation, observed renewal and multi-user identity remain separate; earlier pending-HTTPS statements below are historical. Kubernetes/GitOps is the next substantive runtime profile.

Status: implementation underway. No full infrastructure milestone has been completed. Local application slices delivered on 2026-10-20 include the platform demo, real PostgreSQL order/inventory API and [Forge Supply storefront](STOREFRONT.md). Each full milestone still requires its working result, failure/recovery demonstration and evidence, including the Linux/deployment/restore checks below. Later specialist exercises run in resource profiles rather than all at once.

Host automation progress on 2026-10-21: the [guarded Ansible baseline and disposable QEMU/cloud-init profile](HOST-AUTOMATION.md) now provision Ubuntu 26.04, pinned Docker, explicit accounts/permissions and controller helpers. A real fresh AMD64 VM passed first provisioning, zero-change repeat convergence, wrong-host rejection, permission drift detection/repair and recovery of all ten database tables with a working API and new credentials. The current ARM64 Mac's final Ansible dry run reports 34 successful tasks, zero changes and zero failures. Its existing free LVM extents were safely assigned to root, increasing usable filesystem capacity to 56 GiB with 33 GiB free at verification; all business-table fingerprints matched. Full ARM64 host/key recreation, Tailscale enrollment automation, broader tool coverage, HTTPS and remaining M2 requirements are still separate work. Earlier dated progress below records the state at those times.

Linux progress on 2026-10-20: host bootstrap, native deployment and clean VM reboot recovery passed, followed by [multi-platform application containers](CONTAINERS.md) and [durable fake payments](PAYMENTS.md). ARM64/AMD64 tests cover real PostgreSQL/RabbitMQ, duplicates, three process-crash windows, broker/worker outages and timed retry/refund outcomes. Images use non-root/read-only runtime, mounted credentials, limits and private networking. Final application scans for both platforms and the pinned broker passed the High/Critical gate; application SBOMs were generated. Native Go race/unit checks and all 14 frontend tests passed. Ansible recreation, direct HTTPS, CI publication/signing and independent recovery remain pending. This does not mark full M0/M1/M2/M4 complete.

Later that day the original VM was destroyed. [Fresh reconstruction](RECOVERY-2026-10-20.md) restored the five-service runtime and CLI profile at `100.64.68.77` with the user's requested new data set. A current PostgreSQL backup was copied to Gateway and independently restored with new credentials and a working API; all ten tables matched. That database result narrows the remaining recovery work to full host/key recovery, automated backup policy, PITR, measured RTO/RPO and the other M8 acceptance cases.

The same clean-VM rehearsal also passed a real guest reboot: Docker recovered automatically, boot-time directory ownership was correct, the final full Ansible pass changed nothing, and clean VM shutdown was verified. The permission-test correction and resumed evidence are explicit in [the acceptance record](HOST-AUTOMATION.md#recorded-acceptance--21-october-2026).

## M0 - Inventory and lab contract

- Verify Mac/Dell RAM, CPU architecture, SSD/HDD free space, guest virtualization, network connectivity and allowed usage.
- On Gateway, verify WSL distribution/version and choose compatible Linux tooling/virtualization; do not assume Windows Home has the full Hyper-V management feature set.
- Choose a supported Linux release, guest/host networking, reserved VM resource budgets and local runtime paths.
- Write the network diagram, host identities, IP/DNS plan, firewall matrix, bootstrap/key-recovery plan and bill of materials.
- Select pinned versions and compatible images for the first profile; identify all intentional single points of failure.
- Pass: reach a disposable Linux VM, explain packet path/storage placement, and verify available memory/disk without changing personal data or host OS installations.

## M1 - Working Linux application

- Implement minimal Go order/inventory API, PostgreSQL schema, fake payment endpoint and deterministic synthetic tests.
- Run as Linux services; configure local DNS/HTTPS, structured logs and service startup.
- Add a transactionally safe order state and queryable reconciliation rules before service extraction.
- Pass: submit an order, inspect its state, reboot and recover; diagnose an intentionally broken service; restore the first database backup into a separate database.

## M2 - Containers and reproducible hosts

- Containerize, add Compose, health checks, persistent storage, secrets injection and limits.
- Introduce RabbitMQ, worker, transactional outbox, retries/deduplication and cache bypass.
- Use Ansible for host configuration and supported provisioning automation for disposable VM lifecycle.
- Build/run AMD64 and ARM64 artifacts on verified targets.
- Pass: recreate a host/workload; explain every volume; survive worker interruption and duplicate messages without violating the tested invariants.

## M3 - Instrumentation and performance baseline

The real API, relay and worker now emit [OpenTelemetry metrics/traces](OBSERVABILITY.md) through the collector into live Prometheus/Tempo/Grafana. The provisioned dashboards expose request rate/latency/errors, durable backlog, outcomes and measurement freshness. The controlled worker/collector incidents and read-only k6 baseline are the acceptance slice; upstream monitoring-image findings remain explicit. Local CI artifact trust has since passed; Private GitHub triggers and guarded Mac patch promotion have now passed; registry admission and vendor security remediation remain. Full M2 still includes Ansible host recreation and remaining reproducibility work.

- Instrument request/message paths with OTel; add metrics, logs, traces and baseline alerts.
- Establish synthetic data, request mix, load envelope, latency/error targets, monitoring overhead and retention budgets.
- Build the first k6 scenarios and reconciliation report.
- Pass: diagnose one slow checkout through traces and database evidence; distinguish a measurement gap from a healthy service.

## M4 - CI and artifact trust

The [on-demand local CI pipeline](CI.md) passed end-to-end acceptance on 2026-10-21, run `20261021T062536Z-8c71bfea`. Gateway performs isolated checks/builds, dependency/image scans, SBOM generation and signing; the office Mac passed a native ARM64 disposable suite over Tailscale. A release verifier enforces trusted-key/source selection, hashes, provenance subjects, report platform binding and OPA policy. Eight policy tests, three seeded build/source controls and eight artifact/report rejection controls passed. Private GitHub push/manual triggers and independent Mac patch promotion have now passed in run `20261021T071101Z-ece95b49`; see [DELIVERY.md](DELIVERY.md). A real signature rejection preserved all nine live containers, and a verified promotion preserved the database fingerprint. Registry publication/admission and a separately authorized signer remain pending; do not mark full M4 complete.

- Add tests, security scans, isolated builds, image digests, SBOMs, signatures and provenance.
- Test API contracts, authorization, concurrent state transitions and interrupted worker operations.
- Write artifact trust policy and a seeded negative-test suite.
- Pass: block a defective commit and an unauthorized artifact; prove a build cannot read operational secrets; produce traceable multi-architecture artifacts.

## M5 - Kubernetes and GitOps

- Deploy a resource-budgeted K3s profile; learn Services, DNS, probes, requests/limits, PVCs, scheduling, RBAC and quotas.
- Add Helm/Kustomize and Argo CD with explicit controller ownership.
- Add team environments, NetworkPolicy and progressive delivery.
- Pass: diagnose pending/crashing/unreachable workloads; repair drift; reject and recover from a faulty canary; record local-volume limitations.

## M6 - Forge management plane

- Implement Go API/worker/CLI, a typed Compose agent and Kubernetes adapter with durable desired/observed state.
- Add enrollment, scoped authorization, task idempotency, cancellation, ownership/fencing, progress and reconciliation.
- Build dashboard workflows, accessible themes, templates and audit history around tested API behavior.
- Pass: create a template service; restart a worker mid-operation; reject a stale worker action; keep existing workloads serving while Forge is unavailable.

## M7 - Identity, policy and security response

- Add OIDC/Keycloak, PKI, secret management/rotation, restricted workload policy and runtime/audit detection.
- Validate tenant boundaries and build/run privilege separation.
- Introduce posture reports and time-limited exceptions.
- Pass: deny unauthorized access, rotate/revoke credentials, detect a harmless security trigger, preserve redacted evidence and recover from identity/certificate failure.

## M8 - Database and disaster recovery

- Separate data failure domains for this profile; add connection pooling, replication and database-native backup/WAL archive.
- Add independent backup storage, restore checks, platform/key recovery and cluster-state backup.
- Rehearse expansion/contraction migrations, lock/connection problems, failover and PITR.
- Pass: restore onto a clean target while the primary is unavailable; measure actual RTO/RPO and reconcile business state; test a corrupted/latest-unusable backup case.

## M9 - Internals and lifecycle rotations

- Execute custom operator, kubeadm/etcd recovery, network/storage, profiling and version-upgrade exercises from the capstone.
- Compare mesh/workload identity, Temporal, Kafka/CDC, Jenkins/local CI and Backstage/Crossplane workflows in dedicated profiles.
- Document what each adds, overhead, failure modes, and resource ownership.
- Pass: each rotation includes a concrete integration, an explained failure, recovery and a decision record; conditional physical-HA claims require actual independent hosts.

## M10 - Resource optimization and disconnected operation

- Compare current resource allocations with metrics/VPA recommendations; use OpenCost or explicit local price assumptions only when relevant.
- Implement baseline/candidate rehearsal and a reproducible report with pass/fail/inconclusive outcomes.
- Test missing history, noisy neighbors, bursts, replica failure and conflicting autoscaler ownership.
- Mirror required Git/dependencies/images/tools; rebuild and operate a declared subset without internet access; record exclusions and update-feed age.
- Pass: demonstrate a beneficial candidate and a rejected unsafe candidate; keep reservations, consumption, capacity and financial estimates distinct; repeat the declared disconnected workflow.

## M11 - Final examinations

- Execute the composite incidents in [FAILURE-EXERCISES.md](FAILURE-EXERCISES.md).
- Produce architecture diagrams, threat model, recovery/runbook set, service catalogue, dashboards, load/consistency reports, security evidence and post-incident records.
- Have another operator follow at least one runbook when a second person is available; otherwise record that independent handover remains unverified.
- Pass: explain cause and recovery using evidence, reproduce the build/restore, and identify residual household power/network/hardware limitations.

## Suggested repository layout when implementation starts

```text
cmd/                 # API, worker, CLI, agent executables
internal/            # platform modules and shared contracts
apps/web/            # Forge dashboard
workloads/commerce/  # synthetic business application
api/                 # OpenAPI and protocol contracts
db/                  # migrations and queries
infra/               # host provisioning/configuration
deploy/              # Compose, Helm, GitOps and profile definitions
policies/            # authorization/admission/trust policies
tests/               # integration, contract, authorization and end-to-end checks
experiments/         # load, failure and recovery scenarios
scripts/             # repeatable developer/operator entry points
docs/                # architecture decisions, inventory, runbooks, evidence index
```

This is a proposed layout; application directories are not created by the documentation phase. Runtime data and secret material do not belong in the repository.
