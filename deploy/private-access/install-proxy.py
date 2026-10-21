#!/usr/bin/env python3
"""Install the reviewed native Caddy profile; all signing stays on the Mac."""
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pwd
import socket
import ssl
import subprocess
import tarfile
import time
import urllib.request

HERE = Path(__file__).resolve().parent
HOME = Path("/var/lib/forge-ingress")
ROOT_CERT = HOME / "caddy/pki/authorities/local/root.crt"
DOMAIN = "mac-svr.tail4b0f9e.ts.net"


def require(value, message):
    if not value:
        raise RuntimeError(message)


def download(url, expected, destination):
    require(not destination.is_symlink(), "Refusing a symlink download target")
    if destination.exists() and hashlib.sha256(destination.read_bytes()).hexdigest() == expected:
        return
    require(url.startswith("https://github.com/caddyserver/caddy/releases/download/"), "Unexpected binary publisher")
    with urllib.request.urlopen(url, timeout=60) as response:
        require(response.url.startswith("https://"), "Non-HTTPS release redirect")
        data = response.read(64 * 1024 * 1024)
    require(hashlib.sha256(data).hexdigest() == expected, "Official release checksum mismatch")
    temporary = destination.with_suffix(".next")
    temporary.write_bytes(data)
    temporary.replace(destination)


def write(path, data, mode):
    require(not path.is_symlink(), "Refusing a symlink configuration target")
    if path.exists() and path.read_bytes() == data:
        return False
    temporary = path.with_name("." + path.name + ".next")
    with temporary.open("xb") as output:
        output.write(data)
    temporary.chmod(mode)
    os.chown(temporary, 0, 0)
    temporary.replace(path)
    return True


def run(*args, **kwargs):
    return subprocess.run(args, check=True, timeout=90, **kwargs)


