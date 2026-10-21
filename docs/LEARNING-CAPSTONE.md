# Forge Lab: final learning capstone

Finalized: 2026-10-19. Purpose: learning and engineering evidence. Updated 2026-10-21: the real storefront, PostgreSQL orders/inventory, durable fake payments, metrics/traces, signed native AMD64/ARM64 GitHub CI and guarded Mac patch delivery have working acceptance evidence. Independent database/API restoration and the [Ansible baseline with a fresh-VM rehearsal](HOST-AUTOMATION.md) are implemented slices. The separate platform dashboard remains a demo. Full platform enrollment, Kubernetes/GitOps, identity/secrets services, ARM64 host/key recovery and PITR remain pending. See [CONTAINERS.md](CONTAINERS.md), [DELIVERY.md](DELIVERY.md) and [MAC-SERVER.md](MAC-SERVER.md).

## 1. What we are building

The additional [private HTTPS/local PKI slice](PRIVATE-ACCESS.md) now has live Windows/WSL, origin-boundary, restart and convergence evidence. The CA and renewal stay on the Mac. This does not complete identity, cluster ingress or full CA recovery.

An internal developer platform that builds, deploys, secures, observes, and recovers an event-driven application. A separate failure range deliberately damages disposable instances of the system so the operator must diagnose, repair, and explain them.

Three connected deliverables:

1. **Forge platform:** dashboard, API, durable job worker, CLI, Compose agent, and later a Kubernetes controller/adapter.
2. **Commerce workload:** storefront, order/inventory logic, fake payment provider, ledger, message processing, database, cache, and synthetic traffic.
3. **Operating lab:** Linux hosts/VMs, networks, Kubernetes, delivery systems, identity, security, telemetry, independent backups, and repeatable fault scenarios.

The platform provisions only approved lab resources. Customer discovery, real payments, commercial billing, and a claim of enterprise readiness are outside this project.

## 2. Business correctness makes failures meaningful

Begin with an API containing order and inventory modules, a separate worker, and a fake payment service. Extract modules into services for the distributed-systems rotation after correctness tests exist.

- Reserve/release inventory; handle reservation expiry and concurrent orders.
- Model pending, paid, failed, cancelled, and reconciliation-required outcomes explicitly.
- Use idempotency keys for payment attempts and event consumers.
- Persist an outbox transactionally with the related business update.
- Handle redelivery, ordering assumptions, poison messages, bounded retries, dead letters, and replay.
- Maintain a double-entry ledger using integer minor units; verify balanced transactions.
- Simulate slow/failed/duplicate payment responses and worker crashes between side effects and acknowledgements.
- Use deterministic seeds, an external synthetic request journal, and reconciliation queries to check the resulting state.

For normal process/network faults, retries must not create duplicate committed payments or ledger postings in the tested cases. Catastrophic recovery has a separately measured recovery point; do not claim zero data loss when the backup design permits loss.

## 3. Platform behavior

- Create three fictional engineering teams, scoped projects, and development/staging/lab-production environments.
- Authenticate through OIDC; assign least-privilege roles and machine identities.
- Enroll/revoke agents with expiring bootstrap credentials and per-agent identity.
- Build from trusted lab repositories; deploy pinned images; stream operation progress.
- Record desired and observed state, health, revision, ownership, and last contact.
- Use durable state machines, idempotent handlers, bounded concurrency, leases, fencing/generation checks, cancellation, and reconciliation.
- Provide a versioned REST/OpenAPI API and a CLI before implementing every dashboard action.
- Add templates, approvals, GitOps promotion, canaries, rollback, configuration and secret rotation.
- Show metrics/logs/traces, deployment history, security decisions, incidents, and recovery evidence.
- Test platform recovery, agent upgrades/version skew, clean removal, export, and disconnected behavior.
- Add a resource-change experiment module: baseline -> candidate -> load/failure rehearsal -> evidence -> reviewed configuration patch.

