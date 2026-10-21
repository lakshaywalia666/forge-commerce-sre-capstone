#!/usr/bin/env python3
"""Read-only checks of the installed host and real Linux workload."""
import json
import os
from pathlib import Path
import pwd
import subprocess
import urllib.request


def require(value, description):
    if not value:
        raise SystemExit("FAIL: " + description)
    print("PASS: " + description)


def main():
    require(os.geteuid() == 0, "verification runs with permission to inspect credentials")
    profile = Path("/etc/forge/containers/settings.json")
    if profile.exists() and json.loads(profile.read_text())["phase"] == "primary":
        for name in ("ssh", "tailscaled", "docker"):
            require(subprocess.run(["systemctl", "is-active", "--quiet", name]).returncode == 0, name + " is active")
        subprocess.run(["/opt/forge/bin/container-stack", "verify"], check=True)
        return
    for directory in ("/srv/forge/releases", "/etc/forge/env", "/var/backups/forge"):
        info = Path(directory).stat()
        require(info.st_uid == 0 and not info.st_mode & 0o022, directory + " is protected against unprivileged writes")
    secret = Path("/etc/forge/env/commerce-database-url").stat()
    require(secret.st_uid == 0 and secret.st_mode & 0o777 == 0o600, "database credential is root-only")
    for name in ("ssh", "tailscaled", "postgresql@18-main", "forge-commerce"):
        require(subprocess.run(["systemctl", "is-active", "--quiet", name]).returncode == 0, name + " is active")
    account = pwd.getpwnam("forge")
    require(account.pw_uid != 0 and account.pw_shell.endswith("nologin"), "application has an unprivileged service account")
    for path, status in (("/healthz", "ok"), ("/readyz", "ready")):
        with urllib.request.urlopen("http://127.0.0.1:8081" + path, timeout=5) as response:
            require(json.load(response)["status"] == status, path + " responds correctly")
    with urllib.request.urlopen("http://127.0.0.1:8081/api/v1/products", timeout=5) as response:
        require(len(json.load(response)["products"]) == 3, "real PostgreSQL catalogue is available")
    with urllib.request.urlopen("http://127.0.0.1:8081/", timeout=5) as response:
        require("<html" in response.read().decode().lower(), "built storefront is served by the Linux service")
    listeners = subprocess.check_output(["ss", "-Hlnt"], text=True).splitlines()
    for port in (8081, 5432):
        addresses = [line.split()[3] for line in listeners if line.split()[3].endswith(":" + str(port))]
        require(addresses and all(address in (f"127.0.0.1:{port}", f"[::1]:{port}") for address in addresses), str(port) + " listens only on loopback")
    unit = subprocess.check_output(["systemctl", "show", "forge-commerce", "-p", "User", "-p", "ProtectSystem", "-p", "NoNewPrivileges", "-p", "MemoryMax"], text=True)
    require("User=forge" in unit and "ProtectSystem=strict" in unit and "NoNewPrivileges=yes" in unit and "MemoryMax=268435456" in unit, "systemd isolation and 256 MiB application budget are applied")
    role = subprocess.check_output(["runuser", "-u", "postgres", "--", "psql", "-XAtqc", "SELECT rolsuper OR rolcreatedb OR rolcreaterole OR rolreplication FROM pg_roles WHERE rolname='forge_app'"], text=True).strip()
    require(role == "f", "API database role has no cluster administration privileges")
    release = Path("/srv/forge/current").resolve(strict=True)
    require(release.parent == Path("/srv/forge/releases") and release.stat().st_uid == 0 and subprocess.run(["runuser", "-u", "forge", "--", "test", "-w", str(release)]).returncode != 0, "service account cannot modify the installed release")
    print("Current release:", Path("/srv/forge/current").resolve().name)


if __name__ == "__main__":
    main()
