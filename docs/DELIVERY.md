# GitHub CI and verified patch delivery

**Latest infrastructure acceptance, office guest reboot recovery:**
`b91e1bcaa1203061cbbc4788a6259e8708128c87` passed full CI run
`20261022T061146Z-c054985d` with 35 recorded checks, both native architectures,
the new topology-publication controls, scans and signed rejection acceptance.
Source is `8cc94faa516105c361515b213cf45e66c5e54c4919310c36f390719729b0fc5a`;
release is `fbe2d47902d2774ff438b0504d0a8e7ed841cc704701164d91d95311542e165e`.
All 47 installed recovery-source files match that commit. The
[live reboot acceptance](INCIDENT-2026-10-22-TOPOLOGY.md) proves the host timer
reconciles changed monitoring addresses through local GitOps. The application
candidate was not promoted; both profiles retain `62fd489`.

**Latest infrastructure candidate, Kubernetes monitoring:**
`79dd886181ba0b8c8d47b2b5e92d0f54d97f6589` passed full run
`20261022T033936Z-988e8762` with 35 recorded checks, both native architectures,
native monitoring configuration/alert/freshness tests, scans and signed rejection
acceptance. Source is `03b408893b253d59c53b1e9c4010ae3d4ee63cb461ac644bf4b729739372ec4d`;
release is `063a65ef23ae62d713ddb7afbe00e0ee26560f1fd16479ed278f98af939d6b5e`.
[Live monitoring evidence](KUBERNETES-MONITORING.md) separately covers controlled
outages, instance identity, trace inspection and node/PVC recovery. No application
candidate was promoted over primary Compose; both profiles retain `62fd489`.

**Earlier Core infrastructure candidate, 22 October:** `19964d0ec067b463a90bb500f015e320e78612ec`
passed full run `20261022T025053Z-0b5c2211`, including both native architectures,
the new add-on archive/recipe controls, scans and signed rejection acceptance.
Source: `1da0982f6b951795098a74e2304c9afe242e5c09b08eb18c0e832be20e97a3f4`;
release: `a734545947da20d858e79aa9e86c0ffb0b4ad6c8bdf7820dffbfb06bfbbd2af4`.
The separately maintained [Core/Redis update](KUBERNETES-ADDONS.md) passed live
acceptance. This application candidate was not promoted over primary Compose;
the derivative add-on has separate local digest/scan controls, not the
application release's signature or independent admission enforcement.

**Kubernetes implementation candidate:** `72a4a6bb8c187003c7cffeb54abb4655db9f7048`
passed full run `20261021T181411Z-6ad91857`. CI transfers its exact snapshotted chart
to the ARM64 test directory, runs real Helm/manifest controls and requires that
gate in candidate OPA policy. This candidate was not promoted over the primary
Compose application. The separate [Kubernetes profile](KUBERNETES.md) reuses the
previously verified `62fd489` runtime; its local Git publication is an explicit
operator action, followed by automatic Argo reconciliation. No Kubernetes
signature-admission or automatic GitHub-to-cluster publication claim is made.

