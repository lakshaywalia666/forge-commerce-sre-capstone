# Failure lab and final examinations

Status: scenario specifications only. No injection scripts or faults have been run.

## Execution contract

Every experiment identifies exact disposable targets and failure domains. Capture a baseline and define a hypothesis, blast radius, duration, stop/abort conditions, recovery commands, expected state, and correctness/performance checks before injecting a fault.

Host/disk/network changes apply only to disposable guest targets or explicitly scoped test resources. Never fill the personal host filesystem, corrupt source/backups, attack external endpoints, or introduce unknown malware. Security tests use known harmless triggers. Keep recovery credentials and rollback access outside the dependency being tested.

Use an evidence template: scenario ID, topology, versions/configuration, timestamps, workload seed/rate, symptoms, telemetry, hypotheses tested, root cause, recovery, observed data loss, business invariants, limitations and preventive change.

## Scenario catalogue

| ID | Controlled incident | Required evidence |
| --- | --- | --- |
| F01 | Wrong DNS answer, stale cache or broken service discovery | Identify resolver/cache/record and prove resolution after the fix. |
| F02 | Blocked port, route error or dropped packets | Show listener, routing/firewall decisions and packet-level evidence. |
| F03 | MTU mismatch or connection/conntrack pressure inside the lab network | Separate reachability from transport behavior and fix the actual bottleneck. |
| F04 | Expired certificate, wrong CA or failed identity provider | Show the failing trust/authentication step, rotate/recover and audit emergency access. |
| F05 | Wrong image architecture or missing artifact | Diagnose manifest/runtime compatibility or registry dependency without guessing. |
| F06 | Small memory limit, CPU throttling or synthetic memory leak | Distinguish OOM, limit-induced latency and application defects using profiles/events. |
| F07 | Full disposable volume or slow synthetic storage | Recover the guest service; identify retained logs/WAL/data and verify persistence. |
| F08 | Pool exhaustion, deadlock or slow SQL plan | Correlate application latency to connections/locks/plans; verify the corrective change. |
| F09 | Worker crash around side-effect/ack boundaries | Replay safely; verify payment idempotency, inventory reconciliation and balanced ledger. |
| F10 | Duplicate, reordered or poison messages | Demonstrate deduplication, documented ordering assumptions, bounded retries and dead-letter recovery. |
| F11 | Timeout/retry storm and queue backlog | Show bounded work, backpressure, queue age and controlled recovery. |
| F12 | Bad release and incompatible migration attempt | Stop promotion; distinguish image rollback from data-forward repair. |
| F13 | Unsigned/wrong-signer image, changed digest or prohibited workload configuration | Reject each test case at the correct boundary and preserve policy/audit evidence. |
| F14 | Synthetic exposed credential or suspicious command | Detect, revoke/contain, assess scoped access and recover the disposable target. |
| F15 | Cross-team read/write/network request | Enforce tenant authorization and document remaining shared-kernel/cluster trust assumptions. |
| F16 | Forge worker restart, duplicate job or old worker after lease expiry | Demonstrate durable recovery, fencing/ownership and no conflicting mutation. |
| F17 | Forge API, GitOps or registry outage | Separate continued application availability from operations that cannot progress. |
| F18 | Missing telemetry, high-cardinality labels or collector overload | Report unknown health honestly and enforce collection/storage budgets. |
| F19 | Lost replica or node | Measure rescheduling/failover; prove storage/replica placement supports the claimed failure. |
| F20 | etcd member/quorum failure in a disposable cluster | Explain quorum; restore using instructions for the pinned distribution/version and verify API/controller behavior. |
| F21 | Deleted test database and unavailable latest backup | Recover from a verified earlier backup/WAL point; report achieved RTO/RPO and business reconciliation. |
| F22 | Main Linux VM host unavailable | Restore required dependencies on a different physical host; state capacity and data-loss limits. |
| F23 | Agent/controller/cluster upgrade or certificate-rotation interruption | Demonstrate supported version skew, recovery path, state ownership and post-upgrade checks. |
| F24 | No internet or external registry | Reproduce the declared mirrored workflow; identify any remaining external dependency. |
| F25 | Unsafe rightsizing candidate or concurrent autoscaler | Reject insufficient evidence; preserve objectives/headroom and resolve resource ownership. |
| F26 | Total Forge management-state loss on a test copy | Recover platform database, configuration, identities and key access; validate enrolled-resource reconciliation. |

F19/F22 and HA claims require verified physical placement and spare capacity. Multiple VMs on one host cannot prove survival of that host failing. F20 is a separate recovery exercise; do not deliberately remove quorum from the only working cluster before independent restore evidence exists.

## Examination A - Correctness under a failing release

During a declared traffic burst, release a slow query, interrupt one worker and redeliver selected fake-payment events. Diagnose the queue/latency symptoms, stop the rollout, recover service and reconcile orders, stock and ledger. Report missing/duplicate state using the synthetic request journal; do not infer correctness from HTTP health alone.

## Examination B - Recover the application and management plane

Mark the main server unavailable. Restore Forge and the required commerce dependencies onto a clean independent target using protected bootstrap materials and backups. Measure time to passing service checks, recovered data point, missing state, replay/reconciliation behavior and shared household dependencies.

## Examination C - Credential and artifact incident

Introduce a seeded secret-detection event and attempt deployment of an artifact signed by an unauthorized identity. Block the artifact, revoke the synthetic credential, inspect audit evidence, rebuild a trusted release and verify legitimate access after rotation.

## Examination D - More usable capacity with evidence

Compare baseline and candidate resource settings under repeated steady, burst and selected replica-failure tests. Record correctness, tail latency, errors, throughput, throttling, memory and spare capacity. Pass an acceptable candidate and reject an unsafe one. Explain why a resource reservation change is not proof of a lower cloud bill or lower power consumption.

## Examination E - Disconnected lifecycle

With required artifacts pre-mirrored, remove internet access from the disposable profile. Build/deploy a declared release, inspect telemetry, rotate a local credential and restore test data. Inventory external dependencies and prove which operations still work. Offline vulnerability information must display its age.
