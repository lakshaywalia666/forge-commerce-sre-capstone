#!/usr/bin/env python3
"""Make a local custom-format dump and prove a restore in a separate database.
Only the uniquely named test database is dropped. This is not off-host DR/PITR.
"""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess


def pg(*args, **kwargs):
    return subprocess.run(["runuser", "-u", "postgres", "--", *args], check=True, **kwargs)


def fingerprint(database):
    # Stable row serialization; compare actual restored business rows, not size.
    query = """SELECT jsonb_build_object(
      'products',(SELECT jsonb_agg(to_jsonb(t) ORDER BY id) FROM commerce.products t),
      'inventory',(SELECT jsonb_agg(to_jsonb(t) ORDER BY product_id) FROM commerce.inventory t),
      'orders',(SELECT jsonb_agg(to_jsonb(t) ORDER BY id) FROM commerce.orders t),
      'items',(SELECT jsonb_agg(to_jsonb(t) ORDER BY order_id,product_id) FROM commerce.order_items t),
      'requests',(SELECT jsonb_agg(to_jsonb(t) ORDER BY idempotency_key) FROM commerce.order_requests t),
      'migrations',(SELECT jsonb_agg(to_jsonb(t) ORDER BY version) FROM commerce.schema_migrations t));"""
    result = pg("psql", "-XAt", "--dbname=" + database, "-c", query, stdout=subprocess.PIPE).stdout
    return hashlib.sha256(result).hexdigest()


def main():
    if os.geteuid() != 0:
        raise SystemExit("Run through sudo.")
    profile = Path("/etc/forge/containers/settings.json")
    if profile.exists() and json.loads(profile.read_text())["phase"] == "primary":
        subprocess.run(["/opt/forge/bin/container-stack", "backup"], check=True)
        return
    # Match the dump to a DB snapshot while writes are paused. The service is
    # stopped briefly and restarted even if dump/fingerprint/restore fails.
    active = subprocess.run(["systemctl", "is-active", "--quiet", "forge-commerce"]).returncode == 0
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "_" + secrets.token_hex(4)
    archive = Path("/var/backups/forge") / ("commerce_" + stamp + ".dump")
    target = "forge_restore_" + stamp.lower()
    created = False
    try:
        if active:
            subprocess.run(["systemctl", "stop", "forge-commerce"], check=True)
        before = fingerprint("forge_commerce")
        with open(archive, "xb", opener=lambda path, flags: os.open(path, flags, 0o600)) as output:
            pg("pg_dump", "--format=custom", "--dbname=forge_commerce", stdout=output)
        if active:
            subprocess.run(["systemctl", "start", "forge-commerce"], check=True)
        pg("createdb", target)
        created = True
        with archive.open("rb") as source:
            pg("pg_restore", "--exit-on-error", "--no-owner", "--no-acl", "--dbname=" + target, stdin=source)
        after = fingerprint(target)
        if before != after:
            raise SystemExit("Restored business data differs from the backup snapshot.")
        evidence = {"archive": str(archive), "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(), "business_fingerprint": after, "restore_verified": True, "independent_backup": False, "restored_database": target}
        report = archive.with_suffix(".verified.json")
        with open(report, "x", opener=lambda path, flags: os.open(path, flags, 0o600)) as output:
            json.dump(evidence, output, indent=2)
            output.write("\n")
        print("PASS: custom-format dump restored into a separate temporary database; all business tables match.")
        print("Local archive:", archive)
        print("Off-host backup and PITR are not configured.")
    finally:
        if created:
            pg("dropdb", "--", target)
        if active:
            subprocess.run(["systemctl", "start", "forge-commerce"], check=True)


if __name__ == "__main__":
    main()