UI scope includes light/dark/system themes, accessible keyboard navigation, responsive layouts, search/filters, timezone-aware timestamps, clear empty/loading/error states, redaction, and readable operation timelines. Interface polish follows functional and security correctness.

## 4. Architecture and boundaries

```text
Engineer -> Git -> isolated CI -> registry + SBOM/signature/provenance
                         |                         |
                         +---- configuration Git --+--> Argo CD

Dashboard / CLI -> Forge API -> PostgreSQL -> durable platform worker
                                             |
                         Compose agent OR Kubernetes adapter/controller
                                             |
                       storefront -> API -> database + outbox
                                                |
                                           RabbitMQ -> worker
                                                          |
                                                fake payments + ledger

Identity/PKI/secrets -> authenticated and authorized operations
OTel/Prometheus/logs/traces -> dashboards, alerts, incident evidence
Database-native backups + configuration + key recovery -> independent storage
Load/fault runner -> isolated targets -> correctness/performance/recovery report
```

Compose and Kubernetes are successive runtime profiles. The Kubernetes adapter uses Kubernetes APIs and GitOps with explicit resource ownership; it does not pretend Docker daemon operations are Kubernetes operations. Builders, management services, and target workloads have separate credentials and execution boundaries.

Initial databases can share a PostgreSQL instance using separate databases/roles for resource reasons. The data/failover profile separates instances and failure domains. A local persistent volume is not replicated storage. A VM snapshot is not a tested application backup.

## 5. Main stack

| Responsibility | Working choice |
| --- | --- |
| Platform API, worker, CLI, agent/controller, services | Go; standard HTTP/context, pgx/sqlc, migrations, profiling and race checks |
| Dashboard/storefront | TypeScript, React, Vite; accessible components and consistent theming |
| Durable state | PostgreSQL; transactional jobs/outbox, explicit ownership and retry semantics |
| Business messages/cache | RabbitMQ and Redis; bounded queues, retention and a tested cache-bypass path |
| Runtime/proxy | Linux, Docker/Compose and Traefik first; K3s, containerd, Helm/Kustomize afterward |
| Automation | Git, Bash, Ansible, cloud-init where supported, OpenTofu for validated providers |
| Contracts/testing | OpenAPI, Go tests/race/fuzz checks where appropriate, Vitest, Playwright, k6 |

Version, license, ARM64/AMD64, kernel, and integration checks happen before installing each component. Choose one authoritative tool for each resource; additional tools below serve specific comparison exercises.

## 6. Required engineering tracks

