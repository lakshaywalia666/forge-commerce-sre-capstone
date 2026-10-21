# Scope and engineering requirements

Historical feature catalogue: product discovery and selling are deferred. [LEARNING-CAPSTONE.md](LEARNING-CAPSTONE.md) defines the active learning scope and supersedes this catalogue where they differ. The features below are references, not implemented capabilities; billing and other commercial functions are outside the current capstone.

## Original product scope

| Area | Planned capabilities |
| --- | --- |
| Interface | Light/dark/system themes; remembered preferences; responsive layout; accessible navigation, focus and forms; reduced motion; breadcrumbs; organization/project/environment switching; search and command palette; keyboard help; time zones; filters, sorting, pagination, saved views; copy actions; loading, empty, failure and retry states; operation timelines; impact confirmations; unsaved-change warnings; notification preferences. |
| Identity | Organization accounts, invitations, teams, project/environment roles, OIDC/SSO, MFA through the identity provider, sessions and revocation, scoped service/API credentials, ownership transfer, production approvals, account recovery/export/deletion, audited emergency access. |
| Server lifecycle | Expiring enrollment, individual identity, outbound authenticated communication, heartbeats, inventory, labels, maintenance windows, preflight checks, architecture detection, signed agent updates, compatibility checks, drain, revocation and unenrollment. |
| Applications | Projects and environments; image deployment; Git integration; Dockerfile/Compose support; web/API/worker/scheduled jobs; templates; monorepo contexts; preview environments and expiry; configuration; quotas; history; archive/export/deletion. |
| Builds | Isolated execution; scoped temporary credentials; timeouts, cancellation and bounded concurrency; caches; redacted logs; multi-architecture images; scans; SBOMs; signatures; provenance; digest pinning; artifact retention; vulnerability re-evaluation. |
| Releases | Durable jobs; locking; idempotency; health checks; approvals and scheduling; release attribution; rollback; migration compatibility; deployment hooks; drift reports; GitOps; progressive deployment when the runtime supports it; partial-failure visibility. |
| Networking | Domains; DNS checks; HTTPS and renewal alerts; routing; redirects; WebSockets; request/timeout limits; private networks; controlled ports; rate limits; access restrictions; private connectivity; connection diagnostics. |
| Secrets | Validation, encryption, masking, scoped reveal, audit, environment separation, rotation, expiry, external stores, short-lived credentials where supported, log/export redaction, key recovery. |
| Databases and storage | PostgreSQL lifecycle and users; persistent-volume inventory; connection information; capacity alerts; encrypted backups; retention; checksums; independent storage; isolated restore tests; recovery evidence; point-in-time recovery where configured; version checks; replication/failover later. |
| Observability | Metrics, logs, traces, correlation, server/container/database/queue health, stale-agent visibility, release annotations, resource saturation, service dependencies, retention, redacted diagnostics. |
| Incidents | Alert routing, deduplication, acknowledgement, assignment, suppression, maintenance windows, timelines, runbooks, status pages, SLOs, error budgets, incident reports and follow-up ownership. |
| Security | Artifact/admission policies, privilege restrictions, resource policies, host/Kubernetes audit, runtime detection, isolation testing, posture reports, audit export/retention, vulnerability disclosure and advisory process. |
| Automation | Versioned REST/OpenAPI, CLI, scopes, idempotency keys, pagination, rate limits, signed webhooks, retries and delivery history, Git integration, automation examples, SDKs/provider later. |
| Commercial operations | Self-hosted installation, upgrades and recovery; hosted-control-plane candidate; entitlements; usage; subscriptions/invoices/trials/cancellation; export grace period; support bundles; docs; changelog; compatibility policy; optional diagnostics. |
| Advanced extensions | Kubernetes adapters, Helm, cluster enrollment, multi-cluster management, controlled failover, cloud provisioning, policy placement, autoscaling integrations, service catalogs, cost allocation, disconnected installation, artifact mirrors, HA control plane, plugins. |

## Newly identified requirements

| Requirement | Why it matters | Evidence required |
| --- | --- | --- |
| Explicit product trust boundaries | A host-management product can control customer infrastructure. | Threat model and scoped permission inventory for UI, API, worker, agent, runtime, registry, and backup store. |
| Isolated build environment | Building source executes potentially hostile instructions. | Builds cannot reach production secrets, management sockets, private control-plane endpoints, or another build's state. |
| Durable operation state | Network disconnection is not a reliable indication that a remote action failed. | Restart/disconnect tests show reconciliation without duplicate deployments or conflicting changes. |
| Ownership and fencing | An expired lock alone cannot stop an old worker from acting. | Stale operations are rejected using a generation/token or equivalent ownership check; resources have one authoritative controller. |
| Offline control-plane behavior | Managed apps should not require the dashboard to stay available. | Apps keep serving during control-plane outage; management freshness and pending operations are clearly represented. |
| Compatibility policy | API, agent, runtime, schema, and image versions evolve independently. | Version matrix, skew rules, upgrade rehearsal, rollback limits, signed update verification. |
| Product recovery | The platform database, configuration, identities, and encryption keys also need recovery. | Restore Forge itself on a clean environment; document bootstrap dependencies and key custody. |
| Complete removal/export | Enrollment and deployment create lasting resources and permissions. | Inventory and explicit choices for retaining or deleting workloads, volumes, credentials, certificates, and backup data. |
| Telemetry protection | Logs, attributes, traces, and labels can expose secrets or cause unbounded storage cost. | Redaction tests, cardinality budgets, ingestion limits, retention, tenant authorization and optional export. |
| Import/URL safety | Git imports, callbacks, webhooks, archives, and Compose input cross security boundaries. | SSRF defenses, path/symlink handling, schema validation, egress policies and prohibited runtime-option tests. |
| Multi-controller compatibility | GitOps, autoscalers, and product controllers can undo each other's actions. | Defined ownership, conflict detection and safe handoff. |
| Recovery evidence freshness | A passing old test may not describe the current system. | Evidence bound to versions, configuration, topology, test data, and observation time; invalidation rules. |
| Data-quality awareness | Missing telemetry must not become an unsafe recommendation. | Explicit stale/insufficient/inconclusive states; no unsupported success verdict. |
| Resource and cost accounting | Allocation, consumption, capacity and bills are different measurements. | Separate measures and transparent assumptions; no unsupported savings promises. |
| Release supportability | Commercial use includes maintenance obligations beyond features. | Supported versions, dependency/license inventory, security patch policy, installation and upgrade evidence. |

