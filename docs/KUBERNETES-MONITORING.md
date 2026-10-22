# Kubernetes monitoring, traces and controlled incidents

The Kubernetes profile now has its own Grafana dashboard and Prometheus data
source. This measures the real isolated workload, rather than the platform demo's
simulated inventory. Primary Compose's Prometheus configuration and default
Grafana data source remain unchanged.

Open [Forge Kubernetes](https://mac-svr.tail4b0f9e.ts.net:8443/d/forge-kubernetes)
from a device on the lab's Tailscale network with the existing private CA trusted.
The dashboard displays workload availability, restarts, requested CPU/memory,
application heartbeats, API requests, pending-payment age, GitOps state and PVC
requests. Requested resources are **not actual utilization**. No metrics-server,
cAdvisor, per-node utilization or RabbitMQ queue-depth measurement is claimed.

## Data paths and ownership

```mermaid
flowchart LR
  Git[Reviewed local Git] --> Argo[Argo CD Core]
  Argo --> Chart[Monitoring Helm chart]
  API[Kubernetes API metadata] --> KSM[kube-state-metrics]
  Apps[API / relay / worker] -->|OTLP HTTP| OTel[Kubernetes collector]
  KSM --> Prom[Separate Kubernetes Prometheus]
  OTel -->|Metrics| Prom
  Argo -->|Metrics| Prom
  OTel -->|Traces with Kubernetes environment| Tempo[Existing Tempo]
  Prom -->|Private Docker NodePort| Grafana[Existing Grafana]
  Tempo --> Grafana
```

| Component | Scope and budget |
| --- | --- |
| Namespace | `forge-observe`, restricted Pod Security, quota/limits; three additional pods |
| Metadata reader | KSM 2.20.0 derivative; 64 MiB requested, 192 MiB ceiling; 200m CPU ceiling |
| Collector | Digest-selected OTel contrib 0.163.2; 64 MiB requested, 192 MiB/300m ceilings |
| Prometheus | 3.15.1 API derivative; 128 MiB requested, 384 MiB/400m ceilings; query concurrency 2/sample limit 500,000 |
| Storage | Separate 1 GiB local-path PVC, protected from GitOps prune; six-hour/128 MiB block retention and 16 MiB WAL segments |
| Outer cluster | Existing single K3s Docker node remains capped at 4 GiB/3 CPUs; 15 expected running pods overall |
| Grafana | New non-default data source `forge-kubernetes` and owned dashboard of the same UID; existing primary source stays default |
| GitOps | Separate `forge-monitoring` Application/AppProject; no chart-managed secrets or cluster RBAC |

Retention size applies to Prometheus blocks; WAL/head data add overhead.
Local-path requested capacity is not a filesystem quota. These local PVCs remain
on one physical host and are not HA, PITR or independent disaster recovery.

The K3d node alone joins the existing internal `forge-runtime_telemetry` Docker
network. No new Mac host port, LAN/Tailscale listener, router rule or public
ingress is created. Grafana reaches NodePort 30090 on the node's private Docker
IP. `externalTrafficPolicy: Local` preserves the source; NetworkPolicy admits
only Grafana's current Docker IP to Prometheus. Other telemetry-network peers
are denied. Docker/root operators can still bypass these controls; this is not
independent tenant isolation.

The collector exports traces only to Tempo's discovered Docker IP on port 4318.
Downward-API pod UIDs enter the SDK through `OTEL_RESOURCE_ATTRIBUTES`; the
collector preserves instance IDs on exported metrics. This prevents the two API
replicas from overwriting one another's cumulative counters. Live checks match
four fresh telemetry instances, including two API instances, to the actual pod
UIDs without granting the collector a Kubernetes token.
The collector labels both signals with `deployment.environment.name=forge-kubernetes` and
`k8s.namespace.name=forge-k8s`. Tempo is shared with Compose; its existing runtime
views may include those traces. The dashboard's trace table filters the Kubernetes
environment and opens IDs in the existing read-only trace inspector. Metrics use a separate Prometheus, so runtime alerts and time series
are not mixed with Kubernetes metrics.

## Permissions and build security

Only KSM receives a bound Kubernetes service-account token. It can read object
metadata for pods, PVCs, Deployments, StatefulSets and Jobs in `forge-k8s`,
`argocd` and `forge-observe`, plus cluster node/namespace metadata. It cannot read
secrets, exec, mutate resources or read pods in unrelated namespaces. Prometheus
and the collector have no API token. All three use non-root users, read-only root
filesystems, dropped capabilities, seccomp, resource ceilings and default-deny
networking with explicit peers/ports.

The monitoring build uses the existing [OCI/archive controls](KUBERNETES-ADDONS.md)
with a **separate recipe/output lock**, leaving the reviewed Core image unchanged.
KSM and Prometheus are locally maintained ARM64 source derivatives with locked
upstream commits/checksums and patched Go modules. The first KSM build was blocked
by three High gRPC occurrences; the reviewed patch selects gRPC 1.83.2. Both final
images passed fresh zero High/Critical scans and manifest-bound CycloneDX SBOM
generation. The collector passed its own ARM64 gate. No finding was suppressed.

Prometheus is an API/metrics build with no bundled web UI assets; Grafana is its
user interface. Complete upstream regression suites and independent artifact
signatures/admission have not been demonstrated. The K3s node's previously
recorded High findings remain separate, as do other system-image assessments.

## Reproduce and operate

Run as the non-root operator on the verified `mac-svr` Ubuntu ARM64 VM, from the
staged Forge checkout. The existing base profile, trusted Core add-on and host
toolchain must already be installed.

```sh
python3 deploy/kubernetes/profile.py check
python3 deploy/kubernetes/monitoring/build.py build
python3 deploy/kubernetes/monitoring/build.py install
python3 deploy/kubernetes/monitoring/reconcile.py check
python3 deploy/kubernetes/monitoring/reconcile.py reconcile
```

`build` requires repeated outputs to match the checked-in digest locks;
`build --record` creates candidate pins for review and deploys nothing. `install`
freshly scans and verifies OCI/CRI identity, then imports only the selected images.
It changes no Deployment. Reconciliation verifies imported config IDs, rescans
all three images, validates the actual collector configuration and uses the
reviewed native `promtool` for configuration and seeded alert tests.

The reconciler checks network ownership, discovers Docker addresses, bootstraps
scoped metadata RBAC and publishes both allowlisted Helm charts to local Git.
It waits for monitoring to become Healthy/Synced **before** enabling workload
OTLP export. Argo then rolls the API/relay/worker environment change. The existing
asynchronous SDK keeps telemetry outside the business-processing dependency path.

Operator topology state is private at
`~/.cache/forge-lab/kubernetes/monitoring-topology.json`. It contains addresses and
an enable flag, not credentials. Once present, ordinary `profile.py publish`
preserves the monitoring chart and telemetry configuration. Run the monitoring
reconciler after Docker topology changes to refresh exact-IP policies and the
Grafana URL. Bootstrap alone does not rediscover those addresses. The helper
rejects foreign Grafana UID ownership, retains the existing data-source identities
and records primary container IDs/restart counts and ten-table fingerprints.

The Grafana operator credential is read from the existing mounted secret only
for local API calls; it is never printed, copied into Git or sent to the browser.
No persistent new Grafana token is generated.

## Controlled verification

```sh
python3 experiments/kubernetes/verify-monitoring.py
python3 experiments/kubernetes/recover-monitoring.py
```

The first exercise creates two synthetic orders and intentionally pauses the
relevant application's auto-sync while scaling the worker or collector to zero.
`finally` blocks restore its reviewed policy and wait for GitOps recovery;
emergency capacity restoration is attempted if recovery fails. Worker loss must
fire an alert, keep the catalogue available and retain an idempotent checkout.
Recovery must finish its retry-once payment in two attempts with one provider
record. An actual trace must reach Tempo with Kubernetes resource attributes.
Collector loss must fire a separate alert while checkout and payment still work;
fresh service heartbeats must resume after recovery.

The exercise also proves scoped RBAC, denies a non-Grafana Docker peer, and
recreates the Prometheus pod while retaining a historical sample on the same PVC.
Alerts evaluate in Prometheus; no external notification receiver is configured.

The second exercise restarts only the owned K3s Docker node, waits for all 15
pods, both GitOps applications, three fresh scrape targets and three fresh
application heartbeats. It checks all four PVC identities and both ten-table
fingerprints. One successful rehearsal is not an RTO guarantee or host-loss test.

The required CI manifest gate runs actual Helm rendering and seeded monitoring
privilege regressions. A separate required
`kubernetes-monitoring-config-controls` gate runs native `promtool`/alert tests
and the collector validator against the exact snapshot. OPA rejects candidate
evidence missing or failing that gate. These CI checks use the prepared Mac
monitoring-tool cache; prepare the reviewed monitoring build before running CI
on a fresh ARM64 test host. CI does not rebuild monitoring images on every app
release.

[Recorded acceptance](evidence/kubernetes-monitoring-2026-10-22.json) contains no
operational credentials. Raw scan/SBOMs, timestamps and receipts remain in the
private `monitoring-images`/`monitoring` cache. Failed exercises retain timestamped
reports and do not replace the latest successful acceptance.

## Recorded results: 22 October 2026

The initial worker/collector, trace, permission and Prometheus pod-recovery sequence
passed at `03:17:01 UTC` (`08:47:01 IST`). The worker checkout finished in two
payment attempts with one provider record; its trace included API, relay and
worker services with the Kubernetes environment. A separate checkout settled
while the collector was absent, observed in 2.05 seconds. This is a functional
observation, not a load-test or latency guarantee.

Repeat builds matched both reviewed images and all three binary digests. Repeat
reconciliation preserved all 15 pod UIDs. Both Applications are Healthy/Synced at
local Git `39f7be3a3456666fa25654d4ad95a5aa09026ad1` after the corrections below. The three image scans have
zero High/Critical occurrences. A whole-node restart also recovered all 15 pods,
fresh scrapes/heartbeats and the same four PVCs while retaining the post-exercise
Kubernetes data and primary data. Exact timing and hashes are in the evidence.
At a later point observation, the VM root had about 12 GiB free; build/source
caches now occupy material space and should be budgeted before additional tools.

Browser verification caught a post-restart overcount: replayed series for old
pod UIDs remained visible within Prometheus's lookback window. Readiness and
requested-resource totals now require samples newer than 15 seconds. Native
`promtool` tests feed both a missing old series and a fresh replacement into the
actual dashboard expressions, rejecting the inflated count/CPU/memory totals.
The node-recovery verifier also requires exactly six fresh ready workload pods.
Its observation waits for the API watch/cache and next scrape to converge; the
first immediate post-restart count check raced that propagation and its failed
report is retained. Browser checks also found that anonymous Viewer access cannot
open Explore: the dashboard now uses a scoped trace table and the existing trace
inspector without expanding permissions.

Final acceptance repeated the complete worker/collector, trace, access and
Prometheus persistence sequence at `03:37:14 UTC` (`09:07:14 IST`), including four
distinct pod identities in telemetry. The updated node-recovery verifier passed
at `03:38:40 UTC` (`09:08:40 IST`), observed in 85.83 seconds, including six fresh
ready workload pods. A final repeat reconciliation retained all 15 pod UIDs.

Both derivative OCI archives, receipts, latest scans/SBOMs and digest locks were
copied outside OneDrive to Gateway under
`%USERPROFILE%\.cache\forge-lab\kubernetes-monitoring\<recipe-sha256>`.
Archive checksums, ARM64 scan selection, fresh evidence hashes and SBOM manifest
bindings passed there. This preserves artifacts off-host; full host restoration
from this copy has not been tested.

Final implementation `79dd886181ba0b8c8d47b2b5e92d0f54d97f6589` passed full CI
`20261022T033936Z-988e8762`: 35 recorded checks, both native architectures,
configuration/alert/freshness regressions, scans/SBOMs, signatures and rejection
controls. Source SHA256 is
`03b408893b253d59c53b1e9c4010ae3d4ee63cb461ac644bf4b729739372ec4d`;
signed release SHA256 is
`063a65ef23ae62d713ddb7afbe00e0ee26560f1fd16479ed278f98af939d6b5e`.
The application candidate was not promoted over primary Compose. Both workloads
retain their accepted `62fd489` application image; Helm enables telemetry through
environment configuration, including the SDK's standard resource attributes.

## References

The later [full guest reboot incident](INCIDENT-2026-10-22-TOPOLOGY.md) exposed
Docker endpoint reassignment that the node-only restart did not exercise.
A versioned host recovery service now updates the existing exact address rules
and owned Grafana endpoint; it preserves application/image selection.

[Kubernetes object-state metrics](https://kubernetes.io/docs/concepts/cluster-administration/kube-state-metrics/),
[KSM health probes](https://github.com/kubernetes/kube-state-metrics/blob/v2.20.0/examples/standard/deployment.yaml),
[Prometheus storage behavior](https://prometheus.io/docs/prometheus/latest/storage/),
[gRPC security fix](https://github.com/grpc/grpc-go/releases/tag/v1.83.2),
[OpenTelemetry collector configuration](https://opentelemetry.io/docs/collector/configuration/).
