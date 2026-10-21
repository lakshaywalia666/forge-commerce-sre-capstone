# Local CI and artifact trust

The local pipeline runs on Gateway Ubuntu WSL/AMD64 and reaches the office Mac only through `forge-mac` / Tailscale `100.64.68.77`. It creates a private release candidate, not a deployment. No GitHub repository, registry push, hosted runner or cloud account is created by these commands. Acceptance evidence below is completed only after an entire run passes.

## Run it

From the Forge directory on Gateway:

```powershell
.\scripts\ci.cmd
```

The equivalent WSL commands are:

```sh
python3 ci/install-tools.py
python3 ci/run.py
```

The installer checks pinned SHA256 release assets for Cosign 3.1.3, Trivy 0.76.0, Syft 1.55.0, Gitleaks 8.30.1 and OPA 1.21.3, storing executables and binary receipts under `~/.cache/forge-lab/ci-tools`. These pins come from the publishers' GitHub release asset digests, not an arbitrary installer script. This is a bootstrap trust assumption; a checksum from the release authority is not an independent reproducible-build proof.

Each run gets `~/.cache/forge-lab/ci/runs/<unique-id>/`, outside OneDrive. Its copied source snapshot and deterministic source archive have a canonical SHA256 file manifest. Node modules, build outputs, caches, private keys and `.env*` files are excluded. Gitleaks scans the selected source before it enters the build. Snapshot identity is explicitly a file-manifest digest, not a Git commit.

A per-run build argument reruns the unit/race/frontend check stages while allowing dependency caches to remain warm. Runtime image builds may reuse matching BuildKit cache entries. Trivy reads a single-platform OCI layout derived from the verified runtime archive; its multi-image `--input` reader otherwise selected AMD64 despite `--platform linux/arm64`. Syft reads the original archive directly. The runner and verifier check the scan's actual architecture and the SBOM's platform manifest digest. Reports remain bound to the original archive in the signed release.

## Gates and release contents

| Gate | Actual operation |
| --- | --- |
| Source secrets | Gitleaks with redacted findings; findings stop the run |
| Unit/type/build | Isolated Docker build stages: Go race tests, vet, formatting; both React type checks, unit suites and production builds |
| Native integration | Existing real PostgreSQL/RabbitMQ/crash/retry suite on AMD64 and native ARM64 |
| Multi-architecture artifacts | Pinned application Dockerfile produces OCI runtime/test archives for Linux AMD64 and ARM64 |
| Build provenance | BuildKit maximum provenance, SLSA v1 schema, attached to each platform subject |
| Vulnerability gates | Separate Trivy High/Critical checks for each runtime architecture; tool/feed failures stop the run |
| Dependency inventory | Trivy filesystem vulnerability scan of source lockfiles; development-dependency coverage follows the scanner's supported lock formats |
| SBOMs | Per-architecture Syft CycloneDX JSON, bound by signed artifact hashes |
| Release verification policy | OPA denies missing checks, a missing architecture, root runtime user, absent provenance, a different source or an unverified signer |
| Negative controls | Real seeded token detection, failing Go test, denied Docker context-secret copy, policy denials and cryptographic/digest/replay rejections |

The private build environment does not inherit cloud/registry credential variables or an SSH agent. Docker commands use a fresh public-only credential configuration and Gateway's local Unix socket. Build stages receive curated source and public dependencies, without host bind mounts, build secrets or the Docker socket. The CI Dockerfile checks that `/etc/forge`, `/root/.ssh`, the socket and a signing-password variable are absent inside its Go stage. A separate fixture proves `.dockerignore` prevents copying a planted `.env` file. These are scoped checks of this configuration, not a claim that a rootful Docker administrator or malicious Docker daemon cannot access host data. Only trusted operator-owned lab code belongs on these daemons.

ARM64 acceptance transfers the exact OCI archives and verifies their SHA256 values before loading them. It uses new uniquely named disposable networks/containers/volumes, fresh synthetic credentials and no published ports. It does not replace `forge-runtime` containers or their data. A 1.5 GiB minimum free-space check stops the remote exercise without pruning or resizing. Only the two newly transferred archives are deleted after successful acceptance; receipts remain and loaded images are retained.

## Signing and independent verification

The first run creates an encrypted Cosign lab key and a random password under WSL `~/.local/share/forge-ci/signing/`, with a 0700 directory and 0600 key/password. Only the public key is enrolled in `ci/trust/lab.pub`. Existing mismatched or partial key state is refused. Back up that private directory through an appropriate protected key-recovery process; source alone cannot recreate the signing identity. No key is uploaded to the Mac or mounted into a build. Build/test and signing are sequential steps under one trusted operator, not independent security principals or a hardware-backed signer.

`release.json` binds the selected source digest, runtime platform descriptors, BuildKit provenance presence, passed checks, tool lock and every emitted artifact/evidence file's digest. Cosign signs it into `release.sigstore.json`. After eight real trust-rejection controls pass, a separately signed `acceptance.json` binds their results to that release hash. Both signatures are verified before the run updates `~/.cache/forge-lab/ci/latest.json`. The wrong-architecture scan and wrong-subject SBOM fixtures are deliberately re-signed with the lab key: their rejection proves semantic checks operate even when a signature is valid.