## Architecture constraints

- Start with a modular Go API, a separate worker, and a separate agent/connector. Split services based on measured needs and isolation boundaries.
- PostgreSQL stores durable product state; Prometheus or another selected metrics backend stores time-series data. Do not duplicate every raw metric in the application database without a capacity design.
- For a small initial job system, evaluate transactional PostgreSQL jobs with leases, bounded retries, ownership checks, and a transactional outbox. Temporal is a later durable-workflow evaluation, not an additional mandatory service on day one.
- Use at-least-once delivery with idempotent operations and reconciliation; do not promise universal exactly-once side effects.
- A management API must not expose an unrestricted shell or Docker socket to dashboard users. Define typed, authorized operations and validate workload configurations.
- Rootless containers are a candidate where compatible; document limitations and the privilege model of any required host helper.
- A VM per trust boundary is preferable for untrusted customer-like code in the lab. A namespace alone does not establish safe hostile multi-tenancy.
- Local HTTPS uses a private CA and local DNS. Public certificate automation depends on a suitable domain and validated challenge method.
- Record the supported CPU architectures and validate dependencies on each; compiling an image is not proof that it runs correctly.
- Build/test environment access and production access are separate scopes.
- Store source in this requested directory. Choose local paths outside the synced source tree for active VM disks, runtime database files, caches, secrets, and large telemetry volumes when the lab is configured.
- Hardware/resource allocations remain provisional until the Mac and network are inventoried.

## Product integrations versus lab tools

Tools are candidates and need version, license, resource, and architecture checks before adoption.

| Purpose | Candidate tools | Placement |
| --- | --- | --- |
| Code and quality | Go toolchain, race detector, SQL migrations, TypeScript checks, Vitest, Playwright, API contract checks | Development/CI; test authorization, state transitions, cancellation, recovery, and user workflows. |
| Delivery | GitHub Actions, isolated runners, BuildKit, registry, Argo CD/Rollouts | Engineering infrastructure; product integrations added deliberately. |
| Supply chain | Gitleaks, Semgrep Community Edition, Trivy, Syft, Cosign, in-toto, Kyverno | CI/policy labs; explicit trust policy and exception lifecycle. |
| Security exercises | ZAP, Falco, auditd, AppArmor, kube-bench, Kubescape, Prowler, DefectDojo | Isolated profiles; Prowler cloud checks wait for a cloud exercise. |
| Identity and secrets | OIDC/Keycloak, OpenBao, External Secrets Operator, cert-manager, step-ca, SOPS/age | Select the smallest compatible set; do not install overlapping systems without a requirement. |
| Telemetry | OpenTelemetry Collector, Prometheus, Grafana, Alertmanager, Loki, Tempo | Compact core plus optional profiles; enforce retention and overhead budgets. |
| Kubernetes/networking | K3s, separate kubeadm lab, containerd, etcd, Cilium/Hubble, Gateway API/Envoy Gateway, WireGuard | Lab/advanced adapter; compatibility validated per profile. |
| Data/recovery | PostgreSQL, PgBouncer, pgBackRest, restic, Velero, CloudNativePG | Add the components required by each restore/failover exercise. |
| Failure/performance | k6, Toxiproxy, Linux tc, Chaos Mesh, Linux profiling tools | Synthetic isolated exercises with explicit blast radius and abort criteria. |
| Optimization | OpenCost, VPA/Goldilocks, Prometheus queries | Baselines/integrations for the proposed optimizer; avoid competing resource writers. |
| Infrastructure policy | Ansible, OpenTofu, TFLint, Checkov, Conftest/OPA | Reproducibility, drift, state protection, policy and cleanup. |
| Optional extensions | Backstage, Crossplane, Kafka/Debezium, service mesh, Temporal | Focused comparison labs. Backstage does not replace the Forge UI; OpenTofu and Crossplane must own separate resources. |

## Release evidence

For each implemented capability, record the workload, versions, topology, resource budget, expected behavior, failure experiment, observed result, limitations, and recovery action.

Meaningful verification includes authorization/isolation tests, Go race checks for concurrent code, idempotency/retry tests, interrupted-operation recovery, API compatibility checks, end-to-end critical workflows, backup/restore rehearsal, and measured performance under stated traffic. Documentation-only edits do not need application tests.

## References for architecture review

- [Docker Engine security and control of the daemon](https://docs.docker.com/engine/security/)
- [Docker rootless mode](https://docs.docker.com/engine/security/rootless/)
- [OpenTelemetry handling of sensitive data](https://opentelemetry.io/docs/security/handling-sensitive-data/)
- [SLSA v1.2 requirements](https://slsa.dev/spec/v1.2/requirements)

Using signatures, attestations or scanners alone does not establish a particular SLSA level, regulatory certification, or a secure product.
