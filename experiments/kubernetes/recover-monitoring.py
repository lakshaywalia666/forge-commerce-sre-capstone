#!/usr/bin/env python3
"""Restart only the owned K3s Docker node; verify data and fresh telemetry.

This is one node restart in one physical failure domain, not HA or host-loss DR.
"""
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import time

ROOT = Path(__file__).resolve().parents[2]
def load(name, file):
    spec = importlib.util.spec_from_file_location(name, file)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result
m = load("forge_monitoring_recovery", ROOT / "deploy/kubernetes/monitoring/reconcile.py")
v = load("forge_workload_recovery", ROOT / "experiments/kubernetes/verify-profile.py")
p = m.p


def pvc_uids():
    return {ns: {o["metadata"]["name"]: o["metadata"]["uid"] for o in p.get("pvc", namespace=ns)["items"]}
            for ns in (p.CLUSTER, "argocd", m.NAMESPACE)}


def ready():
    pods = [o for ns in (p.CLUSTER, "argocd", "kube-system", m.NAMESPACE) for o in p.get("pods", namespace=ns)["items"]
            if not o["metadata"].get("deletionTimestamp")]
    return len(pods) == 15 and all(o["status"]["phase"] == "Running" and
           any(c["type"] == "Ready" and c["status"] == "True" for c in o["status"].get("conditions", [])) for o in pods)


def main():
    p.os.umask(0o077)
    p.guard()
    p.owned_node()
    p.require(ready(), "All 15 expected pods must be ready before the exercise")
    before, data, pvcs = p.primary(), v.db_fingerprint(), pvc_uids()
    report = {"schema": "forge-monitoring-node-recovery-v1", "started_at": datetime.now(timezone.utc).isoformat(), "passed": False}
    try:
        started = time.monotonic()
        p.run(["docker", "restart", "--time", "45", p.NODE], timeout=90)
        v.wait(lambda: p.k("--request-timeout=5s", "get", "--raw=/readyz", check=False).returncode == 0, 150)
        v.wait(ready, 180)
        p.wait_sync()
        p.wait_sync(application="forge-monitoring")
        g = m.Grafana()
        def fresh():
            up = g.query('up{job=~"kubernetes-.*"}')
            ages = g.query('time() - timestamp(up{job=~"kubernetes-.*"})')
            beats = g.query('time() - max by(service_name)(forge_process_heartbeat_seconds)')
            return (len(up) == 3 and all(o["value"][1] == "1" for o in up) and len(ages) == 3 and
                    all(float(o["value"][1]) < 15 for o in ages) and len(beats) == 3 and all(float(o["value"][1]) < 20 for o in beats))
        v.wait(fresh, 120)
        ready_expression = next(panel["targets"][0]["expr"] for panel in json.loads((m.HERE / "dashboard.json").read_text())["panels"]
                                if panel["title"] == "Ready workload pods")
        def count_converged():
            rows = g.query(ready_expression)
            return len(rows) == 1 and rows[0]["value"][1] == "6"
        v.wait(count_converged, 30)  # Allow the watch/cache and scrape to observe Ready transitions.
        with v.forward():
            p.require(v.request("/api/v1/products")[0] == 200, "Recovered API cannot serve catalogue")
        p.require(v.db_fingerprint() == data and pvc_uids() == pvcs, "Business data or PVC identities changed")
        p.require(p.primary() == before, "Primary Compose changed")
        p.owned_node()
        report.update(passed=True, seconds_observed=round(time.monotonic() - started, 2), primary_preserved=True,
                      kubernetes_database_sha256=data, pvc_uids=pvcs, ready_pods=15, fresh_scrape_targets=3, fresh_service_heartbeats=3,
                      dashboard_ready_workload_pods=6)
        print("PASS: 15 pods, fresh Kubernetes metrics and application heartbeats recovered; four PVCs and both databases preserved", flush=True)
    finally:
        report["finished_at"] = datetime.now(timezone.utc).isoformat()
        report["primary_preserved"] = p.primary() == before
        identity = report["started_at"].replace(":", "").replace("+", "-")
        p.write(p.CACHE / "monitoring" / ("node-recovery-" + identity + ".json"), report)
        if report["passed"]:
            p.write(p.CACHE / "monitoring/node-recovery.json", report)


if __name__ == "__main__":
    main()
