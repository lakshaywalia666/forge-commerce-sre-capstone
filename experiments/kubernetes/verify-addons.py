#!/usr/bin/env python3
"""Roll out reviewed Core add-ons and prove live reconciliation, preserving data.

Only the owned synthetic cluster is changed. One API replica is temporarily
removed to verify Argo self-healing. Failed evidence remains a failed report.
"""
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
from pathlib import Path
import time

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("forge_addon_acceptance", ROOT / "deploy/kubernetes/addons.py")
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)
p = a.p


def database():
    parts = []
    for table in p.TABLES:
        parts.extend(["'" + table + "'", "(SELECT jsonb_agg(row ORDER BY row::text) FROM "
                      "(SELECT to_jsonb(t) AS row FROM commerce." + table + " t) s)"])
    text = p.k("-n", p.CLUSTER, "exec", "db-0", "--", "psql", "-XAt", "-U", "forge_owner",
               "-d", "forge_commerce", "-c", "SELECT jsonb_build_object(" + ",".join(parts) + ");").stdout
    return hashlib.sha256(json.dumps(json.loads(text), sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def pvcs():
    return {namespace: {o["metadata"]["name"]: o["metadata"]["uid"] for o in p.get("pvc", namespace=namespace)["items"]}
            for namespace in (p.CLUSTER, "argocd")}


def pod_uids():
    return sorted(o["metadata"]["uid"] for o in p.get("pods")["items"] if not o["metadata"].get("deletionTimestamp"))


def main():
    p.guard()
    p.owned_node()
    lock = json.loads((p.HERE / "tools.lock.json").read_text())
    output = json.loads((a.RECIPE / "outputs.lock.json").read_text())
    p.require_addons(lock)
    primary, data, volumes, pods = p.primary(), database(), pvcs(), pod_uids()
    folder = p.CACHE / "remediation"
    folder.mkdir(exist_ok=True)
    report = {"schema": "forge-addon-acceptance-v1", "started_at": datetime.now(timezone.utc).isoformat(),
              "recipe_sha256": output["recipe_sha256"], "argocd_image": lock["argocd"]["image"],
              "redis_image": lock["argocd"]["redis_image"], "passed": False}
    try:
        p.wait_sync()
        # Fresh source/image-bound scan gates precede every deployment mutation.
        build = a.CACHE / output["recipe_sha256"]
        report["argocd_scan"] = a.scan(build / "argocd.oci.tar", "argocd", build)
        redis_report = folder / "redis-rollout-scan.json"
        p.run(["trivy", "image", "--platform", "linux/arm64", "--scanners", "vuln", "--severity", "HIGH,CRITICAL",
               "--exit-code", "1", "--format", "json", "--output", redis_report, "--timeout", "5m",
               lock["argocd"]["redis_image"]], timeout=360)
        redis = json.loads(redis_report.read_text())
        p.require(redis["Metadata"]["ImageConfig"]["architecture"] == "arm64", "Wrong Redis scan platform")
        p.require(not any(r.get("Vulnerabilities") for r in redis.get("Results", [])), "Redis vulnerabilities block rollout")
        report["redis_scan"] = {"high": 0, "critical": 0, "sha256": p.sha(redis_report),
                                "config": redis["Metadata"]["ImageID"]}
        p.argo(lock)
        commit = p.publish(lock)
        report["gitops"] = p.wait_sync(commit)
        report["workload_pods_preserved_during_upgrade"] = pod_uids() == pods
        p.require(report["workload_pods_preserved_during_upgrade"], "Add-on upgrade restarted an application pod")
        sums = p.k("-n", "argocd", "exec", "deployment/argocd-repo-server", "--", "sha256sum",
                   "/usr/local/bin/argocd", "/usr/local/bin/helm", "/usr/local/bin/kustomize").stdout
        installed = {Path(line.split()[1]).name: line.split()[0] for line in sums.splitlines()}
        p.require(installed == output["binary_sha256"], "Live helper binaries differ from reviewed build")
        report["live_binary_sha256"] = installed
        report["versions"] = {name: p.k("-n", "argocd", "exec", "deployment/argocd-repo-server", "--", name, *args).stdout.strip()
                              for name, args in (("argocd", ["version", "--client", "--short"]),
                                                 ("helm", ["version", "--short"]), ("kustomize", ["version"]))}
        absent = p.k("-n", "argocd", "exec", "deployment/argocd-repo-server", "--", "sh", "-c",
                     "test ! -e /usr/bin/pebble && test ! -e /usr/local/bin/git-lfs", check=False)
        p.require(absent.returncode == 0, "Unused vulnerable helpers remain in merged rootfs")
        redis_runtime = json.loads(p.run(["docker", "exec", p.NODE, "crictl", "inspecti", lock["argocd"]["redis_image"]]).stdout)
        p.require(redis_runtime["status"]["id"] == redis["Metadata"]["ImageID"], "Running Redis platform differs from scan")
        # Verify a real Helm render by this patched repository server, then prove
        # the controller still repairs a concrete live drift.
        previous = p.get("application", "forge-supply", "argocd").get("status", {}).get("reconciledAt")
        p.k("-n", "argocd", "annotate", "application", "forge-supply", "argocd.argoproj.io/refresh=hard", "--overwrite")
        deadline = time.monotonic() + 90
        while p.get("application", "forge-supply", "argocd").get("status", {}).get("reconciledAt") == previous:
            p.require(time.monotonic() < deadline, "Hard refresh did not reconcile through the patched repository server")
            time.sleep(2)
        p.wait_sync(commit)
        start = time.monotonic()
        p.k("-n", p.CLUSTER, "scale", "deployment/api", "--replicas=1")
        try:
            while time.monotonic() - start < 120:
                api = p.get("deployment", "api")
                status = api.get("status", {})
                if (api["spec"]["replicas"] == 2 and status.get("observedGeneration", 0) >= api["metadata"]["generation"]
                        and status.get("availableReplicas") == 2 and status.get("updatedReplicas") == 2):
                    break
                time.sleep(2)
            else:
                raise RuntimeError("Patched controller did not restore two healthy API replicas")
        finally:
            # Restore reviewed capacity even if the acceptance assertion fails.
            if p.get("deployment", "api")["spec"]["replicas"] != 2:
                p.k("-n", p.CLUSTER, "scale", "deployment/api", "--replicas=2")
        report["drift_repair_seconds"] = round(time.monotonic() - start, 2)
        report["gitops"] = p.wait_sync(commit)
        p.require(database() == data and pvcs() == volumes, "Synthetic data or PVC identity changed")
        p.require(p.primary() == primary, "Primary workload changed")
        report.update(passed=True, primary_preserved=True, database_sha256=data, pvc_uids=volumes)
        print("PASS: patched Core/Redis, live tool hashes, Helm/Git reconciliation and drift repair; data retained", flush=True)
    finally:
        report["finished_at"] = datetime.now(timezone.utc).isoformat()
        report["primary_preserved"] = p.primary() == primary
        identity = report["started_at"].replace(":", "").replace("+", "-")
        p.write(folder / ("addon-acceptance-" + identity + ".json"), report)
        if report["passed"]:
            p.write(folder / "addon-acceptance.json", report)


if __name__ == "__main__":
    main()
