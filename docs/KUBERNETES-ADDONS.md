# Kubernetes add-on security maintenance

The lab maintains an ARM64-only Argo CD **Core derivative**, built from locked
upstream source and a digest-selected vendor base. Redis uses a newer,
digest-selected vendor image. These are separate from the signed Forge
application release and its promotion mechanism.

## What changed

The original Argo image contained vulnerable Go dependencies and helper binaries.
The derivative rebuilds Argo CD 3.5.6, Helm 4.3.1 and Kustomize 5.8.3 using the
reviewed Go 1.27.3 toolchain and checked-in patched module manifests. Source
archives have fixed commits and SHA256 checksums. Git LFS and Pebble are removed
from the merged container filesystem because this profile uses neither feature.

This flavour contains no built browser UI assets. Use it for this Core/local Git
profile only; it is not a drop-in replacement for the complete vendor image.
Forge Supply and Grafana keep their existing interfaces. Older helper bytes
still exist in inherited OCI layers: removing a file is not erasing its base
layer, and a merged-filesystem vulnerability scan is not an artifact sanitization
or runtime reachability assessment.

All outputs are local. There is no public image push, cloud dependency, severity
override, ignored finding or scanner exclusion. Add-on receipts and digest locks
are operator-controlled evidence, not independently signed attestations or
Kubernetes admission enforcement.

## Build, inspect and import

Run on the verified `mac-svr` Ubuntu ARM64 VM, as `lw`, from the staged Forge
source directory. Docker access remains root-equivalent. The helper refuses a
different host, remote Docker daemon, unrelated node or insufficient disk space.

```sh
# Check the reviewed source and output locks without touching the runtime.
python3 deploy/kubernetes/profile.py check

# Rebuild and scan; require binary/config/manifest digests to match outputs.lock.
python3 deploy/kubernetes/addons.py build

# For a fresh lab only: create the bounded node before importing add-ons.
python3 deploy/kubernetes/profile.py prepare

# Fresh scan, verified archive import and CRI platform identity check.
# This command does not update any Deployment or StatefulSet.
python3 deploy/kubernetes/addons.py install

# Complete bootstrap of a fresh profile, including its synthetic workload.
python3 deploy/kubernetes/profile.py bootstrap
```

`inputs.lock.json` and `patches/*.go.mod`/`*.go.sum` describe build inputs.
`outputs.lock.json` binds the recipe, three binary hashes, platform manifest and
config. `tools.lock.json` must select that exact Argo output. Argo workloads use
`imagePullPolicy: Never`, so a missing local image cannot silently fall back to a
registry pull. Redis remains a digest-selected vendor pull.

For an intentional recipe change, update source/checksum/module pins, then use
`addons.py build --record` to generate candidate output pins. Review the diff,
update `tools.lock.json`, run the controls and import. `--record` deploys nothing.
The checked-in patched modules prevent the build from silently resolving newer
dependency versions. A newer Go patch requires an intentional recipe update.

The builder extracts only regular source files and directories, omitting upstream
symlink test fixtures. It does not run the complete upstream test suites. It
builds natively with bounded Go concurrency, constructs an allowlisted Docker
context, validates every OCI blob/descriptor, scans the selected ARM64 filesystem
and generates a manifest-bound CycloneDX SBOM. Archive checks reject traversal,
links/devices, duplicate files, corrupt blobs, wrong descriptor lengths, multiple
platforms, unexpected architecture and root image users.

Public source/build/scan artifacts remain under
`~/.cache/forge-lab/kubernetes/addons/<recipe-sha256>/`, protected by the operator's
private cache. They contain no project credentials. Repeat build agreement is
evidence on this host/toolchain; independently reproduced builds on another
machine have not been demonstrated. BuildKit provenance is disabled for these
local derivative images; the signed application pipeline retains its own
separate provenance and trust checks.

## Prove the live update

```sh
python3 experiments/kubernetes/verify-addons.py
```

This is a mutating lab exercise, not a read-only health check. It freshly scans
both candidates before rolling out Core and Redis, republishes the allowlisted
chart, checks all three live binary hashes, verifies Redis's resolved ARM64
config against the scan, forces a hard Git/Helm refresh and changes the API
replica count from two to one. Argo must restore two healthy replicas.

The upgrade must preserve every application pod until the intentional drift
exercise. Across the whole sequence, all ten Kubernetes business tables and all
three PVC identities must match; all nine primary Compose container identities,
restart counts and ten-table primary fingerprint must remain unchanged. Failed
runs retain timestamped reports; only a successful run updates the latest
acceptance file. Raw reports remain in the private `remediation` cache.

Git publication copies only `Chart.yaml`, `values.yaml` and `templates/`.
Operator scripts, module patches, build inputs and output locks are excluded
from the local chart repository. The existing required CI Kubernetes gate also
runs seeded archive-tampering tests and checks recipe/output/image consistency;
it does not rebuild these add-ons as part of every application release.

## Recorded acceptance: 22 October 2026

The live update passed at `02:48:50 UTC`. Deliberate replica drift repaired in
6.31 seconds; both ten-table fingerprints and all three PVC identities matched.
A subsequent bootstrap preserved all 12 pod UIDs and all three PVC UIDs.

Implementation `19964d0ec067b463a90bb500f015e320e78612ec` passed full CI run
`20261022T025053Z-0b5c2211`: 34 recorded checks, both native architectures,
scans/SBOMs, the Kubernetes/add-on controls, signatures and rejection tests.
The source digest is `1da0982f6b951795098a74e2304c9afe242e5c09b08eb18c0e832be20e97a3f4`;
signed release digest is `a734545947da20d858e79aa9e86c0ffb0b4ad6c8bdf7820dffbfb06bfbbd2af4`.
The application candidate was not promoted over the existing `62fd489` runtime.

The derivative OCI archive, build receipt, latest live acceptance, output lock,
fresh scan and SBOM were also copied to Gateway outside OneDrive under
`%USERPROFILE%\.cache\forge-lab\kubernetes-addons\<recipe-sha256>`.
The archive SHA256 is `19886513c77aa28001733b0b2ddef273b9ee28680845a424ab3d08e237416bcc`;
archive/scan/SBOM checksums were verified on Gateway. This is an off-host artifact
copy, not a demonstrated full host restore. The latest acceptance identifies the
fresh scan/SBOM; the build receipt records its earlier build-time scan.

[Public evidence](evidence/kubernetes-addons-2026-10-22.json) records these results
without operational credentials.

## Remaining work

K3s node-image findings remain tracked in the [Kubernetes runbook](KUBERNETES.md).
The node engine has not been replaced or rebuilt by this change. Other system
images, runtime exploitability, independent signing/admission, full upstream
regression suites and physical host recovery remain separate work. The next
runtime slice, [Kubernetes telemetry in Grafana](KUBERNETES-MONITORING.md), now has
its own recorded acceptance. Team environments and progressive delivery remain.

## Upstream references

[Argo custom tool images](https://argo-cd.readthedocs.io/en/stable/operator-manual/custom_tools/),
[Argo CD Core](https://argo-cd.readthedocs.io/en/stable/operator-manual/core/),
[Argo Helm integration](https://argo-cd.readthedocs.io/en/stable/user-guide/helm/),
[Trivy image scanning](https://trivy.dev/latest/docs/target/container_image/).