| Track | Tools | Hard passing exercise |
| --- | --- | --- |
| Linux internals | systemd, journalctl, procfs, cgroups, namespaces, strace, perf, pprof | Diagnose a failing service, throttling, a leak, and storage pressure using evidence. |
| Network internals | ip, ss, dig, curl, tcpdump, nftables, conntrack, Linux tc | Trace DNS/TCP/TLS failures, MTU problems, packet loss and connection exhaustion. |
| Reproducibility | Ansible, cloud-init, OpenTofu, TFLint, Checkov, Conftest/OPA | Rebuild a disposable node; repair drift; recover protected IaC state and its keys. |
| Container engineering | Docker, Compose, BuildKit, OCI registry | Reproduce builds, restrict privileges, debug namespaces/volumes, run on both CPU architectures. |
| CI | GitHub Actions with trusted workflows and isolated runners | Failed gates block release; a build cannot read management/production credentials. |
| GitOps/delivery | Argo CD, Argo Rollouts, Helm/Kustomize | Reconcile drift, promote a pinned artifact, reject a faulty canary and preserve migration compatibility. |
| Kubernetes internals | K3s, containerd, etcd, separate kubeadm lab | Explain scheduling/probes/storage; drain/upgrade/recover; diagnose quorum or certificate problems. |
| Network isolation | Cilium, Hubble, Gateway API/Envoy Gateway rotation, WireGuard | Demonstrate allowed/denied paths and explain a packet capture; keep one ingress owner per route. |
| Identity/PKI | Keycloak/OIDC, step-ca, cert-manager | Enforce roles; rotate certificates; recover from an identity outage with audited emergency access. |
| Secrets | SOPS/age for bootstrap; OpenBao and External Secrets Operator rotation | Rotate and revoke a service credential; recover encryption-key access without leaking keys. |
| DevSecOps | Gitleaks, Semgrep CE, Trivy, OWASP ZAP | Detect a seeded defect/secret, remediate it, and verify an expiring policy exception. |
| Supply chain | Syft, Cosign, in-toto attestations, Kyverno | Reject wrong signer/issuer/source/digest and prohibited configuration; map evidence to SLSA requirements. |
| Runtime detection | Falco, auditd, AppArmor, Kubernetes audit, DefectDojo profile | Detect a harmless suspicious action, correlate evidence, contain and recover the disposable target. |
| Posture | kube-bench, Kubescape; Prowler in an optional AWS exercise | Explain and fix relevant findings; record justified exceptions rather than chase a score. |
| Telemetry | OTel Collector, Prometheus, Grafana, Alertmanager, Loki, Tempo | Trace a failed order, connect telemetry, detect missing data, and control cardinality/retention. |
| Database engineering | PostgreSQL, PgBouncer, query plans, locks, pgBackRest | Diagnose pool exhaustion/deadlocks, apply a compatible migration, perform point-in-time recovery. |
| Replication/storage | CloudNativePG; NFS/CSI storage rotation | Demonstrate replication/failover and volume recovery; expose storage failure dependencies. |
| SRE/performance | k6, Toxiproxy, Linux tc, Chaos Mesh | Measure saturation/headroom and tail latency; contain retries and recover under declared faults. |
| Recovery | pgBackRest, restic, Velero, etcd snapshots | Restore application data and platform/cluster state onto clean targets with measured RTO/RPO. |
| Capacity optimization | Prometheus, OpenCost, VPA/Goldilocks | Compare reservation, consumption and capacity; test a candidate change without violating declared objectives. |

## 7. Specialist rotations that make the project harder

These are planned learning exercises, activated separately after their dependencies exist.

1. **Custom Kubernetes operator:** define a small Forge application/environment CRD; implement status conditions, observed generation, idempotent reconciliation, finalizers, ownership and upgrade compatibility. Do not turn every component into a new operator.
2. **Event streaming/CDC:** replay the order pipeline using Kafka/Debezium; compare with RabbitMQ, test schema evolution, lag, replay, and outbox-to-stream delivery.
3. **Workload identity/mesh:** evaluate Istio and SPIFFE/SPIRE integration in a dedicated profile; test identity/trust rotation, mTLS and policy failures. Record overhead and ownership boundaries.
4. **Durable workflows:** compare the implemented PostgreSQL job system with Temporal for one long-running deployment/recovery workflow; test retries and worker restarts.
5. **CI portability/disconnected operation:** mirror Git/artifacts, build dependencies and required tools; run a pipeline using a local Git service/runner with internet access intentionally removed. Reimplement one pipeline in Jenkins as a portability/trust comparison.
6. **Control-plane lifecycle:** build a separate kubeadm cluster; examine certificate lifecycle, supported upgrade paths, etcd backup/restore and watch/revision recovery behavior. Three control-plane VMs on one host demonstrate quorum mechanics, not host-failure resilience.
7. **Storage engineering:** compare local storage, an isolated NFS target and a compatible CSI solution; measure latency, failure behavior, capacity and backup independence. A distributed CSI profile requires verified resources/prerequisites first.
8. **Release and data compatibility:** run old/new services together; perform expand/contract schema changes; rehearse the point at which rollback requires a data-forward fix.
9. **Profiling:** use Go profiles and Linux perf; use bpftrace/eBPF tools where guest-kernel permissions and support allow. Investigate one CPU, memory and I/O bottleneck.
10. **Platform interoperability:** compare Forge's template workflow with Backstage; provision a separate resource through Crossplane and document why OpenTofu must not concurrently manage it.

## 8. Resource profiles and physical limits

