# Local Kubernetes and GitOps profile

Forge Supply now has a separate ARM64 K3s deployment on `mac-svr`. Helm defines
the workload and Argo CD Core reconciles it from a real, local Git repository.
The existing nine-container Compose deployment, its database and private HTTPS
remain separate. This is a learning profile, not a migration of primary data.

## Architecture and ownership

```mermaid
flowchart LR
  Source[Reviewed Forge source] --> Publish[Operator publishes chart]
  Publish --> Git[Local Git repository]
  Git --> Repo[Argo repository server]
  Repo --> Argo[Argo application controller]
  Argo --> Helm[Helm desired state]
  Helm --> API[Two API replicas]
  Helm --> Jobs[Relay and payment worker]
  API --> DB[(Separate PostgreSQL PVC)]
  Jobs --> DB
  Jobs --> MQ[(Separate RabbitMQ PVC)]
  Observer[Read-only observer] -. RBAC .-> API
```

| Boundary | Implementation |
| --- | --- |
| Outer node | `k3d-forge-k8s-server-0`, K3s v1.36.5, dedicated Docker network, 4 GiB memory ceiling, 3 CPU ceiling, 4096 PID ceiling |
| Kubernetes API | `127.0.0.1:6445`; private operator kubeconfig, separate explicit context `k3d-forge-k8s` |
| Node storage | Docker volume `forge-k8s-node-data` mounted at `/var/lib/rancher/k3s`; includes cluster keys, SQLite, containerd and local-path data |
| Application namespace | `forge-k8s`; restricted Pod Security, quotas, limits, default-deny networking, two API replicas and one relay/worker/DB/broker each |
| Application storage | PostgreSQL requests 2 GiB; RabbitMQ requests 1 GiB; local-path PVCs remain on the same physical VM |
| GitOps namespace | `argocd`; bounded Argo controller, repository server, Redis, read-only Git server and a separate 1 GiB Git PVC |
| Source publication | `profile.py publish` commits only the chart into the dedicated local repository and transfers objects before refs |
| Git reads | `git://forge-git.argocd.svc.cluster.local:9418/forge.git`; no receive-pack/write endpoint; NetworkPolicy admits the repository server |
| Bootstrap ownership | Namespace, quotas, observer RBAC, scoped credentials, broker configuration, CoreDNS baseline and Argo installation |
| Argo ownership | Chart service account, services, StatefulSets, migration hook, Deployments, NetworkPolicies and API disruption budget |

The profile needs no cloud account. GitHub continues to host Forge source and
coordinate its existing self-hosted CI. **A GitHub push does not automatically
publish to this local GitOps repository.** Local chart publication is an explicit
operator step; Argo automatically reconciles the resulting Git commit.

The AppProject limits destinations and resource kinds. The Argo controller itself
retains the upstream cluster-level privileges inside this isolated lab cluster;
the project restrictions are not an independent tenant security boundary. There
is no public Argo server, SSO or persistent web UI in this Core installation.

## Reproduce and inspect

Stage `deploy/kubernetes`, `deploy/containers/broker_config.py`, and, for exercises,
`experiments/kubernetes/verify-profile.py`, preserving their repository layout.
The recorded source staging directory is:

```sh
cd ~/.cache/forge-lab/kubernetes/source
python3 deploy/kubernetes/profile.py check
python3 deploy/kubernetes/profile.py bootstrap
python3 deploy/kubernetes/profile.py status
```

`check` renders the real Helm chart and tests seeded unsafe configurations.
`bootstrap` guards host identity, local Docker context, resource headroom and
existing ownership. It verifies downloaded artifacts, reuses the previously
signed/promoted application, checks the ARM64 image identity in containerd,
creates separately scoped credentials, installs Argo and waits for a successful
Git sync. It never binds primary volumes or changes primary application images.

```sh
export KUBECONFIG=$HOME/.cache/forge-lab/kubernetes/kubeconfig
kubectl --context k3d-forge-k8s get nodes
kubectl --context k3d-forge-k8s get pods -A
kubectl --context k3d-forge-k8s -n argocd get applications
kubectl --context k3d-forge-k8s -n forge-k8s get deploy,statefulsets,pvc,networkpolicy
kubectl --context k3d-forge-k8s -n forge-k8s describe resourcequota forge-budget
```

For a temporary browser session on the Mac, forward only to loopback:

```sh
kubectl --context k3d-forge-k8s -n forge-k8s port-forward --address=127.0.0.1 service/api 18081:8081
```

From Gateway, a second terminal can forward that private listener:

```sh
ssh -N -L 127.0.0.1:18081:127.0.0.1:18081 forge-mac
```

Open `http://127.0.0.1:18081`. This HTTP hop stays inside loopback/SSH; it is
separate from the primary storefront's existing trusted private HTTPS.
Stop these temporary forwards with Ctrl+C. No NodePort, LoadBalancer, public
Ingress or new firewall/router rule is needed.

Publish a reviewed chart change with `python3 deploy/kubernetes/profile.py publish`.
The helper refuses to operate on foreign cluster state, retains passwords,
serializes profile mutations and records primary container identities and all
ten primary business tables before/after operations.

