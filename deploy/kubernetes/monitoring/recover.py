#!/usr/bin/env python3
"""Refresh existing monitoring endpoints after Docker changes private addresses.

No downloads, image imports, workload selection, bootstrap, or database writes.
The root-installed timer runs as the existing Docker operator, not as root.
"""
from datetime import datetime, timezone
import importlib.util
import json
import os
from pathlib import Path
import time
import urllib.error

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("forge_topology_monitoring", HERE / "reconcile.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
p = m.p


def datasource(g, settings):
    selected = g.call("/api/datasources/uid/forge-kubernetes")
    p.require(selected.get("jsonData", {}).get("forgeOwner") == m.OWNER and selected["isDefault"] is False,
              "Refuse to modify a foreign or default Grafana data source")
    expected = "http://" + settings["prometheus_node_ip"] + ":30090"
    if selected["url"] == expected:
        return False
    # Preserve existing provisioning, query and exemplar settings.
    selected["url"] = expected
    g.call("/api/datasources/uid/forge-kubernetes", selected, "PUT")
    return True


def fresh(g):
    rows = g.query('up{job=~"kubernetes-.*"}')
    ages = g.query('time() - timestamp(up{job=~"kubernetes-.*"})')
    beats = g.query('time() - max by(service_name)(forge_process_heartbeat_seconds)')
    return (len(rows) == len(ages) == 3 and all(row["value"][1] == "1" for row in rows)
            and all(float(row["value"][1]) < 15 for row in ages) and len(beats) == 3
            and all(float(row["value"][1]) < 20 for row in beats))


def main():
    os.umask(0o077)
    try:
        p.guard()
    except BlockingIOError:
        print("SKIP: another guarded Kubernetes operation is running", flush=True)
        return
    p.owned_node()
    path = p.CACHE / "monitoring-topology.json"
    p.require(path.is_file(), "Monitoring must be bootstrapped before recovery")
    previous = json.loads(path.read_text())
    p.require(previous.get("workload_telemetry_enabled") is True, "Recovery cannot enable workload telemetry")
    before = p.primary()
    settings = m.topology()
    # Network replacement is an operator event; only endpoint churn is automatic.
    p.require(settings["network_id"] == previous["network_id"], "Telemetry network replaced; review ownership manually")
    settings["workload_telemetry_enabled"] = True
    g = m.Grafana()
    changed = settings != previous
    result = None
    if changed:
        print("Detected private endpoint changes; publishing only monitoring address values", flush=True)
        commit = p.publish_topology(settings)
        p.wait_sync(commit)
        result = p.wait_sync(commit, application="forge-monitoring")
    datasource_changed = datasource(g, settings)
    deadline = time.monotonic() + 90
    while True:
        try:
            if fresh(g):
                break
        except (RuntimeError, OSError, urllib.error.URLError):
            pass  # Grafana, kube-proxy, watches and the first scrapes converge.
        p.require(time.monotonic() < deadline, "Monitoring did not recover fresh targets and service heartbeats")
        time.sleep(3)
    p.require(p.primary() == before, "Primary runtime changed during topology recovery")
    # Commit the checkpoint last; a failed transfer/sync/API call is retried.
    p.write(path, settings)
    report = {
        "schema": "forge-monitoring-topology-recovery-v1", "checked_at": datetime.now(timezone.utc).isoformat(),
        "boot_id": Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
        "topology_changed": changed, "datasource_changed": datasource_changed,
        "previous_topology": previous, "topology": settings, "gitops": result,
        "fresh_scrape_targets": 3, "fresh_service_heartbeats": 3, "primary_preserved": True}
    p.write(p.CACHE / "monitoring/topology-recovery.json", report)
    if changed or datasource_changed:
        p.write(p.CACHE / "monitoring/topology-last-change.json", report)
    print("PASS: private endpoints reconciled; three fresh targets and service heartbeats; primary preserved", flush=True)


if __name__ == "__main__":
    main()