- **Foundation:** Linux, Compose, compact application, PostgreSQL, queue, proxy; short-lived test jobs.
- **Platform:** K3s, compact workload, registry, delivery and selected telemetry with limits.
- **Security/identity:** add identity, secrets, scanners and runtime controls for scoped exercises.
- **Data/recovery:** prioritize database replicas, WAL archive, independent backup target and restore capacity.
- **Specialist:** one heavyweight rotation at a time; stop unrelated components while preserving source/configuration/evidence.
- **HA:** only after measurement proves enough memory/CPU/SSD/network budget. Real single-host-loss tests require control/data replicas and recovery capacity in independent physical failure domains.

The Mac is initially the main Linux VM host, Gateway the workstation plus a small Linux node when feasible, and Dell the independent backup/load/recovery machine. Exact VM sizes are deliberately unset until the Mac and connectivity are verified. All machines share household network/power risks, which must be documented.

## 9. Completion evidence and targets

Targets are laboratory acceptance goals, not achieved results or universal guarantees.

- Rebuild a disposable Linux node from versioned configuration and a documented bootstrap procedure.
- Deploy a new template service with working access policy, telemetry, and health checks within 15 minutes after infrastructure is ready; record excluded prerequisites.
- Preserve workload service during a 15-minute Forge management outage under the declared test load; show stale management state honestly.
- Demonstrate rejection of every unauthorized-artifact/configuration case in the documented negative-test suite.
- Pass duplicate/retry/crash consistency checks for orders, inventory, payment idempotency and balanced ledger entries.
- Declare a request mix, rate, dataset, warmup, duration and latency/error objectives before performance experiments. Record p50/p95/p99, throughput, errors, saturation and headroom. Repeat comparisons and report variability.
- Detect, stop and roll back a faulty canary using defined health checks; handle incompatible data changes explicitly.
- Restore the workload and required platform dependencies onto a clean target with a 30-minute RTO and 5-minute RPO goal where WAL archival is configured. Measure from incident declaration to passing service/correctness checks; state achieved data loss.
- Prove one backup can be recovered after the primary host is unavailable; archive the result and key-recovery prerequisites.
- Rehearse agent/controller upgrade, certificate rotation, revocation and supported Kubernetes upgrade/recovery.
- Complete the documented failure catalogue and final examinations with evidence and post-incident reports.
- Measure the lab's own monitoring/security/build overhead; distinguish usable capacity from estimated or realized financial savings.

Every exercise records: version/configuration, topology, hypothesis, blast radius, abort condition, timeline, observations, recovery, correctness/performance result, limitations and follow-up change. Passing output alone is insufficient; explain the mechanism and evidence.

## 10. Optional cloud extension

AWS can later host a bounded IAM/OIDC, network, audit, deployment and recovery exercise. Review the account's actual plan/expiry, service eligibility and cost before provisioning. The core project must remain operable locally after AWS access ends. Azure/GCP are not prerequisites.

## 11. Implementation order

Follow [LEARNING-ROADMAP.md](LEARNING-ROADMAP.md). Advanced requirements are defined now; implementation follows their dependencies. Tool installation alone does not complete a milestone.

## Primary references checked

- [K3s hardware and architecture requirements](https://docs.k3s.io/installation/requirements): baseline resources exclude application workloads.
- [K3s embedded-etcd HA](https://docs.k3s.io/datastore/ha-embedded): quorum/HA design.
- [Kubernetes multi-tenancy](https://kubernetes.io/docs/concepts/security/multi-tenancy/): isolation choices and trust assumptions.
- [etcd disaster recovery](https://etcd.io/docs/v3.6/op-guide/recovery/): use instructions matching the actual pinned etcd/Kubernetes distribution.
- [PostgreSQL continuous archiving/PITR](https://www.postgresql.org/docs/current/continuous-archiving.html): coordinate base backups, WAL and recovery targets.
- [SLSA build requirements](https://slsa.dev/spec/v1.2/build-requirements): signing alone does not establish a SLSA level.
