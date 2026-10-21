#!/usr/bin/env python3
"""Grow only the dedicated Mac's existing ext4 root LV; never shrink/partition.

Default is inspection. --apply requires a verified synthetic backup export.
Copy that export off host and verify its checksum before applying this tool.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import socket
import subprocess
import urllib.request


def read(*args):
    return subprocess.check_output(args, text=True)


def inventory():
    return {
        "vg": json.loads(read("vgs", "--reportformat", "json", "-o", "vg_name,vg_free_count,pv_count,lv_count"))["report"][0]["vg"],
        "lv": json.loads(read("lvs", "--reportformat", "json", "--units", "b", "--nosuffix", "-o", "lv_name,vg_name,lv_size,segtype"))["report"][0]["lv"],
        "block_devices": json.loads(read("lsblk", "--json", "--bytes", "-o", "NAME,SIZE,TYPE,MOUNTPOINTS")),
        "filesystem_bytes": os.statvfs("/").f_blocks * os.statvfs("/").f_frsize,
        "available_bytes": os.statvfs("/").f_bavail * os.statvfs("/").f_frsize,
        "containers": sorted(read("docker", "ps", "--no-trunc", "--format", "{{.ID}} {{.Names}} {{.Image}}").splitlines()),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--backup", type=Path)
    args = parser.parse_args()
    if os.geteuid() != 0 or socket.gethostname() != "mac-svr" or os.uname().machine != "aarch64":
        raise RuntimeError("Run as root on the dedicated ARM64 mac-svr only")
    if read("findmnt", "-n", "-o", "SOURCE,FSTYPE", "/").split() != ["/dev/mapper/ubuntu--vg-ubuntu--lv", "ext4"]:
        raise RuntimeError("Unexpected root device/filesystem; manual storage review required")
    before = inventory()
    if len(before["vg"]) != 1 or len(before["lv"]) != 1:
        raise RuntimeError("Expected one VG and one LV; refusing a different storage topology")
    vg, lv = before["vg"][0], before["lv"][0]
    if (vg["vg_name"], int(vg["pv_count"]), int(vg["lv_count"]), lv["lv_name"], lv["segtype"]) != ("ubuntu-vg", 1, 1, "ubuntu-lv", "linear"):
        raise RuntimeError("Unexpected LVM layout")
    if not args.apply:
        print(json.dumps({"inspection_only": True, "before": before}, indent=2))
        return
    if args.backup is None:
        raise RuntimeError("--apply needs --backup <verified-export-directory>")
    manifest = json.loads((args.backup / "manifest.json").read_text())
    with (args.backup / "database.dump").open("rb") as archive:
        digest = hashlib.file_digest(archive, "sha256").hexdigest()
    age = datetime.now(timezone.utc) - datetime.fromisoformat(manifest["created_at"])
    if not (manifest.get("format") == "forge-postgres-backup-v1" and manifest.get("source_host") == "mac-svr"
            and manifest.get("same_host_restore_verified") is True and manifest.get("credentials_included") is False
            and digest == manifest.get("archive_sha256") and 0 <= age.total_seconds() <= 86400):
        raise RuntimeError("Need an intact, restore-verified backup from this host within 24 hours")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    saved = Path("/var/backups/forge/storage") / stamp
    saved.mkdir(parents=True, mode=0o700)
    saved.chmod(0o700)
    (saved / "before.json").write_text(json.dumps(before, indent=2) + "\n")
    subprocess.run(["vgcfgbackup", "--file", str(saved / "ubuntu-vg.conf"), "ubuntu-vg"], check=True)
    if int(vg["vg_free_count"]) > 0:
        subprocess.run(["lvextend", "--yes", "-l", "+100%FREE", "/dev/ubuntu-vg/ubuntu-lv"], check=True)
    # Also makes an interrupted LV-only expansion recoverable on a rerun.
    subprocess.run(["resize2fs", "/dev/ubuntu-vg/ubuntu-lv"], check=True)
    after = inventory()
    if int(after["vg"][0]["vg_free_count"]) != 0 or after["filesystem_bytes"] < float(after["lv"][0]["lv_size"]) * 0.95:
        raise RuntimeError("Growth incomplete; inspect the saved metadata and filesystem before retrying")
    if before["containers"] != after["containers"]:
        raise RuntimeError("Container identities changed during storage growth; inspect runtime")
    with urllib.request.urlopen("http://127.0.0.1:8081/readyz", timeout=15) as response:
        if response.status != 200:
            raise RuntimeError("Application readiness failed after growth")
    report = {"format": "forge-root-growth-v1", "checked_at": stamp, "before": before, "after": after,
              "archive_sha256": digest, "backup_fingerprint": manifest["fingerprint"],
              "lvm_metadata_backup": str(saved / "ubuntu-vg.conf"), "application_ready": True,
              "container_identities_preserved": True, "reboot_required_for_growth": False}
    (saved / "after.json").write_text(json.dumps(report, indent=2) + "\n")
    receipt = Path("/srv/forge/artifacts") / f"storage-grow-{stamp}.json"
    receipt.write_text(json.dumps(report, indent=2) + "\n")
    receipt.chmod(0o644)
    print("PASS: root filesystem grown online; container identities retained; application ready")
    print("Evidence:", receipt)
    print(read("df", "-h", "/"), end="")


if __name__ == "__main__":
    main()