def install():
    require(os.geteuid() == 0 and socket.gethostname() == "mac-svr" and os.uname().machine == "aarch64",
            "Root installation requires the dedicated ARM64 Mac")
    os.umask(0o077)
    status = json.loads(subprocess.check_output(["tailscale", "status", "--json"]))
    require(status["BackendState"] == "Running" and status["Self"]["DNSName"].rstrip(".") == DOMAIN
            and "100.64.68.77" in status["Self"]["TailscaleIPs"], "Enrolled private node identity differs")
    lock = open("/run/lock/forge-ingress.lock", "a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    require(json.loads(subprocess.check_output(["tailscale", "serve", "status", "--json"])) == {},
            "An existing Tailscale Serve/Funnel configuration needs separate review")
    spec = json.loads((HERE / "caddy.lock.json").read_text())
    cache = Path("/var/cache/forge/caddy") / spec["version"]
    cache.mkdir(parents=True, exist_ok=True, mode=0o700)
    archive, checksums = cache / "caddy.tar.gz", cache / "checksums.txt"
    download(spec["url"], spec["sha256"], archive)
    download(spec["checksums_url"], spec["checksums_sha256"], checksums)
    require(f'{spec["sha256"]}  {spec["url"].rsplit("/", 1)[1]}' in checksums.read_text().splitlines(),
            "Reviewed archive hash does not match the publisher checksum list")
    with tarfile.open(archive) as bundle:
        member = bundle.getmember("caddy")
        require(member.isfile() and member.size < 128 * 1024 * 1024, "Unexpected executable archive member")
        binary = bundle.extractfile(member).read()
    uid = None
    try:
        account = pwd.getpwnam("forge-ingress")
        require(account.pw_uid < 1000 and account.pw_shell == "/usr/sbin/nologin" and account.pw_dir == str(HOME),
                "Refusing to adopt an unrelated ingress account")
        uid = account.pw_uid
    except KeyError:
        run("useradd", "--system", "--user-group", "--home-dir", str(HOME), "--shell", "/usr/sbin/nologin", "forge-ingress")
        uid = pwd.getpwnam("forge-ingress").pw_uid
    for path in (Path("/opt/forge/ingress"), Path("/etc/forge/ingress")):
        require(not path.is_symlink(), "Unexpected ingress directory symlink")
        path.mkdir(parents=True, exist_ok=True, mode=0o755)
    # Only this service account can read the CA's private material.
    require(not HOME.is_symlink(), "Unexpected CA state directory symlink")
    HOME.mkdir(exist_ok=True, mode=0o700)
    os.chown(HOME, uid, pwd.getpwnam("forge-ingress").pw_gid)
    HOME.chmod(0o700)
    executable = Path("/opt/forge/ingress/caddy")
    binary_changed = write(executable, binary, 0o755)
    require(subprocess.check_output([executable, "version"], text=True).startswith("v" + spec["version"] + " "),
            "Installed Caddy reports an unexpected version")
    candidate = cache / "Caddyfile"
    candidate.write_bytes((HERE / "Caddyfile").read_bytes())
    # Validate as the service account, using only its private persistent storage.
    candidate.chmod(0o644)
    # Cache stays root-only; validate a public staged copy in the config folder.
    staged = Path("/etc/forge/ingress/.Caddyfile-validate")
    write(staged, candidate.read_bytes(), 0o644)
    run("runuser", "-u", "forge-ingress", "--", "env", "XDG_DATA_HOME=" + str(HOME), "XDG_CONFIG_HOME=" + str(HOME),
        str(executable), "validate", "--config", str(staged), "--adapter", "caddyfile")
    adapted = json.loads(subprocess.check_output([executable, "adapt", "--config", staged, "--adapter", "caddyfile"], text=True))
    policies = adapted["apps"]["tls"]["automation"]["policies"]
    require(policies and all(p.get("issuers") == [{"module": "internal"}] for p in policies),
            "Only the local certificate issuer may be used")
    target = Path("/etc/forge/ingress/Caddyfile")
    unit = Path("/etc/systemd/system/forge-ingress.service")
    require(not unit.exists() or b"Description=Forge private HTTPS and local certificate authority" in unit.read_bytes(),
            "Refusing to overwrite an unrelated systemd service")
    before = {str(p): p.read_bytes() if p.exists() else None for p in (target, unit)}
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    backup = Path("/var/backups/forge/ingress") / stamp
    backup.mkdir(parents=True, mode=0o700)
    for path, value in before.items():
        if value is not None:
            (backup / Path(path).name).write_bytes(value)
    try:
        config_changed = write(target, staged.read_bytes(), 0o644)
        unit_changed = write(unit, (HERE / "forge-ingress.service").read_bytes(), 0o644)
        run("systemd-analyze", "verify", str(unit))
        if unit_changed:
            run("systemctl", "daemon-reload")
        run("systemctl", "enable", "forge-ingress.service")
        active = subprocess.run(["systemctl", "is-active", "--quiet", "forge-ingress.service"]).returncode == 0
        if active and (config_changed or unit_changed or binary_changed):
            run("systemctl", "restart", "forge-ingress.service")
        else:
            run("systemctl", "start", "forge-ingress.service")
        for attempt in range(30):
            try:
                context = ssl.create_default_context(cafile=str(ROOT_CERT))
                with socket.create_connection(("100.64.68.77", 443), timeout=3) as connection:
                    with context.wrap_socket(connection, server_hostname=DOMAIN) as tls:
                        cert = tls.getpeercert()
                break
            except (OSError, ValueError):
                if attempt == 29:
                    raise
                time.sleep(1)
        public = Path("/srv/forge/artifacts/forge-local-root.crt")
        write(public, ROOT_CERT.read_bytes(), 0o644)
        cert_der = ssl.PEM_cert_to_DER_cert(public.read_text())
        receipt = {"format": "forge-local-ca-v1", "created_at": datetime.now(timezone.utc).isoformat(),
                   "version": spec["version"], "archive_sha256": spec["sha256"], "binary_sha256": hashlib.sha256(binary).hexdigest(),
                   "root_der_sha256": hashlib.sha256(cert_der).hexdigest(), "root_pem_sha256": hashlib.sha256(public.read_bytes()).hexdigest(),
                   "root_certificate": str(public), "leaf_not_after": cert["notAfter"], "issuer": "internal",
                   "public_acme": False, "private_keys_exported": False, "changed": config_changed or unit_changed or binary_changed}
        write(Path("/srv/forge/artifacts/local-ca.json"), (json.dumps(receipt, indent=2) + "\n").encode(), 0o644)
        print(json.dumps(receipt, indent=2))
    except BaseException:
        run("systemctl", "stop", "forge-ingress.service")
        if before[str(unit)] is None:
            run("systemctl", "disable", "forge-ingress.service")
        for path, value in before.items():
            if value is None:
                Path(path).unlink(missing_ok=True)
            else:
                write(Path(path), value, 0o644)
        run("systemctl", "daemon-reload")
        if before[str(unit)] is not None:
            run("systemctl", "start", "forge-ingress.service")
        raise
    finally:
        staged.unlink(missing_ok=True)


if __name__ == "__main__":
    install()
