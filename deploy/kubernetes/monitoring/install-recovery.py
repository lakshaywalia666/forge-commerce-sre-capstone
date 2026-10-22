#!/usr/bin/env python3
"""Install a reviewed, root-owned topology reconciler; never reboot the VM."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess

HERE = Path(__file__).resolve().parent
DEST = Path("/opt/forge/kubernetes-topology")


def require(value, message):
    if not value:
        raise RuntimeError(message)


def main():
    require(os.geteuid() == 0 and socket.gethostname() == "mac-svr" and os.uname().machine == "aarch64",
            "Run with sudo only on the Mac Ubuntu ARM64 server")
    require(subprocess.check_output(["tailscale", "ip", "-4"], text=True).strip() == "100.64.68.77", "Wrong server identity")
    source = HERE.parent
    files = {}
    for path in sorted(source.rglob("*")):
        require(not path.is_symlink(), "No links in the installation source")
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        name = path.relative_to(source).as_posix()
        require((not path.name.startswith(".") or path.name == ".dockerignore") and
                path.suffix not in (".key", ".pem", ".pyc"), "Unexpected source file: " + name)
        require(path.stat().st_size <= 8 * 1024**2, "Oversized source file")
        files[name] = path.read_bytes()
    require(files and sum(map(len, files.values())) < 16 * 1024**2, "Unexpected source inventory")
    manifest = {name: hashlib.sha256(body).hexdigest() for name, body in files.items()}
    digest = hashlib.sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    DEST.mkdir(parents=True, exist_ok=True, mode=0o755)
    require(not DEST.is_symlink() and DEST.stat().st_uid == 0, "Unsafe installation root")
    version = DEST / digest
    version.mkdir(exist_ok=True, mode=0o755)
    require(not version.is_symlink() and version.stat().st_uid == 0, "Unsafe version directory")
    for name, body in files.items():
        target = version / name
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o755)
        require(not target.is_symlink(), "Unsafe installation file")
        if target.exists():
            require(target.read_bytes() == body and target.stat().st_uid == 0, "Installed version changed")
        else:
            target.write_bytes(body)
        target.chmod(0o644)
    (version / "installation.json").write_text(json.dumps({"sha256": digest, "files": manifest}, indent=2) + "\n")
    current, temporary = DEST / "current", DEST / "current.new"
    require(not current.exists() or current.is_symlink(), "Refuse to replace a real current directory")
    require(not temporary.exists() and not temporary.is_symlink(), "Unexpected temporary install link")
    temporary.symlink_to(digest)
    temporary.replace(current)
    for name in ("forge-kubernetes-topology.service", "forge-kubernetes-topology.timer"):
        target = Path("/etc/systemd/system") / name
        require(not target.is_symlink(), "Refuse to replace a linked system unit")
        shutil.copyfile(version / "monitoring" / name, target)
        target.chmod(0o644)
    subprocess.run(["systemd-analyze", "verify", "/etc/systemd/system/forge-kubernetes-topology.service",
                    "/etc/systemd/system/forge-kubernetes-topology.timer"], check=True)
    subprocess.run(["systemctl", "daemon-reload"], check=True)
    subprocess.run(["systemctl", "enable", "--now", "forge-kubernetes-topology.timer"], check=True)
    print("Installed root-owned topology recovery version " + digest, flush=True)


if __name__ == "__main__":
    main()