## Credentials and retention

The application uses non-root, read-only containers, dropped capabilities,
RuntimeDefault seccomp and no mounted service-account token. API, relay, worker,
broker and migration credentials are separate Kubernetes Secrets. Owner
credentials are absent from API/worker pods. Kubernetes secret encryption is
enabled in K3s. Transport within this single-host profile is not mutual TLS.

The operator directory `~/.cache/forge-lab/kubernetes` is mode 0700. Its kubeconfig,
credential material and receipts are private. **Do not prune this directory or
delete the retained Docker volume as routine cache cleanup.** Secrets and cluster
keys never belong in Git or documentation screenshots. A missing credentials
file with existing application PVCs causes bootstrap to refuse new passwords.
Service URLs use explicit namespace-qualified DNS names; password values remain
unchanged when reconciling the earlier short-name configuration.

Stop/start only the owned node when this profile is unnecessary:

```sh
python3 deploy/kubernetes/profile.py status
docker stop --time 45 k3d-forge-k8s-server-0
docker start k3d-forge-k8s-server-0
```

The node uses `unless-stopped`; the primary Compose containers keep running.
There is deliberately no blanket cluster/volume deletion command here. Local-path
storage requests are scheduling/provisioning declarations, not independent disks,
enforced physical storage quotas, backups or HA.

## Recovery corrections

The first full node restart exposed two real failures. K3s rewrote its packaged
CoreDNS ConfigMap without the `NodeHosts` key injected by k3d, preventing CoreDNS
from mounting. Bootstrap now persists the documented K3s `.skip` marker and owns
a small, pinned CoreDNS configuration without that dependency. RabbitMQ's cookie
became group-readable after volume permission reconciliation; the broker now uses
`OnRootMismatch` and a non-root init container that repairs only that cookie's
mode before startup. The already failed broker pod needed one guarded replacement
against the corrected StatefulSet template; its PVC was retained.

A scratch Go migration process also failed to connect through the short `db`
name after DNS recovery while a namespace-qualified URL succeeded. Credentials
now use explicit service names. Failed Argo hooks require an explicit retry after
repair; bootstrap requests a new operation for the exact reviewed commit when
the previous operation failed. It does not treat Healthy/Synced alone as proof
that migrations succeeded.

Earlier bootstrap corrections retained k3d's image volume for its helper startup,
used reservations within the actual 4 GiB node capacity, and registered the
imported image's canonical repository digest with CRI. Static Git-over-HTTP worked
with Git CLI but failed Argo's ref discovery; the local server now uses the smart
Git protocol. Generated worktree permissions are normalized within the private
operator directory to accommodate Windows SCP source directory modes.

## Acceptance

The real workload has reached Healthy/Synced. Recorded live controls passed RBAC,
restricted admission, quota rejection, allowed/denied network paths, checkout
idempotency, two-attempt payment retry, stock correctness, API pod replacement,
replica drift repair, bad-readiness detection with serving replicas retained,
GitOps repair, and database pod/PVC recovery. Final corrected whole-node recovery
and new-commit delivery are being verified; no full M5 completion claim is made.

Run the controlled exercises only against this separate synthetic profile:

```sh
python3 experiments/kubernetes/verify-profile.py
```

This writes `acceptance.json` only after all cases pass and verifies that all nine
primary container IDs/restart counts and the ten-table primary fingerprint remain
unchanged. It creates synthetic orders and intentionally interrupts Kubernetes
pods/the single node. The earlier failed restart report is retained separately.

## Vendor security findings

The first ARM64 Trivy scan reported these **package occurrences**, not unique CVE
counts. Nothing is suppressed or reclassified as a passing vulnerability gate.

| Pinned component | High | Critical |
| --- | ---: | ---: |
| K3s node image | 46 | 0 |
| Argo CD image, including bundled helper binaries | 120 | 2 |
| Redis image | 21 | 2 |
| BusyBox utility image | 0 | 0 |

Raw scan reports and `scan-summary.json` remain in the private operator directory.
The Argo critical occurrences identify `CVE-2025-68121` in bundled older Go
toolchains; Redis reports `CVE-2026-31789` in OpenSSL packages. Scans are dependency
evidence, not a reachability assessment. These findings need remediation and are
separate from the existing application's signed High/Critical gates. This profile
has not passed a clean add-on vulnerability gate, and not every system image has
been assessed by this four-image scan.

The next slices include vendor remediation, Kubernetes telemetry, progressive
delivery, team environments, admission signature verification, identity/secrets,
and independent host/cluster recovery. Replicas on this one node do not provide
physical host-failure resilience.

## Primary references

[k3d configuration](https://k3d.io/stable/usage/configfile/),
[Argo CD Core](https://argo-cd.readthedocs.io/en/stable/operator-manual/core/),
[K3s secret encryption](https://docs.k3s.io/security/secrets-encryption),
[K3s packaged component ownership and skip files](https://docs.k3s.io/installation/packaged-components),
[Kubernetes security contexts](https://kubernetes.io/docs/tasks/configure-pod-container/security-context/).
