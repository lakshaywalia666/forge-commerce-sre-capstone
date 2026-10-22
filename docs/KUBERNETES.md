# Local Kubernetes and GitOps profile

Forge Supply now has a separate ARM64 K3s deployment on `mac-svr`. Helm defines
the workload and Argo CD Core reconciles it from a real, local Git repository.
The existing nine-container Compose deployment, its database and private HTTPS
remain separate. This is a learning profile, not a migration of primary data.

**Monitoring update, 22 October:** a separate `forge-observe` namespace now runs
bounded Prometheus, kube-state-metrics and OTel collection. Grafana has a distinct
Kubernetes data source/dashboard; real worker/collector outage, trace and
Prometheus persistence tests passed. See [Kubernetes monitoring](KUBERNETES-MONITORING.md).
The node now hosts 15 expected running pods and four PVCs across the profile.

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

**22 October update:** Core now uses a checksum-locked local derivative and a
newer pinned Redis image. Follow the [add-on build/import steps](KUBERNETES-ADDONS.md)
before bootstrap on a fresh node. A missing or mismatched local Core image blocks
deployment; `prepare` creates the bounded node without installing the workload.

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

The corrected profile passed its recorded acceptance on **21 October 2026**.
The last check completed at `18:17:39 UTC`; Argo reports Healthy/Synced at local
Git commit `3d61ccaf99f09beddf439f92e24452a386b86453`.

| Live exercise | Recorded result |
| --- | --- |
| Observer RBAC | Pod reads allowed; secrets, deployment deletion and exec denied |
| Server admission | Root pod and excess CPU reservations rejected by real admission/quota checks |
| Network boundaries | Verifier-to-API allowed; untrusted-to-API and verifier-to-DB/broker/host SSH denied |
| Real commerce | Synthetic checkout replay preserved one order; stock decremented once; fake payment succeeded in two attempts |
| API pod loss | Deployment replaced the deleted pod |
| Manual replica drift | Argo restored the desired two replicas |
| Faulty readiness rollout | ProgressDeadlineExceeded detected; two old ready replicas served 30 catalogue checks; GitOps restored the desired probe |
| New Git delivery | Candidate `579ea931e8b0570cb35d3742b98b609dcc57b0b7` deployed its revision; baseline returned through commit `3d61ccaf99f09beddf439f92e24452a386b86453` without business-data changes |
| Database pod recreation | Same PVC retained; all ten tables matched |
| Whole K3s node restart | Recovered in an observed 32.37 seconds; all ten tables matched |
| Primary preservation | All nine Compose container IDs/restart counts and the ten-table primary fingerprint remained unchanged |

The Kubernetes data fingerprint after recovery is
`a33a9b5aeb4e22947afe76ef701dc2a8b16a36a6cb07e6007bb6da3d88bca70b`.
The primary fingerprint remains
`509ec8cd73bfd48c995772424fa7511b9635d7ed8d132abe5baca8cbff2e83d8`.
The 32.37-second observation measures one node-restart rehearsal; it is not an
RTO guarantee, capacity result or host-loss/HA demonstration.

A repeat bootstrap preserved **all 12 running pod UIDs and all three PVC UIDs**,
retained the same local Git commit and preserved the primary observation.
[Credential-free evidence and receipt hashes](evidence/kubernetes-2026-10-21.json)
include the CI identity, controlled checks, repeat convergence and scan counts.

The SSH connection was interrupted during the final recovery portion. Completed
controls and Git delivery were preserved in the report; the recovery portion was
resumed with a persistent log, independently guarded primary observation and an
explicit resume marker. The earlier failed restart report was not overwritten
with a fabricated pass. Final `acceptance.json` identifies this resumed sequence.

Implementation commit `72a4a6bb8c187003c7cffeb54abb4655db9f7048` passed complete
GitHub-triggered CI run `20261021T181411Z-6ad91857`: native AMD64/ARM64 suites,
application scans/SBOMs, signatures, rejection controls and the new real Helm/
manifest controls. The source digest is
`7411dd28af8223a1c20a3c9c5bd13a6ce75c7f9ff029b54073b6f326d376c8a1`;
signed release digest is
`a7aef1fe5528af5959dbaeca4a161740675a1a1061ac57f518124fb5fd42c74f`.
OPA now rejects candidate evidence missing or failing the Kubernetes gate.
This candidate was not promoted over primary Compose. Both Kubernetes and primary
continue to run the previously signed/promoted `62fd489` application; cluster
signature admission and an independently authorized signer remain future work.
No full M5 completion claim is made.

Run the controlled exercises only against this separate synthetic profile:

```sh
python3 experiments/kubernetes/verify-profile.py
```

This writes `acceptance.json` only after all cases pass and verifies that all nine
primary container IDs/restart counts and the ten-table primary fingerprint remain
unchanged. It creates synthetic orders and intentionally interrupts Kubernetes
pods/the single node. The earlier failed restart report is retained separately.

## Vendor security findings

The first ARM64 Trivy scan on 21 October reported these **package occurrences**, not unique CVE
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
evidence, not a reachability assessment. This table records the original scan;
the Argo/Redis entries are superseded by the verified remediation below.

On **22 October 2026**, a locally maintained Core derivative rebuilt Argo CD,
Helm and Kustomize with locked security dependency updates and Go 1.27.3. Unused
Git LFS/Pebble helpers were removed from its merged filesystem; this flavour has
no bundled browser UI assets. The derivative and newer pinned Redis image each
passed fresh ARM64 scans with **zero High/Critical findings** before rollout.
No finding was suppressed. The full profile is not clean: the unchanged K3s
image's 46 High occurrences remain tracked from the original scan, and not every
system image has been assessed.

The repeated build matched the reviewed binary/config/manifest outputs. Live
acceptance finished at `02:48:50 UTC`: Core/Redis rolled out, all three live tool
hashes matched, hard Git/Helm refresh succeeded, and Argo repaired deliberate
replica drift in an observed **6.31 seconds**. Every application pod was retained
during the upgrade itself; the later drift test intentionally replaced one API
pod. All three PVC identities and both ten-table fingerprints were preserved;
all nine primary container IDs/restart counts stayed unchanged. Local Git remains
`3d61ccaf99f09beddf439f92e24452a386b86453` because chart content did not change.

See the [build, import and acceptance runbook](KUBERNETES-ADDONS.md) and
[credential-free evidence](evidence/kubernetes-addons-2026-10-22.json).
This operator-controlled derivative has no independent signature/admission or
complete upstream regression-suite claim. Seeded OCI tampering and recipe/output
consistency tests now run inside the existing required Kubernetes CI gate.

The next slices include remaining node-image remediation, progressive
delivery, team environments, admission signature verification, identity/secrets,
and independent host/cluster recovery. Replicas on this one node do not provide
physical host-failure resilience.

## Primary references

[k3d configuration](https://k3d.io/stable/usage/configfile/),
[Argo CD Core](https://argo-cd.readthedocs.io/en/stable/operator-manual/core/),
[K3s secret encryption](https://docs.k3s.io/security/secrets-encryption),
[K3s packaged component ownership and skip files](https://docs.k3s.io/installation/packaged-components),
[Kubernetes security contexts](https://kubernetes.io/docs/tasks/configure-pod-container/security-context/).
