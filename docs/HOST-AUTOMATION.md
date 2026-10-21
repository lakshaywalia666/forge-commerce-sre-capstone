# Reproducible host baseline and clean-VM recovery

Forge's Ansible profile manages a deliberately bounded Ubuntu 26.04 host baseline. The disposable test uses a real AMD64 VM with its own kernel, systemd, root disk and Docker daemon. The office Mac remains the ARM64 workload host.

## Scope and boundaries

Implemented configuration lives in `infra/ansible`: guarded inventory, service/operator accounts, explicit directory ownership, SSH/journal settings, boot-time runtime directory creation, the signed official Docker repository, exact reviewed Docker package versions and the three container-controller files.

The playbook uses built-in Ansible modules. It refuses an unexpected hostname, architecture, OS, service account or conflicting container engine before host configuration. It does not recursively change data ownership. On a live host, unfamiliar Docker daemon settings require review rather than an automatic overwrite. The `forge` account must remain outside Docker's root-equivalent group; operator `lw` retains the Docker access explicitly authorized for this lab.

This profile does not install every specialist CLI, partition a disk, enroll Tailscale, change a hostname/network/password, replace SSH keys, configure the signing authority or activate/reset the commerce database. `infra/hosts/mac-svr/tools.lock.json` and its existing installer remain the separate specialist CLI profile. The independently installed promotion verifier remains separate from the host baseline.

The disposable recovery exercise restores a transferred synthetic database into a temporary Docker workload, recreates roles with new random credentials and starts the real API. Its scoped cleanup removes that test workload; it does not leave a second long-running commerce deployment. Full ARM64 host/key recovery, persistent workload activation, automation of every specialist tool, PITR, cluster recovery and physical HA remain separate acceptance work.

## Controller setup on Gateway WSL

Source stays in the Forge checkout. Python environments, VM disks, image caches, ephemeral test keys and evidence stay outside OneDrive under `~/.cache/forge-lab`.

The controller requires Python compatible with the pinned Ansible Core 2.20.1; this lab uses Ubuntu's Python 3.14. Install the distribution prerequisites through normal sudo:

```sh
sudo apt-get update
sudo apt-get install --no-install-recommends \
  python3-venv qemu-system-x86 qemu-utils ovmf genisoimage \
  openssh-client gpgv ubuntu-cloudimage-keyring

python3 -m venv ~/.cache/forge-lab/ansible-controller
~/.cache/forge-lab/ansible-controller/bin/pip install \
  -r infra/ansible/controller-requirements.txt
```

The two top-level controller tools are pinned; PyPI resolves their transitive dependencies. Keep `pip freeze` with the run evidence. This is not a hermetic/offline dependency mirror. Ubuntu packages remain distribution-managed; Docker's reviewed exact versions are in `infra/ansible/vars.yml`. If a locked package disappears or a repository key changes, review/update the lock instead of disabling signature/hash validation.

Run from the repository root and select the configuration explicitly because Ansible can ignore automatic configuration discovery in Windows-mounted/world-writable directories:

```sh
export ANSIBLE_CONFIG="$PWD/infra/ansible/ansible.cfg"
export PATH="$HOME/.cache/forge-lab/ansible-controller/bin:$PATH"

ansible-playbook infra/ansible/site.yml --syntax-check
ansible-lint --offline infra/ansible
```

## Inspect the existing Mac

`infra/ansible/inventory.yml` targets the existing pinned `forge-mac` SSH alias over Tailscale. The playbook verifies hostname `mac-svr`, ARM64, Ubuntu 26.04 and systemd before changing configuration. Normal sudo authentication is retained:

```sh
ansible-playbook infra/ansible/site.yml --check --ask-become-pass --limit mac-svr
```

The inventory chooses the existing `/usr/bin/sudo.ws` for this pinned controller. Ubuntu 26.04's default `sudo-rs` produced an unreadable privilege-escalation prompt during the first dry run. Selecting the traditional installed binary fixes compatibility without removing packages, changing system alternatives or granting passwordless sudo. See the [upstream Ansible issue](https://github.com/ansible/ansible/issues/85837).

Check mode predicts changes; it does not prove they were applied. Validate it on a converged host. A completely unconfigured host can lack the accounts, files or executables that later read-only checks need. The disposable acceptance starts with a real apply, then tests check mode and repeat convergence.

For an intentional baseline repair after reviewing the dry run, omit `--check`. Configuration handlers can reload SSH/journald or restart Docker when their managed files change. Preserve access and inspect the selected changes before applying to a serving host. Normal package upgrades and application promotion have their own existing procedures.

## Create and test a separate Ubuntu VM

`scripts/rebuild-vm.py` verifies the reviewed cloud-image SHA256 against Ubuntu's GPG-signed checksum manifest using the distribution's Ubuntu cloud-image keyring. The immutable release URL/digest are in `infra/ansible/cloud-image.lock.json`.