The code is hosted in the private repository [lakshaywalia666/forge-commerce-sre-capstone](https://github.com/lakshaywalia666/forge-commerce-sre-capstone). The recorded acceptance runs used the original private lab repository. In that setup, GitHub coordinated jobs on Gateway Ubuntu WSL. The Mac received synthetic artifacts through `forge-mac`, pinned to Tailscale `100.64.68.77`, whether at home or the office. Use the pinned address even when LAN DHCP changes the local address.

**Latest patch, evening of 21 October:** commit `62fd489384f90933cea5276e47343192df942c09` passed run `20261021T165841Z-ee6db4ef` and promotion `20261021T170431Z-ceb0e1bf`. The API adds one explicit HTTPS origin and startup validation. Both native suites include real TLS checkout/retry/rejection tests. CI also checks ingress guards and exact Compose/runtime monitoring-budget consistency. Source is `7cedefbeeac1f98357df5daba94aa6656d8330a18dd76b999b311137addad25f`, signed release `6d33cc13c3bef54d76e0e1e515647dfc837fac9318606f419a53ad65336159a5`, runtime index `sha256:8a223732970ea810396cc990ba51ba9fa1af9e8fdf81de04b160833f8ad802ba`, ARM64 config `sha256:eae91927f122529f3342bb675215f8e080ea3528b4cddcb87f58e0f347f504f0`. The ten-table fingerprint stays `509ec8cd73bfd48c995772424fa7511b9635d7ed8d132abe5baca8cbff2e83d8`.

The prior `f9f5937` candidate passed CI but its live plan hit an outdated Grafana memory assertion. It selected prior images without restoring the primary DB; rollback verification hit the same stale predicate. The independently installed controller was corrected to exact reviewed memory/CPU budgets and passed full live verification with all containers/settings retained. A fresh signed plan then promoted successfully. The old journal remains preserved; [private-access acceptance](PRIVATE-ACCESS.md#corrections-verified-during-rollout) records the repair and separate operator-configured local CA. Earlier identities below describe the previous deployment.

GitHub Free supports private repositories and currently documents self-hosted runner execution as free. This workflow uses no hosted runners, artifact uploads, Packages, Codespaces, cloud instances or paid add-ons. Job logs and summaries are private to repository collaborators. Build artifacts and signing keys remain on Gateway. Hardware, electricity and internet still belong to the lab. References: [GitHub plans](https://docs.github.com/en/get-started/learning-about-github/githubs-plans), [Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions).

## Trigger and trust

The workflow handles pushes to `main` and manual dispatches, and its release job requires the original repository ID `1427986946`, the expected owner and the `main` ref. The new private repository has a different ID, so its release job is skipped. Enabling automated releases there requires registering the trusted runner with the new repository and updating the repository ID guard.

The release job selects the `forge-gateway` runner, pins checkout to a full commit, disables persisted checkout credentials, grants read-only workflow permissions and serializes releases. `ci/run.py` also holds a host file lock so a local invocation cannot race the workflow's mutable build tags.

The runner resides in WSL `/home/lw/.local/share/forge-ci/github-runner`, outside OneDrive. The official `sudo ./svc.sh install lw` and `sudo ./svc.sh start` install its system service, running as `lw` with current supplementary groups. Use `systemctl status actions.runner.lakshaywalia666-forge.forge-gateway-wsl`. The repository's Gateway unit file is a readable system-unit example, not an additional installed runner. A dedicated SSH deploy key supports operator Git pushes; its private half stays in WSL `~/.ssh`. The account PAT used for bootstrap is not persisted by setup. Runner registration credentials live in its protected runner directory.

This is a trusted single-operator lab. Its runner account has Docker access, the lab signer and Tailscale SSH access; these are not independent security principals. Anyone who can change repository workflow code controls that account. Do not admit untrusted contributors or fork/PR execution to it. Private branch protection and environment approvals are not assumed available on GitHub Free. Production needs separate build/release identities and disposable execution hosts.

Git-triggered releases contain signed `git-source.json`: triggering commit, Git tree/object format and source-manifest SHA256. CI requires a clean checkout and compares every selected source byte with its tracked Git blob after copying the snapshot. Dirty/untracked inputs, the wrong commit and changed snapshot bytes fail. Git commit identity is distinct from the source file-manifest digest. `ci/verify.py` accepts an independent `--expected-commit` as well as the mandatory expected source SHA256.

## Push and inspect

From Gateway WSL in the project checkout:

```sh
git status
git add <reviewed-files>
git commit -m 'Describe the change'
git push origin main
```

Follow the repository's Actions tab. When the release job is enabled and passes, its summary gives the local bundle path and source/release digests. `~/.cache/forge-lab/ci/latest.json` advances after every gate and signed acceptance check passes. A green build produces a candidate. Deployment is a separate operation.

## Install the independent Mac verifier

Review and transfer the installer with `deploy/promotion`, `ci/common.py`, `ci/verify.py`, `ci/trust/lab.pub` and `policies/artifact.rego`, preserving layout. On the Mac:

```sh
sudo python3 <reviewed-source>/deploy/promotion/install.py \
  --expected-key 0dca4032bd86e30f33e65534f4d306405588aadb3fc129b5032e20a21ab547e8
```

It checks the independently selected public-key digest and official ARM64 release checksums, installing root-owned verifier code, policy, public key, Cosign 3.1.3 and OPA 1.21.3 under `/opt/forge/promotion`. `/opt/forge/bin/promote-release` starts isolated Python. Incoming bundle Python and policies are never executed as root. Replacing the trusted installation is a separate operator administration action.

## Plan and apply

Transfer an accepted bundle into a new Mac staging directory through `forge-mac`. Independently select the reviewed source, release and Git commit identities from the successful CI result:

```sh
sudo /opt/forge/bin/promote-release plan <uploaded-bundle> \
  --expected-source <reviewed-source-manifest-sha256> \
  --expected-release <reviewed-release-json-sha256> \
  --expected-commit <reviewed-git-commit>

sudo /opt/forge/bin/promote-release apply <returned-plan-id>
```

Planning copies bounded regular files into a root-owned directory under `/var/lib/forge/promotions`. It verifies release/acceptance signatures, expected identities, file hashes, source archive, OCI descriptors/provenance, scans/SBOMs and OPA policy. It also binds the installed public key, current configuration, applied migration inventory and verified OCI index/native ARM64 manifest/config identities. Planning does not load images, stop containers or change live settings. Failed candidates remain private for diagnosis.

Apply holds the same maintenance lock as `container-stack`, re-verifies the protected candidate and rejects stale/already attempted plans. It loads the verified archives and selects immutable OCI index IDs and verifies the selected ARM64 config and layers. The existing backup helper dumps the DB and proves restoration into a separate temporary database. Consumers stop briefly, their quiesced DB fingerprint is recorded, and only API/relay/worker images are replaced with `--no-deps --pull never --wait`. Database, broker and monitoring containers are retained. Readiness, runtime security checks and the idle lab data fingerprint must pass.

This is a **patch-only, idle-lab** procedure. Source migration names/checksums must exactly equal applied database history; no migration job runs. Schema evolution needs a separate expand/contract procedure. Fingerprint comparison assumes no concurrent checkout traffic and does not prove general production migration correctness. Configuration changes or prior attempts require a new reviewed plan.

On candidate startup/verification failure, stop candidate writers, select the previous immutable app/test index IDs and verify the previous app against the same authoritative database. Never restore a dump over newer writes. A failed rollback records `rollback-needs-repair`. The private plan journal records attempted/deploying/promoted/rolled-back states; a successful promotion exports a credential-free receipt to `/srv/forge/artifacts/promotion-<id>.json`. Abrupt power loss can leave an in-progress journal; inspect it and selected settings before repair/retry. Automatic crash recovery is not implemented.

Root/Docker administrators can bypass this CLI. It is an independently installed delivery gate, not kernel admission, a separate signing authority, registry admission or a claimed SLSA level.

## Acceptance on 2026-10-21

The private GitHub push workflow **succeeded** for commit `cc19c290eb1cc5132c52635b74b990ca48912d7e`, local run `20261021T071101Z-ece95b49`. The runner journal records GitHub job completion as `Succeeded`. Go race/vet/frontend checks, 14 frontend tests, eight OPA tests, six release-control tests, actual loaded-image identity checks, complete native AMD64 and ARM64 PostgreSQL/RabbitMQ/crash/retry suites, both runtime scans/SBOMs, three seeded build/source controls and eight signed artifact/report rejection controls passed. All three dependency/runtime vulnerability reports contain zero High/Critical findings; existing vendor monitoring-image findings remain separately tracked.

| Identity | Accepted value |
| --- | --- |
| Source file-manifest SHA256 | `229d09f532123c7a7951afd2487833b8e4b26fca064cd30d1116896ccf03b0b7` |
| Signed release SHA256 | `a78a9afbf81ecc2113a3f4b99870ecbe9e4492c9902d1323ce07aace07d97c2a` |
| Runtime OCI index | `sha256:72ce2c6fcd43ab684ffb1e04d80b3ee2f7f15d25ce1512823578f05c74e9135a` |
| Native ARM64 runtime config | `sha256:8189799052fbbfda1cd397444da8322f4f08e38c29d21072c4d623d5649de4ad` |
| Promotion plan | `20261021T072352Z-19d2bf14` |
| Preserved database fingerprint | `509ec8cd73bfd48c995772424fa7511b9635d7ed8d132abe5baca8cbff2e83d8` |

The independently updated root-owned Mac verifier rejected an altered release signature with all nine container IDs, settings and API instance unchanged. It then accepted the reviewed source/release/Git identities, matched all applied migration checksums and created a protected plan. Apply ran as a root systemd oneshot independently of the operator SSH session and completed successfully. Its backup was restored into a separate temporary DB before app replacement. Only API/relay/worker containers changed; the six database, broker and monitoring containers retained their IDs. All nine are running, five storefront/readiness checks return 200, and Prometheus reports zero alerts. The database fingerprint is identical before/after: seven orders, seven payments, seven fake charges, three migrations and 12 outbox/inbox records. No database was restored over the primary.

The receipt is `/srv/forge/artifacts/promotion-20261021T072352Z-19d2bf14.json`. Gateway delivery/evidence is `C:\Users\hello\.cache\forge-lab\ci\runs\20261021T071101Z-ece95b49`; its complete Windows bundle copy was independently reverified with the enrolled external public key and the reviewed source/Git identities. The fresh pre-promotion dump was exported without another service stop and copied to Gateway under `.cache/forge-lab/backups/mac-svr/promotion-20261021T072352Z-19d2bf14`, with its SHA256 checked there. Same-host restoration was tested for this fresh dump; the earlier independent Gateway DB/API restore remains separate evidence. Private keys and operational secret files were excluded.

The isolated controller tests exercise stale-plan rejection before loading, symlink rejection, successful patch selection, candidate health failure with app-only rollback and recovery after a quiesced database-read error. A Gateway test also accepted the real prior signed bundle and rejected a modified planned image before any Docker load. These simulated controller paths do not claim a failed candidate was deliberately deployed live. Live rollback and abrupt-power-loss recovery drills remain future work.

## Failures and corrections that were verified

The first push found a stale user systemd group list: interactive WSL shells had Docker membership, but the existing user manager did not. The job stopped at the first Docker build and accepted nothing. The official system service running as `lw` refreshed group membership without widening Docker socket permissions. A later job lost the office Mac connection during transfer; it failed and left `latest.json` pointing to the previous accepted candidate. After Tailscale connectivity returned, the complete workflow passed. Future jobs preflight the required Mac connection.

An actual image-store check caught the distinction between an OCI index, native manifest and config digest. Docker's containerd store exposes the index as `Id`. The corrected planner binds all three plus native filesystem layers and checks Docker's loaded selection; wrong index, architecture and layer controls pass. The corrected verifier is installed on the Mac. An earlier note interpreted OPA's `0777` mode as an unsafe executable permission; it belongs to a root-owned symlink. Its executable target is root-owned `0755` and matches the official release checksum.

The relay made full archive transfer the longest part of this run. Uploaded archives were retained locally for promotion and verified against the signed release, avoiding a second transfer. A content-addressed cache or delta transfer is a useful later optimization. This acceptance completes private push CI and controlled patch promotion, not full M4, production readiness, registry admission, separate release authority or general schema migration automation. Later documentation-only acceptance commits do not change the deployed commit identity above.
