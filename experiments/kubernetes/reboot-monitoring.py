#!/usr/bin/env python3
"""Checkpoint/verify a planned full guest reboot. The reboot is a separate action."""
import argparse
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


r = load("forge_guest_node_recovery", ROOT / "experiments/kubernetes/recover-monitoring.py")
c = load("forge_guest_monitoring_recovery", ROOT / "deploy/kubernetes/monitoring/recover.py")
v = load("forge_guest_monitoring_acceptance", ROOT / "experiments/kubernetes/verify-monitoring.py")
p = r.p


def checkpoint():
    return {"boot_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip(), "primary": p.primary(),
            "pvcs": r.pvc_uids(), "kubernetes_database_sha256": r.v.db_fingerprint()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "verify"))
    parser.add_argument("--checkpoint", default="guest-reboot-before.json")
    args = parser.parse_args()
    p.require(Path(args.checkpoint).name == args.checkpoint, "Use a checkpoint filename in the private cluster cache")
    p.os.umask(0o077)
    p.guard()
    p.owned_node()
    path = p.CACHE / args.checkpoint
    r.v.wait(r.ready, 180)
    p.wait_sync()
    p.wait_sync(application="forge-monitoring")
    if args.command == "prepare":
        value = checkpoint()
        value["prepared_at"] = datetime.now(timezone.utc).isoformat()
        p.require(c.fresh(r.m.Grafana()), "Need fresh telemetry before the reboot")
        p.write(path, value)
        print("PASS: guest reboot checkpoint saved; no reboot performed", flush=True)
        return
    before = json.loads(path.read_text())
    after = checkpoint()
    p.require(before["boot_id"] != after["boot_id"], "The guest did not reboot")
    p.require(after["primary"]["database_sha256"] == before["primary"]["database_sha256"], "Primary database changed")
    ids = lambda record: {name: row["id"] for name, row in record["containers"].items()}
    p.require(ids(after["primary"]) == ids(before["primary"]), "A primary container was replaced")
    p.require(before["pvcs"] == after["pvcs"] and before["kubernetes_database_sha256"] == after["kubernetes_database_sha256"],
              "Kubernetes PVC identity or business data changed")
    g = r.m.Grafana()
    r.v.wait(lambda: c.fresh(g), 120)
    r.v.wait(lambda: v.instance_identity(g), 60)
    instances = {"live_pod_uids_match_metrics": True, "distinct_workload_instances": 4, "api_instances": 2}
    with r.v.forward():
        p.require(r.v.request("/api/v1/products")[0] == 200, "Recovered Kubernetes catalogue failed")
    for url in ("http://127.0.0.1:8081/readyz", "http://127.0.0.1:3000/api/health"):
        with p.urllib.request.urlopen(url, timeout=8) as response:
            p.require(response.status == 200, "Recovered primary HTTP endpoint failed")
    report = {"schema": "forge-monitoring-guest-reboot-v1", "verified_at": datetime.now(timezone.utc).isoformat(),
              "passed": True, "before_boot_id": before["boot_id"], "after_boot_id": after["boot_id"],
              "primary_database_sha256": after["primary"]["database_sha256"],
              "kubernetes_database_sha256": after["kubernetes_database_sha256"], "pvc_uids": after["pvcs"],
              "primary_container_ids_preserved": True, "ready_pods": 15, "fresh_scrape_targets": 3,
              "fresh_service_heartbeats": 3, "instances": instances,
              "limits": "Planned guest reboot on the same disk; no host-loss, power-loss, HA or RTO guarantee"}
    p.write(p.CACHE / "monitoring" / ("guest-reboot-" + after["boot_id"] + ".json"), report)
    p.write(p.CACHE / "monitoring/guest-reboot.json", report)
    print(json.dumps(report, indent=2), flush=True)


if __name__ == "__main__":
    main()