It creates a separate 16 GiB thin-provisioned qcow2 overlay, 2 GiB RAM, two software-emulated CPUs, private NoCloud seed and new ephemeral SSH identities. Only guest SSH is forwarded, to a dynamically selected Gateway WSL loopback port. Guest identity is pinned from the generated bootstrap key; SSH host-key checking stays enabled. No host directory is shared into the guest. The disposable `lw` bootstrap identity has passwordless sudo only inside this isolated guest.

```sh
python3 scripts/rebuild-vm.py start
# Record the printed /home/lw/.cache/forge-lab/rebuild-vm/run-... directory.

python3 scripts/verify-host-rebuild.py \
  /home/lw/.cache/forge-lab/rebuild-vm/run-<printed-id> \
  /mnt/c/Users/hello/.cache/forge-lab/backups/mac-svr/<verified-export>
```

The backup directory must contain `database.dump` and `manifest.json`, include no operational credentials, and match its recorded archive SHA256. The exact accepted application image identified by that manifest must already exist on Gateway Docker with an AMD64 variant. Obtain a new export with the existing `container-stack export-backup` procedure, transfer it over pinned Tailscale SSH and check the copy before testing.

The acceptance script selects only the generated loopback VM inventory. Before applying, it copies an explicit bounded set of automation/controller sources into the private run directory and hashes those copied bytes. All Ansible tasks, variables and helper copies then use that frozen tree, so edits to the working checkout cannot alter an in-flight test. The manifest records source bytes; it is not a signed release or an independent signing authority.

The script records:

1. First provisioning from the clean image.
2. A second apply with zero changed tasks.
3. Rejection of a deliberately wrong expected hostname before configuration changes.
4. A seeded permission defect on `/srv/forge/workspaces`: a targeted `workspace_permissions` check detects it without repairing it; targeted apply restores `2750`; another targeted apply changes nothing. Host/account/engine guards carry the `always` tag and still run.
5. Matching accepted application-image transfer, real PostgreSQL restore, all ten business-table fingerprints and a working API with freshly generated credentials.
6. A real guest reboot, Docker automatic startup, correct `/run/forge` recreation and zero-change convergence afterward.
7. Clean shutdown of this disposable VM only.

Logs and `verified.json` remain in the printed run directory. A failed test stops acceptance and retains its evidence/VM for inspection; it never silently turns a failure green. Minimal guests need not handle a virtual ACPI power button, so shutdown prefers the guest's own `systemctl poweroff`; acceptance confirms that the specifically recorded QEMU process exits. A shutdown request alone is not a successful shutdown result. Inspect a failed guest or request its clean shutdown with:

```sh
python3 scripts/rebuild-vm.py ssh /home/lw/.cache/forge-lab/rebuild-vm/run-<id> 'systemctl --failed'
python3 scripts/rebuild-vm.py stop /home/lw/.cache/forge-lab/rebuild-vm/run-<id>
```

QEMU uses software emulation because Gateway WSL has no verified KVM device. Boot/package/test durations measure this constrained rehearsal; they are not production performance or recovery-time promises. The physical storage consumed by the thin disk and base images still counts against Windows C: capacity. Retained VM state includes ephemeral guest keys and synthetic database contents; keep its directory private and manage retention deliberately.

If a later verification case fails after the original bootstrap, zero-change pass and wrong-host rejection all completed, `verify-host-rebuild.py <same-run> <same-backup> --resume` verifies every frozen input hash and those three successful recaps before repeating the drift/restore/reboot cases. The report binds the reused logs and current verification-harness digest. It does not reuse a failed bootstrap or mark failed cases as passed. A new complete cold-start proof requires a new VM.

One test correction was necessary during development: GNU `chmod 0777` retained a directory's setgid flag, yielding `2777`. Ansible correctly detected the mode defect; the harness's hardcoded expectation incorrectly interpreted that as a check-mode write. The fault command now uses `chmod 00777` to explicitly clear setgid, then checks that dry-run mode leaves that exact fault in place and apply restores `2750`.

## Recorded acceptance — 21 October 2026

The fresh Ubuntu VM `forge-rebuild-79fb3e1d` passed the following checks. The original cold-bootstrap/zero-change/rejection recaps were retained and hash-bound when the corrected permission test resumed against the same immutable inputs; a second cold bootstrap is not claimed for that resumed phase.

