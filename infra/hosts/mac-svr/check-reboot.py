#!/usr/bin/env python3
"""Record/verify a planned same-VM reboot of the five-service synthetic lab."""
import json
import re
from pathlib import Path
import socket
import subprocess
import sys
import time
import urllib.request

ROOT = Path("/srv/forge/artifacts")
BEFORE = ROOT / "fresh-reboot-baseline.json"
AFTER = ROOT / "fresh-reboot-verified.json"
SERVICES = ["api", "db", "broker", "relay", "worker"]


def get(path):
    with urllib.request.urlopen("http://127.0.0.1:8081" + path, timeout=5) as response:
        return json.load(response)


def snapshot(ids):
    containers = json.loads(subprocess.check_output(["docker", "inspect", *("forge-runtime-" + s + "-1" for s in SERVICES)], text=True))
    if not all(c["State"]["Health"]["Status"] == "healthy" for c in containers):
        raise RuntimeError("Containers are not all healthy yet")
    return {"boot_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip(), "health": get("/healthz"), "ready": get("/readyz"), "products": get("/api/v1/products"), "orders": {i: get("/api/v1/orders/" + i) for i in ids}, "payments": {i: get("/api/v1/orders/" + i + "/payment") for i in ids}, "containers_healthy": True}


def main():
    if socket.gethostname() != "mac-svr" or len(sys.argv) < 2:
        raise SystemExit("Run on mac-svr: before ORDER_ID... | after")
    if sys.argv[1] == "before":
        ids = sys.argv[2:]
        if not ids or any(not re.fullmatch(r"[0-9a-f-]{36}", i) for i in ids):
            raise SystemExit("Supply synthetic order UUIDs to preserve")
        current = snapshot(ids)
        BEFORE.write_text(json.dumps(current, indent=2) + "\n")
        BEFORE.chmod(0o640)
        print("Baseline recorded:", BEFORE, current["boot_id"])
    elif sys.argv[1] == "after":
        before = json.loads(BEFORE.read_text())
        current = None
        for _ in range(40):
            try:
                current = snapshot(before["orders"])
                break
            except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError):
                time.sleep(0.5)
        if current is None:
            raise SystemExit("Application stack did not become healthy")
        assert before["boot_id"] != current["boot_id"], "VM did not reboot"
        assert before["health"]["instance_id"] != current["health"]["instance_id"], "API instance did not restart"
        for key in ("products", "orders", "payments"):
            assert before[key] == current[key], key + " changed across the reboot"
        current.update(automatic_five_service_start=True, order_payment_stock_preserved=True, clean_same_vm_reboot=True)
        AFTER.write_text(json.dumps(current, indent=2) + "\n")
        AFTER.chmod(0o640)
        print("PASS: all five containers automatically healthy; exact orders, payment ledger views and stock preserved.")
        print("Evidence:", AFTER, current["boot_id"])
    else:
        raise SystemExit("Use before or after")


if __name__ == "__main__":
    main()
