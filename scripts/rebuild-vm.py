#!/usr/bin/env python3
"""Disposable AMD64 VM for host automation; run as the Gateway WSL operator.

Only this tool's uniquely named VM is managed. No host directories are shared
with the guest. State, disks, ephemeral SSH keys and logs stay outside source.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import subprocess
import time
import urllib.request

ROOT = Path(__file__).resolve().parents[1]
CACHE = Path.home() / ".cache/forge-lab/rebuild-vm"
LOCK = ROOT / "infra/ansible/cloud-image.lock.json"


def run(args, **kwargs):
    return subprocess.run([str(a) for a in args], check=True, **kwargs)


def digest(path):
    with Path(path).open("rb") as content:
        return hashlib.file_digest(content, "sha256").hexdigest()


def write(path, value, mode=0o600):
    Path(path).write_text(value, encoding="utf-8")
    Path(path).chmod(mode)


def image():
    lock = json.loads(LOCK.read_text())
    base = CACHE / "base"
    base.mkdir(parents=True, exist_ok=True, mode=0o700)
    name = lock["url"].rsplit("/", 1)[1]
    target = base / name
    url = lock["url"].rsplit("/", 1)[0] + "/"
    for filename in (lock["checksum_manifest"], lock["checksum_signature"]):
        with urllib.request.urlopen(url + filename, timeout=60) as response:
            (base / filename).write_bytes(response.read())
    run(["gpgv", "--keyring", lock["trust_keyring"], base / lock["checksum_signature"], base / lock["checksum_manifest"]])
    manifest = next(line.split()[0] for line in (base / lock["checksum_manifest"]).read_text().splitlines()
                    if line.split()[-1].lstrip("*") == name)
    if manifest != lock["sha256"]:
        raise RuntimeError("Signed Ubuntu checksum differs from the reviewed lock")
    if not target.exists():
        pending = target.with_suffix(".part")
        run(["curl", "--fail", "--location", "--retry", "3", "--silent", "--show-error", lock["url"], "--output", pending])
        if digest(pending) != lock["sha256"]:
            raise RuntimeError("Downloaded image checksum differs")
        pending.replace(target)
    if digest(target) != lock["sha256"]:
        raise RuntimeError("Cached image checksum differs")
    return target, lock


def state(folder):
    folder = Path(folder).resolve(strict=True)
    if folder.parent != CACHE.resolve() or not folder.name.startswith("run-"):
        raise RuntimeError("Expected a run directory created by this tool under the operator cache")
    value = json.loads((folder / "state.json").read_text())
    if value.get("format") != "forge-rebuild-vm-v1" or value.get("directory") != str(folder):
        raise RuntimeError("Invalid VM receipt")
    return folder, value


def ssh(folder, *command, check=True, capture_output=False):
    return subprocess.run(["ssh", "-F", str(folder / "ssh_config"), "forge-rebuild", *command],
                          check=check, text=True, capture_output=capture_output)


def wait_ready(folder, timeout=900, previous_boot=None):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = ssh(folder, "test -f /var/lib/cloud/instance/boot-finished && test -x /usr/bin/python3 && cat /proc/sys/kernel/random/boot_id",
                     check=False, capture_output=True)
        if result.returncode == 0 and result.stdout.strip() != previous_boot:
            print("PASS: fresh Ubuntu VM booted; pinned-key SSH and Python ready", flush=True)
            return
        time.sleep(5)
    raise RuntimeError("Guest did not initialize; inspect the run directory's serial.log")


def start():
    if os.geteuid() == 0 or os.uname().machine != "x86_64":
        raise RuntimeError("Run as the non-root Gateway WSL AMD64 operator")
    for command in ("qemu-system-x86_64", "qemu-img", "genisoimage", "ssh-keygen", "gpgv"):
        if not shutil.which(command):
            raise RuntimeError("Missing prerequisite: " + command)
    if shutil.disk_usage(Path.home()).free < 8 * 1024 ** 3:
        raise RuntimeError("Need at least 8 GiB free for the disposable disk and images")
    base, lock = image()
    identity = "forge-rebuild-" + secrets.token_hex(4)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    folder = CACHE / ("run-" + stamp + "-" + identity.rsplit("-", 1)[1])
    folder.mkdir(mode=0o700)
    for name in ("client-key", "host-key"):
        run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", identity, "-f", folder / name])
    public = (folder / "client-key.pub").read_text().strip()
    host_public = (folder / "host-key.pub").read_text().strip()
    host_private = "\n".join("    " + line for line in (folder / "host-key").read_text().splitlines())
    write(folder / "user-data", f"""#cloud-config
hostname: {identity}
manage_etc_hosts: true
disable_root: true
ssh_pwauth: false
users:
  - name: lw
    groups: [adm, sudo]
    shell: /bin/bash
    lock_passwd: true
    sudo: ['ALL=(ALL) NOPASSWD:ALL']
    ssh_authorized_keys:
      - {public}
ssh_keys:
  ed25519_private: |
{host_private}
  ed25519_public: {host_public}
