#!/usr/bin/env python3
"""Privileged initialization: peer-authenticated postgres, restricted API role.
No database owner password is created or given to the application.
"""
import os
from pathlib import Path
import re
import secrets
import subprocess
import sys
from urllib.parse import urlparse


def main():
    if os.geteuid() != 0:
        raise SystemExit("Run as root.")
    release = Path(sys.argv[1]).resolve(strict=True)
    if release.parent != Path("/srv/forge/releases"):
        raise SystemExit("Expected a trusted installed release.")
    secret = Path("/etc/forge/env/commerce-database-url")
    if not secret.exists():
        # Do not invent replacement credentials for an existing database.
        exists = subprocess.check_output(["runuser", "-u", "postgres", "--", "psql", "-XAtqc", "SELECT 1 FROM pg_database WHERE datname='forge_commerce'"]).strip()
        if exists:
            raise SystemExit("Database exists but its credential file is missing; recover it before proceeding.")
        password = secrets.token_hex(32)
        with open(secret, "x", opener=lambda path, flags: os.open(path, flags, 0o600)) as output:
            output.write(f"postgresql://forge_app:{password}@127.0.0.1:5432/forge_commerce?sslmode=disable\n")
    url = secret.read_text().strip()
    parsed = urlparse(url)
    if (parsed.username, parsed.hostname, parsed.port, parsed.path) != ("forge_app", "127.0.0.1", 5432, "/forge_commerce") or not re.fullmatch(r"[0-9a-f]{64}", parsed.password or ""):
        raise SystemExit("Invalid credential file; preserve it and inspect locally.")
    os.chmod(secret, 0o600)
    exists = subprocess.check_output(["runuser", "-u", "postgres", "--", "psql", "-XAtqc", "SELECT 1 FROM pg_database WHERE datname='forge_commerce'"]).strip()
    if not exists:
        subprocess.run(["runuser", "-u", "postgres", "--", "createdb", "--owner=postgres", "forge_commerce"], check=True)
    # Environment, not process arguments. runuser retains these two variables.
    env = dict(os.environ, COMMERCE_ADMIN_DATABASE_URL="postgresql:///forge_commerce?host=/var/run/postgresql", COMMERCE_APP_PASSWORD=parsed.password)
    subprocess.run(["runuser", "-u", "postgres", "--", str(release / "commerce-db")], env=env, check=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, subprocess.CalledProcessError):
        # Driver/connection errors must never echo a URL/password.
        raise SystemExit("Database setup failed; inspect service state and credential permissions.")