| Check | Recorded result |
| --- | --- |
| First configuration from the clean image | 37 successful tasks; 22 changed; no failures |
| Second full configuration | 34 successful tasks; **zero changed**, no failures |
| Wrong expected hostname | Rejected: one deliberate failure, **zero changes** |
| Modified frozen automation | `--resume` rejected the changed digest before SSH/Ansible or guest changes |
| Targeted permission dry run | Seven successful tasks; one predicted change; seeded `0777` remains untouched |
| Targeted permission repair | Seven successful tasks; one change; directory restored to `2750` |
| Repeat after repair | Seven successful tasks; **zero changed** |
| Real database/API recovery | All ten tables match; API ready with new random role credentials |
| Clean guest reboot | Boot ID changed; Docker enabled/active; `/run/forge` correctly recreated |
| Full configuration after reboot | 34 successful tasks; **zero changed**, no failures |
| End of test | Disposable QEMU process exited after clean guest shutdown |
| Existing ARM64 Mac dry run | 34 successful tasks; **zero proposed changes**, no failures; no live baseline applied |

The restored database fingerprint is `509ec8cd73bfd48c995772424fa7511b9635d7ed8d132abe5baca8cbff2e83d8`: seven orders/payments/fake charges, 12 outbox/inbox records, three products/inventory rows and three migrations. Guest boot IDs changed from `5e4e306e-b0c2-44ce-8dde-76593bb9c3b4` to `4e22a343-50ee-4cb6-997e-6f1b6d543ac8`.

Primary receipt and per-case logs: `/home/lw/.cache/forge-lab/rebuild-vm/run-20261021T082437Z-79fb3e1d/verified.json` on Gateway WSL. A public-metadata/log copy is in `C:\Users\hello\.cache\forge-lab\host-automation\rebuild-20261021`; the final Mac dry-run evidence is beside it as `mac-check-final.json` / `.log`. VM seed/private keys remain only in the protected WSL run directory, outside source. Source/configuration manifests and the actual resumed verifier digest are recorded separately in the receipt.

The original mutable-checkout attempt failed before Docker installation and was not accepted. Freezing inputs fixed that reproducibility defect. The corrected same-run permission test proves the intended fault and recovery without concealing the earlier harness error. The separate live Mac storage/data checks below passed. These results complete this bounded host-automation slice, not full M2, ARM64 host/key recovery or production readiness.

## Mac root storage expansion — 21 October 2026

The virtual disk was already **60 GiB**. Its EFI/boot partitions occupied about 3 GiB; the 56.95 GiB LVM physical volume initially assigned only 28.47 GiB to the root LV and left another 28.47 GiB free in `ubuntu-vg`.

The user authorized using that space for the project. `infra/hosts/mac-svr/grow-root.py` guards the exact dedicated ARM64 hostname, mounted ext4 device, one-PV/one-linear-LV topology and a recent intact restore-verified synthetic backup. Default invocation inspects only; `--apply --backup <export-directory>` saves LVM metadata, extends the existing LV into the free extents and grows ext4 online. It never shrinks, repartitions or changes the hypervisor's disk size. An interrupted LV-only extension can finish filesystem growth on a rerun.

Before applying, the backup was restored into a separate temporary database on the Mac, copied to Gateway and SHA256-checked there. The three app consumers paused briefly for a consistent dump and resumed healthy. The growth itself preserved every running container identity and passed application readiness without a reboot.

| Item | Recorded result |
| --- | --- |
| Root LV | 28.47 GiB → 56.95 GiB |
| Filesystem reported by `df -h` | 28 GiB → 56 GiB usable |
| Free root space | 6.1 GiB → 33 GiB at verification |
| VG unallocated extents | 7,289 → 0 |
| Database archive SHA256 | `14b27a1183e5b09a71c2fde81d14440767ac5dac42e4b59eb96fefdf87b02907` |
| Database fingerprint | `509ec8cd73bfd48c995772424fa7511b9635d7ed8d132abe5baca8cbff2e83d8` |

Mac evidence: `/srv/forge/artifacts/storage-grow-20261021T080740Z.json`. Root-only LVM metadata: `/var/backups/forge/storage/20261021T080740Z/ubuntu-vg.conf`. Gateway archive/manifest and copied receipt: `C:\Users\hello\.cache\forge-lab\backups\mac-svr\storage-20261021T080447Z_fcb9ce`.

LVM metadata is not a filesystem/data backup. Capacity is still bounded by the 60 GiB virtual disk and the Mac's physical SSD. Avoid global Docker volume pruning; inspect image/build-cache use and retained verified backups before reclaiming storage.

References: [Ubuntu image release and signed checksums](https://cloud-images.ubuntu.com/minimal/releases/resolute/release-20260908/), [cloud-init NoCloud](https://docs.cloud-init.io/en/latest/reference/datasources/nocloud.html), [Ansible built-in modules](https://docs.ansible.com/projects/ansible-core/2.20/collections/ansible/builtin/index.html), [Ubuntu lvextend manual](https://manpages.ubuntu.com/manpages/resolute/man8/lvextend.8.html), [resize2fs manual](https://manpages.ubuntu.com/manpages/resolute/man8/resize2fs.8.html).