This private lab uses a pinned self-managed public key and no public Rekor log, OIDC certificate or signed timestamp. The explicit `--insecure-ignore-tlog` verification option is intentional for this mode. Signatures provide integrity and authentication to the selected key; they do not provide public transparency, an independently trusted build time, revocation policy, freshness or any claimed SLSA assurance level. BuildKit's provenance **schema version** is not a SLSA security level. Sources: [Cosign blob signing](https://docs.sigstore.dev/cosign/signing/signing_with_blobs/), [BuildKit attestations](https://docs.docker.com/build/metadata/attestations/), [Docker build secret boundaries](https://docs.docker.com/build/building/secrets/).

Verify from Gateway WSL using an independently selected expected source digest and the enrolled public key outside the bundle:

```sh
python3 ci/verify.py /home/lw/.cache/forge-lab/ci/runs/<id>/bundle \
  --key ci/trust/lab.pub \
  --expected-source <reviewed-source-manifest-sha256>
```

Do not choose a public key merely because the downloaded bundle supplies it. Do not treat a valid old signature as proof that a release matches today's source; the mandatory expected-source value prevents accepting a different signed snapshot. The verifier checks signature first, then file hashes, source archive inventory/content, OCI descriptor hashes/configuration, per-platform provenance subjects, scan/SBOM content, OPA policy and the signed acceptance receipt. It does not start or deploy the image.

## Learning exercises after a successful run

1. Read `bundle/logs/unit-race-frontend.txt` and the two integration logs. Explain which checks use real dependencies and which tests run without a database.
2. Compare `Metadata.ImageConfig.architecture` in each Trivy image report with its filename. Compare the SBOM's `metadata.component.version` with `release.json`'s corresponding platform digest. Explain why two green scanner exit codes alone did not prove both architectures were scanned.
3. Run verification with a different 64-character expected-source digest. It must reject the otherwise valid signed release. Explain the difference between integrity and accepting the intended source revision.
4. Copy the bundle to a separate disposable directory, modify an artifact there, then verify that copy. Keep the accepted original intact. Inspect the rejection reason rather than changing the verifier to make the fixture pass.
5. In a disposable source copy, make a Go assertion fail and rerun CI. Identify the first failed gate and confirm that no accepted release is produced. Restore the assertion before continuing normal work.

## Status and remaining work

End-to-end acceptance passed on 2026-10-21 for run `20261021T062536Z-8c71bfea`. Go race/vet checks, both frontend type checks/builds and all 14 frontend tests passed. Both complete native PostgreSQL/RabbitMQ/crash/retry suites passed: Gateway AMD64 and office Mac ARM64. Dependency lockfile and both correctly identified runtime architecture reports had zero High/Critical findings. Each architecture's CycloneDX SBOM contains 102 components and identifies the matching manifest.

All eight OPA policy tests, three seeded source/build rejection controls and eight signature/digest/source/report rejection controls passed. The two wrong-report fixtures retained valid lab signatures and were still denied. A complete copy of the bundle was reverified from Windows storage with HTTP(S) proxy settings pointed at a closed loopback port. This is artifact re-verification evidence, not a full disconnected build/deployment claim.

| Identity | Verified value |
| --- | --- |
| Source file-manifest SHA256 | `cd36b64f0696543288e387c17971602d8f96baeebad56c0144e28597e941717c` |
| Signed release JSON SHA256 | `147e4d9320148b5a30e269bae98351bd9ec2ef4f2501ed8825792ce1384d5866` |
| AMD64 runtime manifest | `sha256:68145aa36e201f45c4de4840a8a3ce8dacc158e2bbd11b9dea2d92277168c88f` |
| ARM64 runtime manifest | `sha256:40d07a80e5c506395c6b4025212b8c51fb6cb2272fd2e58a8d6c6beb5f532ae6` |
| Trusted public key file SHA256 | `0dca4032bd86e30f33e65534f4d306405588aadb3fc129b5032e20a21ab547e8` |

Original bundle: `/home/lw/.cache/forge-lab/ci/runs/20261021T062536Z-8c71bfea/bundle`. Verified Windows delivery: `C:\Users\hello\.cache\forge-lab\ci\runs\20261021T062536Z-8c71bfea\bundle`. The signed release contains 27 recorded build/check/transfer steps, the original source archive, both OCI archives, reports and logs. `acceptance.json` plus its separate signature bind the final rejection results. Documentation acceptance notes were written after the captured snapshot; they do not change its recorded identity.

An extra delivery text scan reported nine generic-key detections on public SHA256 values in `release.json` and `source-manifest.json`. Each flagged JSON field was parsed and its value independently matched to the referenced file's actual digest. The raw report and explicit dispositions are `artifact-secret-scan.json` and `delivery-secret-review.json` beside the Windows bundle. The source secret gate itself had zero findings. A post-snapshot comparison confirmed CI Python, policy, Docker and application inputs unchanged; later changes are documentation and Python-cache ignore patterns.

The current live Forge workload was checked separately after the office reboot: Tailscale `100.64.68.77`, office-only DHCP `192.168.1.108`, all nine runtime containers running, four HTTP readiness endpoints responding and zero alerts/failed units. Evidence is `/srv/forge/artifacts/office-reboot-20261021.json`. The release candidate was not promoted over the existing runtime.

The original acceptance run was on demand. Private GitHub push/manual triggers with Gateway execution and an independent Mac patch promotion gate are described in [DELIVERY.md](DELIVERY.md). Untrusted PR execution is excluded. A separately authorized release signer and registry signatures/admission enforcement remain separate work. This does not mark full M4 or any production readiness target complete. Existing upstream monitoring-image findings remain in [OBSERVABILITY.md](OBSERVABILITY.md); scanning the owned application does not clear those vendor images.