""")
    write(folder / "meta-data", f"instance-id: {identity}\nlocal-hostname: {identity}\n")
    run(["genisoimage", "-quiet", "-output", folder / "seed.iso", "-volid", "cidata", "-joliet", "-rock",
         folder / "user-data", folder / "meta-data"])
    (folder / "seed.iso").chmod(0o600)
    run(["qemu-img", "create", "-q", "-f", "qcow2", "-F", "qcow2", "-b", base, folder / "root.qcow2", "16G"])
    (folder / "root.qcow2").chmod(0o600)
    firmware = Path("/usr/share/OVMF/OVMF_CODE_4M.fd")
    shutil.copyfile("/usr/share/OVMF/OVMF_VARS_4M.fd", folder / "uefi-vars.fd")
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    write(folder / "known_hosts", f"[127.0.0.1]:{port} {' '.join(host_public.split()[:2])}\n")
    write(folder / "ssh_config", f"""Host forge-rebuild
  HostName 127.0.0.1
  Port {port}
  User lw
  IdentityFile {folder / 'client-key'}
  UserKnownHostsFile {folder / 'known_hosts'}
  StrictHostKeyChecking yes
  IdentitiesOnly yes
  BatchMode yes
  ConnectTimeout 8
""")
    value = {"format": "forge-rebuild-vm-v1", "directory": str(folder), "hostname": identity,
             "ssh_port": port, "image_sha256": lock["sha256"], "image_release": lock["release"],
             "memory_mib": 2048, "cpus": 2, "virtual_disk_gib": 16, "acceleration": "tcg"}
    write(folder / "state.json", json.dumps(value, indent=2) + "\n")
    inventory = {"all": {"children": {"forge_hosts": {"hosts": {identity: {
        "ansible_host": "127.0.0.1", "ansible_port": port, "ansible_user": "lw",
        "ansible_ssh_private_key_file": str(folder / "client-key"),
        "ansible_ssh_common_args": f"-o UserKnownHostsFile={folder / 'known_hosts'} -o StrictHostKeyChecking=yes -o IdentitiesOnly=yes",
        "forge_operator": "lw", "forge_disposable": True, "forge_expected_hostname": identity,
        "forge_expected_architecture": "x86_64"}}}}}}
    write(folder / "inventory.json", json.dumps(inventory, indent=2) + "\n")
    run(["qemu-system-x86_64", "-name", identity, "-machine", "q35", "-accel", "tcg,thread=multi", "-cpu", "max",
         "-smp", "2", "-m", "2048", "-display", "none", "-daemonize", "-pidfile", folder / "qemu.pid",
         "-serial", "file:" + str(folder / "serial.log"), "-qmp", "unix:" + str(folder / "qmp.sock") + ",server=on,wait=off",
         "-drive", f"if=pflash,format=raw,readonly=on,file={firmware}",
         "-drive", f"if=pflash,format=raw,file={folder / 'uefi-vars.fd'}",
         "-drive", f"if=virtio,format=qcow2,file={folder / 'root.qcow2'}",
         "-drive", f"if=virtio,format=raw,readonly=on,file={folder / 'seed.iso'}",
         "-netdev", f"user,id=net0,hostfwd=tcp:127.0.0.1:{port}-:22", "-device", "virtio-net-pci,netdev=net0"])
    print("VM directory:", folder, flush=True)
    print("Fresh guest booting under software emulation; no shared host folders or public listeners.", flush=True)
    wait_ready(folder)


def running(folder):
    folder, identity = state(folder)
    try:
        pid = int((folder / "qemu.pid").read_text().strip())
        command = (Path("/proc") / str(pid) / "cmdline").read_bytes().split(b'\0')
        return identity["hostname"].encode() in command and str(folder / "qemu.pid").encode() in command
    except (FileNotFoundError, ProcessLookupError):
        return False


def stop(folder):
    folder, _ = state(folder)
    if not running(folder):
        print("Disposable VM is already stopped.")
        return
    # Minimal images need not run an ACPI power-button handler. Prefer the
    # guest's own clean shutdown; never treat a QMP write as proof of exit.
    result = ssh(folder, "sudo systemctl poweroff", check=False, capture_output=True)
    if result.returncode in (0, 255):
        print("Requested clean guest shutdown; confirm the recorded QEMU process exits.")
        return
    # QMP is unique to this receipt; never kill a guessed or reused PID.
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(15)
        client.connect(str(folder / "qmp.sock"))
        stream = client.makefile("rwb", buffering=0)
        stream.readline()
        stream.write(b'{"execute":"qmp_capabilities"}\n')
        stream.readline()
        stream.write(b'{"execute":"system_powerdown"}\n')
        stream.readline()
    print("Requested clean shutdown of this disposable VM only; disk/evidence retained.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["start", "wait", "ssh", "stop"])
    parser.add_argument("directory", nargs="?")
    parser.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    if args.action == "start":
        start()
        return
    folder, _ = state(args.directory)
    if args.action == "wait":
        wait_ready(folder)
    elif args.action == "ssh":
        ssh(folder, *args.command)
    else:
        stop(folder)


if __name__ == "__main__":
    main()
