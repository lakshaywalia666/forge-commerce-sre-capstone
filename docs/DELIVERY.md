# GitHub CI and verified patch delivery

Forge uses the private repository [lakshaywalia666/forge](https://github.com/lakshaywalia666/forge). GitHub stores code and coordinates jobs; Gateway Ubuntu WSL executes them. The office Mac receives synthetic application artifacts through `forge-mac`, pinned to Tailscale `100.64.68.77`. Office DHCP is never a cross-site fallback.

GitHub Free supports private repositories and currently documents self-hosted runner execution as free. This workflow uses no hosted runners, artifact uploads, Packages, Codespaces, cloud instances or paid add-ons. Job logs and summaries are private to repository collaborators. Build artifacts and signing keys remain on Gateway. Hardware, electricity and internet still belong to the lab. References: [GitHub plans](https://docs.github.com/en/get-started/learning-about-github/githubs-plans), [Actions billing](https://docs.github.com/en/billing/concepts/product-billing/github-actions).

## Trigger and trust

Only pushes to `main` and manual dispatches on `main` run `.github/workflows/forge-ci.yml`. It selects the `forge-gateway` runner, pins checkout to a full commit, disables persisted checkout credentials, grants read-only workflow permissions and serializes releases. `ci/run.py` also holds a host file lock so a local invocation cannot race the workflow's mutable build tags.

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

Follow the private repository's Actions tab. The summary gives the local bundle path and source/release digests. `~/.cache/forge-lab/ci/latest.json` advances only after every gate and signed acceptance check passes. A green build produces a candidate; deployment is a separate operation.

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

## Acceptance

`ci/test_release_control.py` exercises exact Git binding and rejections, stale-plan rejection before image load, symlink rejection, successful patch selection, candidate health failure with app-only rollback, and recovery from a database-read error after consumers stop. These isolated controller tests do not claim a failed candidate was deliberately deployed live. Real GitHub job and Mac promotion results are added only after completion.

The first real push exposed a stale user-manager group list: interactive WSL shells had the Docker group, but the already-running user systemd manager did not. That job stopped at its first Docker build and produced no accepted release. Installing the official system service as `lw` refreshes group membership without widening Docker socket permissions or restarting unrelated user services.

Acceptance on 2026-10-21 is **partial**: the private repository and official self-hosted runner are installed; a real push of commit `3868274` ran on Gateway. Run `20261021T065843Z-2fb5f713` passed source-secret checks, eight OPA tests, six release-control tests, Go race/vet/frontend checks, native AMD64 integration, both runtime builds, both platform scans and SBOMs. All three dependency/runtime reports contain zero High/Critical findings. The Mac went offline in Tailscale during the runtime archive transfer, so ARM64 acceptance did not complete, the job failed, and no signed release or deployment was produced for this commit. `latest.json` retained the previous fully accepted run.

Before the connection dropped, the Mac verifier installation and official tool digest checks completed, and the existing OPA binary's overly broad permissions were corrected. Live signature-rejection acceptance and actual promotion remain pending. Six isolated controller tests passed, including app-only rollback; a live rollback drill has not been performed. Restore the Mac VM's Tailscale connection, rerun the workflow on the reviewed commit, then exercise rejection/plan/apply against the independently installed verifier. Until then, do not mark delivery complete or assume the storefront tunnel is connected.

A further Gateway check caught the image-store identity distinction: Docker's containerd store exposes the multi-platform index as `Id`, not the native config digest. The planner now binds index, platform manifest, config and root filesystem layer IDs separately and verifies Docker's loaded native selection before deployment. Actual Gateway runtime/test image identity checks and deliberate index/architecture/layer mismatch controls pass. The real signed-bundle planner test also passed and rejected a modified planned image before a Docker load; its database interface was simulated, so this is not live Mac acceptance. Receipt: `/home/lw/.cache/forge-lab/ci/promotion-crypto-20261021.json`.

**The Mac's installed verifier predates this final image-identity correction and must be updated with the reviewed installer before use.** The updated workflow preflights the required Mac connection before starting a new full build. The complete new workflow still needs an online Mac and a successful run/promotion exercise. No deployment has been attempted.
