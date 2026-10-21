#!/usr/bin/env python3
"""Scoped incident: one synthetic order, API restart, own DB outage, restore.
Requires the newly configured, dedicated mac-svr native commerce profile.
"""
import json
import os
from pathlib import Path
import socket
import subprocess
import time
import urllib.error
import urllib.request
import uuid

BASE = "http://127.0.0.1:8081"


def request(path, body=None, key=None):
    headers = {"Origin": BASE}
    if body is not None:
        headers["Content-Type"] = "application/json"
        headers["Idempotency-Key"] = key
    req = urllib.request.Request(BASE + path, headers=headers, data=None if body is None else json.dumps(body).encode())
    try:
        with urllib.request.urlopen(req, timeout=15) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, json.load(error)


def ready():
    for _ in range(40):
        try:
            status, data = request("/readyz")
            if status == 200:
                return data
        except (OSError, ValueError):
            pass
        time.sleep(0.5)
    raise RuntimeError("API did not recover readiness")


def require(ok, description):
    if not ok:
        raise RuntimeError(description)
    print("PASS: " + description, flush=True)


def main():
    require(os.geteuid() == 0 and socket.gethostname() == "mac-svr", "correct privileged lab target")
    profile = Path("/etc/forge/containers/settings.json")
    if profile.exists() and json.loads(profile.read_text())["phase"] == "primary":
        raise SystemExit("Native incident retired: containers are primary. Use a separate staging profile for new faults; see docs/CONTAINERS.md.")
    databases = subprocess.check_output(["runuser", "-u", "postgres", "--", "psql", "-XAtqc", "SELECT datname FROM pg_database WHERE NOT datistemplate ORDER BY datname"], text=True).splitlines()
    require(databases == ["forge_commerce", "postgres"], "PostgreSQL cluster contains only the lab database and postgres")
    ready()
    _, catalogue = request("/api/v1/products")
    product = next(item for item in catalogue["products"] if item["available"] > 0)
    key = "mac-acceptance-" + uuid.uuid4().hex
    body = {"items": [{"product_id": product["id"], "quantity": 1}]}
    status, created = request("/api/v1/orders", body, key)
    require(status == 201, "synthetic order committed")
    status, replay = request("/api/v1/orders", body, key)
    require(status == 200 and replay["order"] == created["order"] and replay["idempotency"]["replayed"], "same key replays the exact original order")
    old_instance = request("/healthz")[1]["instance_id"]
    subprocess.run(["systemctl", "restart", "forge-commerce"], check=True)
    ready()
    status, persisted = request("/api/v1/orders/" + created["order"]["id"])
    require(status == 200 and persisted["order"] == created["order"] and request("/healthz")[1]["instance_id"] != old_instance, "real API process restart preserves the order")
    instance = request("/healthz")[1]["instance_id"]
    try:
        subprocess.run(["systemctl", "stop", "postgresql@18-main"], check=True)
        require(request("/healthz")[0] == 200, "liveness remains healthy during the database outage")
        require(request("/readyz")[0] == 503, "readiness reports database outage")
        require(request("/api/v1/orders", body, key)[0] == 503, "writes fail visibly while PostgreSQL is down")
    finally:
        subprocess.run(["systemctl", "start", "postgresql@18-main"], check=True)
        ready()
    require(request("/healthz")[1]["instance_id"] == instance, "same API process recovers after PostgreSQL returns")
    status, recovered = request("/api/v1/orders", body, key)
    require(status == 200 and recovered["order"] == created["order"], "retry after the outage returns the original order")
    _, after = request("/api/v1/products")
    stock = next(item["available"] for item in after["products"] if item["id"] == product["id"])
    require(stock == product["available"] - 1, "all retries and restarts consumed stock exactly once")
    subprocess.run(["/opt/forge/bin/backup-restore"], check=True)
    ready()
    require(request("/api/v1/orders/" + created["order"]["id"])[1]["order"] == created["order"], "order remains available after backup/restore verification")
    evidence = {"release": Path("/srv/forge/current").resolve().name, "order_id": created["order"]["id"], "idempotency_key": key, "one_stock_unit_consumed": True, "api_restart": True, "database_outage_and_recovery": True, "same_host_restore": True, "host_reboot": False, "off_host_disaster_recovery": False}
    report = Path("/srv/forge/artifacts") / ("acceptance-" + uuid.uuid4().hex + ".json")
    report.write_text(json.dumps(evidence, indent=2) + "\n")
    os.chmod(report, 0o640)
    print("Evidence:", report)


if __name__ == "__main__":
    main()
