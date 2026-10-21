#!/usr/bin/env python3
"""Prove Ansible convergence, drift repair, boot recovery and a real DB restore.

Runs only against rebuild-vm.py's generated inventory. Requires a verified
synthetic backup and its already accepted application image on Gateway Docker.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
CONTROLLER = Path.home() / ".cache/forge-lab/ansible-controller/bin"


def load_vm():
    spec = importlib.util.spec_from_file_location("rebuild_vm", ROOT / "scripts/rebuild-vm.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def digest(path):
    with Path(path).open("rb") as content:
        return hashlib.file_digest(content, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("backup", type=Path)
    parser.add_argument("--resume", action="store_true", help="Reuse verified bootstrap recaps and immutable inputs after a later test failure")
    args = parser.parse_args()
    vm = load_vm()
    folder, identity = vm.state(args.directory)
    # No caller-supplied remote host or inventory is accepted.
    selected = json.loads((folder / "inventory.json").read_text())
    hosts = selected["all"]["children"]["forge_hosts"]["hosts"]
    if list(hosts) != [identity["hostname"]] or hosts[identity["hostname"]]["ansible_host"] != "127.0.0.1":
        raise RuntimeError("Refusing an inventory that does not identify this local disposable VM")
    backup = args.backup.resolve(strict=True)
    manifest = json.loads((backup / "manifest.json").read_text())
    if not (manifest.get("format") == "forge-postgres-backup-v1" and manifest.get("credentials_included") is False
            and manifest.get("same_host_restore_verified") is True and digest(backup / "database.dump") == manifest["archive_sha256"]):
        raise RuntimeError("Need an intact restore-verified synthetic backup")
    image = manifest["image"]
    if not re.fullmatch(r"sha256:[0-9a-f]{64}", image):
        raise RuntimeError("Backup image must be an immutable SHA256 identity")
    inspected = json.loads(subprocess.check_output(["docker", "image", "inspect", image], text=True))[0]
    if inspected["Id"] != image or inspected["Architecture"] != "amd64" or inspected["Os"] != "linux":
        raise RuntimeError("Matching accepted native AMD64 image is not available locally")
    # Never let in-flight edits mix task definitions and variables. Copy a
    # bounded explicit source set and hash the copied bytes before any apply.
    frozen = folder / "automation-source"
    if not args.resume:
        frozen.mkdir(mode=0o700)
    selected_files = [p for p in (ROOT / "infra/ansible").rglob("*") if p.is_file()]
    selected_files += [ROOT / name for name in (
        "deploy/containers/stack.py", "deploy/containers/broker_config.py", "deploy/containers/observability_config.py",
        "scripts/rebuild-vm.py", "scripts/verify-host-rebuild.py", "scripts/verify-offhost-backup.sh")]
    if args.resume:
        sources = json.loads((folder / "automation-source-manifest.json").read_text())
        for relative, expected in sources.items():
            target = frozen / relative
            if not target.resolve().is_relative_to(frozen.resolve()) or target.is_symlink() or digest(target) != expected:
                raise RuntimeError("Frozen automation changed; resume is not permitted")
    else:
        sources = {}
        for path in selected_files:
            if path.is_symlink() or path.stat().st_size > 1024 * 1024:
                raise RuntimeError("Unexpected automation source input")
            relative = path.relative_to(ROOT)
            target = frozen / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target)
            sources[relative.as_posix()] = digest(target)
        (folder / "automation-source-manifest.json").write_text(json.dumps(sources, indent=2) + "\n")
    env = dict(os.environ, ANSIBLE_CONFIG=str(frozen / "infra/ansible/ansible.cfg"),
               ANSIBLE_NOCOLOR="1", PATH=str(CONTROLLER) + ":" + os.environ["PATH"])
    steps = {}

    def play(name, *extra, fails=False, changes=None):
        command = [str(CONTROLLER / "ansible-playbook"), "-i", str(folder / "inventory.json"),
                   str(frozen / "infra/ansible/site.yml"), "--limit", identity["hostname"], *extra]
        print("Running:", name, flush=True)
        result = subprocess.run(command, env=env, cwd=frozen, capture_output=True, text=True)
        (folder / (name + ".log")).write_text(result.stdout + result.stderr)
        matches = re.findall(r"ok=(\d+)\s+changed=(\d+)\s+unreachable=(\d+)\s+failed=(\d+)", result.stdout)
        if not matches:
            raise RuntimeError(name + " did not produce an Ansible recap; inspect its log")
        ok, changed, unreachable, failed = map(int, matches[-1])
        if unreachable or (fails and (result.returncode == 0 or not failed or changed)) or (not fails and (result.returncode or failed)):
            print((result.stdout + result.stderr)[-4500:], flush=True)
            raise RuntimeError(name + " failed its expected acceptance outcome")
        if changes is not None and changed != changes:
            raise RuntimeError(f"{name}: expected {changes} changed tasks, got {changed}")
        steps[name] = {"ok": ok, "changed": changed, "unreachable": unreachable, "failed": failed,
                       "expected_rejection": fails}
        print(f"PASS: {name} / ok={ok} changed={changed} failed={failed}", flush=True)

    def remote(command):
        return vm.ssh(folder, command, capture_output=True).stdout.strip()

    vm.wait_ready(folder)
    boot_before = remote("cat /proc/sys/kernel/random/boot_id")
    if args.resume:
        for name in ["first-convergence", "second-convergence", "wrong-host-rejection"]:
            log = folder / (name + ".log")
            recaps = re.findall(r"ok=(\d+)\s+changed=(\d+)\s+unreachable=(\d+)\s+failed=(\d+)", log.read_text())
            if not recaps:
                raise RuntimeError("Missing prior bootstrap evidence: " + name)
            ok, changed, unreachable, failed = map(int, recaps[-1])
            rejection = name == "wrong-host-rejection"
            if unreachable or failed != int(rejection) or (name != "first-convergence" and changed):
                raise RuntimeError("Prior bootstrap did not pass; resume refused")
            steps[name] = {"ok": ok, "changed": changed, "unreachable": unreachable, "failed": failed,
                           "expected_rejection": rejection, "reused_log_sha256": digest(log)}
        print("PASS: immutable inputs and original bootstrap/zero-change/rejection recaps verified for resume", flush=True)
    else:
        play("first-convergence")
        play("second-convergence", changes=0)
        play("wrong-host-rejection", "--extra-vars", '{"forge_expected_hostname":"not-this-host"}', fails=True)
    # Five octal digits explicitly clear directory setgid in GNU chmod.
    remote("sudo chmod 00777 /srv/forge/workspaces")
    play("drift-check", "--check", "--tags", "workspace_permissions", changes=1)
    if remote("stat -c %a /srv/forge/workspaces") != "777":
        raise RuntimeError("Check mode modified the seeded drift")
    play("drift-repair", "--tags", "workspace_permissions", changes=1)
    if remote("stat -c %a /srv/forge/workspaces") != "2750":
        raise RuntimeError("Managed directory permission drift was not repaired")
    play("after-repair-convergence", "--tags", "workspace_permissions", changes=0)
    remote("docker info --format '{{.ServerVersion}}'")
    remote("mkdir -p /home/lw/forge-recovery && chmod 700 /home/lw/forge-recovery")
    archive = folder / "accepted-runtime.tar"
    print("Exporting and transferring the matching accepted runtime image", flush=True)
    subprocess.run(["docker", "image", "save", "-o", str(archive), image], check=True)
    files = [archive, backup / "database.dump", backup / "manifest.json", frozen / "scripts/verify-offhost-backup.sh"]
    subprocess.run(["scp", "-F", str(folder / "ssh_config"), *map(str, files), "forge-rebuild:/home/lw/forge-recovery/"], check=True)
    remote_hash = remote("sha256sum /home/lw/forge-recovery/accepted-runtime.tar").split()[0]
    if remote_hash != digest(archive):
        raise RuntimeError("Transferred runtime archive checksum differs")
    remote("docker image load -i /home/lw/forge-recovery/accepted-runtime.tar")
    print("Restoring all business tables and starting the actual API with new credentials", flush=True)
    result = vm.ssh(folder, f"bash /home/lw/forge-recovery/verify-offhost-backup.sh /home/lw/forge-recovery {image}",
                    check=False, capture_output=True)
    (folder / "database-restore.log").write_text(result.stdout + result.stderr)
    if result.returncode:
        print((result.stdout + result.stderr)[-4500:], flush=True)
        raise RuntimeError("Fresh-VM database/API recovery failed")
    path = re.search(r"Evidence:\s+(/home/lw/\.cache/forge-lab/offhost-restore/check-[A-Za-z0-9]+/verified\.json)", result.stdout)
    if not path:
        raise RuntimeError("Missing database recovery evidence")
    recovered = json.loads(remote("cat " + path.group(1)))
    if recovered["fingerprint"] != manifest["fingerprint"] or not recovered["application_ready_with_new_credentials"]:
        raise RuntimeError("Recovered business data/API did not match the source evidence")
    print("PASS: fresh VM restored all ten tables; real API ready with newly generated credentials", flush=True)
    # A clean reboot tests host persistence and tmpfiles; the restore helper
    # intentionally removed only its temporary workload resources beforehand.
    vm.ssh(folder, "sudo systemctl reboot", check=False, capture_output=True)
    vm.wait_ready(folder, previous_boot=boot_before)
    boot_after = remote("cat /proc/sys/kernel/random/boot_id")
    if boot_before == boot_after:
        raise RuntimeError("Expected an actual guest reboot")
    if remote("systemctl is-active docker") != "active" or remote("systemctl is-enabled docker") != "enabled":
        raise RuntimeError("Docker did not recover automatically after reboot")
    if remote("stat -c '%U:%G:%a' /run/forge") != "forge:forge:750":
        raise RuntimeError("Boot-time runtime directory ownership was not recovered")
    play("after-reboot-convergence", changes=0)
    report = {"format": "forge-host-rebuild-acceptance-v1", "checked_at": datetime.now(timezone.utc).isoformat(),
              "guest": identity, "ansible_core": "2.20.1", "ansible_steps": steps,
              "image_archive_sha256": remote_hash, "database_restore": recovered,
              "boot_before": boot_before, "boot_after": boot_after, "docker_recovered_after_reboot": True,
              "source_files": sources, "verification_harness_sha256": digest(Path(__file__)),
              "resumed_after_bootstrap": args.resume, "live_mac_configuration_applied": False,
              "scope": "Fresh AMD64 Ubuntu host baseline and temporary real DB/API recovery; not full ARM64 host/key/cluster recovery"}
    (folder / "verified.json").write_text(json.dumps(report, indent=2) + "\n")
    vm.stop(folder)
    deadline = time.monotonic() + 120
    while vm.running(folder) and time.monotonic() < deadline:
        time.sleep(2)
    if vm.running(folder):
        raise RuntimeError("Clean shutdown not confirmed; inspect the disposable VM")
    report["clean_shutdown_verified"] = True
    (folder / "verified.json").write_text(json.dumps(report, indent=2) + "\n")
    print("PASS: guest reboot recovery, idempotence and final clean shutdown", flush=True)
    print("Evidence:", folder / "verified.json", flush=True)


if __name__ == "__main__":
    main()
