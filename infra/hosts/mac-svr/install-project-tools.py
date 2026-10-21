#!/usr/bin/env python3
"""Install locked native CLI tools in root-owned version directories.
Only official HTTPS release assets are used. SHA-256 is checked before unpacking
or execution; Python/Go dependencies retain their package-manager trust models.
"""
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import socket
import stat
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile

TOOLS = Path("/opt/forge/tools")
CACHE = Path("/var/cache/forge-tools")
BIN = Path("/usr/local/bin")
ENV = dict(os.environ, PATH="/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_CACHE_DIR="1", npm_config_cache=str(CACHE / "npm"), GOPATH=str(CACHE / "go-path"), GOCACHE=str(CACHE / "go-build"), GOMODCACHE=str(CACHE / "go-mod"), GOTOOLCHAIN="local", GOENV="off", CGO_ENABLED="0")


def run(args, **kwargs):
    print("RUN:", " ".join(str(arg) for arg in args), flush=True)
    subprocess.run([str(arg) for arg in args], check=True, env=ENV, **kwargs)


def safe_name(name):
    if not re.fullmatch(r"[A-Za-z0-9._+-]+", name):
        raise ValueError("Unsafe tool identifier")
    return name


def link(command, target):
    target = target.resolve(strict=True)
    if not target.is_relative_to(TOOLS):
        raise ValueError("Tool executable escaped its installation directory")
    current = BIN / safe_name(command)
    if current.exists() or current.is_symlink():
        if not current.is_symlink() or not current.resolve().is_relative_to(TOOLS):
            raise ValueError("Existing unmanaged command: " + str(current))
    candidate = BIN / (".forge-" + command + "-next")
    if candidate.exists() or candidate.is_symlink():
        candidate.unlink()
    candidate.symlink_to(target)
    candidate.replace(current)


def digest(file):
    with file.open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def download(entry):
    sha = entry["sha256"]
    if not re.fullmatch(r"[a-f0-9]{64}", sha) or not entry["url"].startswith("https://"):
        raise ValueError("Invalid download/checksum metadata")
    target = CACHE / "downloads" / sha
    if target.exists():
        if digest(target) != sha:
            raise ValueError("Cached artifact checksum mismatch")
        return target
    request = urllib.request.Request(entry["url"], headers={"User-Agent": "ForgeLab-setup"})
    part = target.with_suffix(".partial")
    print("DOWNLOAD:", entry["name"], entry["version"], flush=True)
    with urllib.request.urlopen(request, timeout=120) as response, part.open("wb") as output:
        if not response.url.startswith("https://"):
            raise ValueError("Refusing a non-HTTPS redirect")
        shutil.copyfileobj(response, output)
    if digest(part) != sha:
        raise ValueError("Release asset checksum mismatch: " + entry["name"])
    part.replace(target)
    return target


def artifact(entry):
    name, version = safe_name(entry["name"]), safe_name(entry["version"])
    parent = TOOLS / name
    parent.mkdir(parents=True, exist_ok=True)
    destination = parent / version
    if destination.exists():
        if (destination / ".forge-artifact-sha256").read_text().strip() != entry["sha256"]:
            raise ValueError("Installed artifact differs from the lock: " + name)
    else:
        archive = download(entry)
        staging = Path(tempfile.mkdtemp(prefix=".staging-", dir=parent))
        try:
            if entry["format"] == "binary":
                shutil.copyfile(archive, staging / name)
            elif entry["format"] == "tar":
                with tarfile.open(archive) as bundle:
                    bundle.extractall(staging, filter="data")
            elif entry["format"] == "zip":
                with zipfile.ZipFile(archive) as bundle:
                    for info in bundle.infolist():
                        target = staging / info.filename
                        if not target.resolve().is_relative_to(staging) or stat.S_ISLNK(info.external_attr >> 16):
                            raise ValueError("Unsafe ZIP member")
                        if info.is_dir():
                            target.mkdir(parents=True, exist_ok=True)
                        else:
                            target.parent.mkdir(parents=True, exist_ok=True)
                            with bundle.open(info) as source, target.open("wb") as output:
                                shutil.copyfileobj(source, output)
            else:
                raise ValueError("Unknown artifact format")
            (staging / ".forge-artifact-sha256").write_text(entry["sha256"] + "\n")
            staging.chmod(0o755)
            staging.rename(destination)
        finally:
            if staging.exists():
                shutil.rmtree(staging)
    for command, member in (entry["members"] or {name: name}).items():
        target = (destination / member).resolve(strict=True)
        if not target.is_relative_to(destination):
            raise ValueError("Executable escaped its version directory")
        target.chmod(0o755)
        link(command, target)
    print("READY:", name, version, flush=True)


def python_tool(entry):
    name, version = safe_name(entry["name"]), safe_name(entry["version"])
    destination = TOOLS / "python" / name / version
    marker = destination / ".forge-installed"
    if not marker.exists():
        destination.parent.mkdir(parents=True, exist_ok=True)
        run([sys.executable, "-m", "venv", destination])
        run([destination / "bin/python", "-m", "pip", "install", "--no-input", name + "==" + version])
        run([destination / "bin/python", "-m", "pip", "check"])
        frozen = subprocess.check_output([str(destination / "bin/python"), "-m", "pip", "freeze", "--all"], env=ENV, text=True)
        (destination / "resolved-requirements.txt").write_text(frozen)
        marker.write_text(version + "\n")
    link(name, destination / "bin" / name)
    print("READY:", name, version, flush=True)


def main():
    if os.geteuid() != 0 or socket.gethostname() != "mac-svr" or os.uname().machine != "aarch64":
        raise SystemExit("Run through sudo on mac-svr ARM64.")
    # Tool executables/libraries are public, root-owned inputs. A caller's
    # restrictive backup umask must not make them inaccessible to operators.
    os.umask(0o022)
    lockfile = open("/run/lock/forge-project-tools.lock", "w")
    fcntl.flock(lockfile, fcntl.LOCK_EX | fcntl.LOCK_NB)
    lock = json.loads(Path(sys.argv[1]).read_text())
    if lock["target"] != "linux-arm64":
        raise SystemExit("Wrong tool architecture.")
    for directory in (TOOLS, BIN, CACHE, CACHE / "downloads"):
        directory.mkdir(parents=True, exist_ok=True)
    CACHE.chmod(0o700)
    # Promote all verified native tools before running package managers.
    for entry in lock["artifacts"]:
        artifact(entry)
    pnpm = safe_name(lock["pnpm"])
    prefix = TOOLS / "pnpm" / pnpm
    if not (prefix / "bin/pnpm").exists():
        run([BIN / "npm", "install", "--global", "--prefix", prefix, "--ignore-scripts", "--no-audit", "--no-fund", "pnpm@" + pnpm])
    link("pnpm", prefix / "bin/pnpm")
    for entry in lock["go_tools"]:
        destination = TOOLS / safe_name(entry["name"]) / safe_name(entry["version"]) / "bin"
        destination.mkdir(parents=True, exist_ok=True)
        if not (destination / entry["name"]).exists():
            env = dict(ENV, GOBIN=str(destination))
            subprocess.run([str(BIN / "go"), "install", entry["module"] + "@" + entry["version"]], check=True, env=env)
        link(entry["name"], destination / entry["name"])
    for entry in lock["python_tools"]:
        python_tool(entry)
    installed = Path("/etc/forge/tools.lock.json")
    installed.write_text(json.dumps(lock, indent=2) + "\n")
    installed.chmod(0o644)
    print("Project CLI installation complete. Cluster/platform services are separate runtime profiles.", flush=True)


if __name__ == "__main__":
    main()
