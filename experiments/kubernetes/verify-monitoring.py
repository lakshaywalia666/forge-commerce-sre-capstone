#!/usr/bin/env python3
"""Exercise real worker/collector outages, private access and metrics persistence.

Creates two synthetic orders in forge-k8s. Primary Compose data is never written.
Temporary GitOps pauses are restored in finally blocks; reports are timestamped.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import time
import urllib.error
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[2]
def module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    result = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(result)
    return result
m = module("forge_monitoring_acceptance", ROOT / "deploy/kubernetes/monitoring/reconcile.py")
v = module("forge_commerce_acceptance", ROOT / "experiments/kubernetes/verify-profile.py")
p = m.p


@contextmanager
def outage(application, namespace, deployment):
    p.require((application, namespace, deployment) in (("forge-supply", p.CLUSTER, "worker"),
              ("forge-monitoring", m.NAMESPACE, "collector")), "Refuse an unrelated outage")
    original = p.get("application", application, "argocd")["spec"]["syncPolicy"]
    p.require(original["automated"]["enabled"] is True, "GitOps must be enabled before the exercise")
    try:
        p.k("-n", "argocd", "patch", "application", application, "--type=merge", "-p",
            json.dumps({"spec": {"syncPolicy": {"automated": {"enabled": False}}}}))
        p.k("-n", namespace, "scale", "deployment/" + deployment, "--replicas=0")
        v.wait(lambda: p.get("deployment", deployment, namespace).get("status", {}).get("replicas", 0) == 0)
        yield
    finally:
        p.k("-n", "argocd", "patch", "application", application, "--type=merge", "-p", json.dumps({"spec": {"syncPolicy": original}}))
        p.k("-n", "argocd", "annotate", "application", application, "argocd.argoproj.io/refresh=hard", "--overwrite")
        try:
            v.wait(lambda: p.get("deployment", deployment, namespace)["spec"]["replicas"] == 1 and
                   p.get("deployment", deployment, namespace).get("status", {}).get("availableReplicas") == 1, 120)
            p.wait_sync(application=application)
        except Exception:
            p.k("-n", namespace, "scale", "deployment/" + deployment, "--replicas=1")
            raise


def checkout(trace_id=None):
    product = next(item for item in v.request("/api/v1/products")[1]["products"] if item["available"] > 0)
    key = "kubernetes-monitoring-" + uuid.uuid4().hex
    body = {"items": [{"product_id": product["id"], "quantity": 1}], "fake_payment": "retry_once"}
    headers = {"Content-Type": "application/json", "Idempotency-Key": key}
    if trace_id:
        headers["traceparent"] = "00-" + trace_id + "-" + uuid.uuid4().hex[:16] + "-01"
    request = urllib.request.Request("http://127.0.0.1:18081/api/v1/orders", data=json.dumps(body).encode(), headers=headers)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=8) as response:
        p.require(response.status == 201, "Synthetic checkout failed")
        order = json.load(response)["order"]["id"]
    code, replay = v.request("/api/v1/orders", body, key)
    p.require(code == 200 and replay["order"]["id"] == order and replay["idempotency"]["replayed"], "Replay created a duplicate order")
    return order


def payment(order):
    code, value = v.request("/api/v1/orders/" + order + "/payment")
    result = value.get("payment") or {}
    return result if code == 200 and result.get("status") == "succeeded" else None


def trace(trace_id):
    request = urllib.request.Request("http://127.0.0.1:3200/api/traces/" + trace_id, headers={"Accept": "application/json"})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(request, timeout=8) as response:
            value = json.load(response)
    except urllib.error.HTTPError:
        return None
    services = set()
    for batch in value.get("batches", value.get("resourceSpans", [])):
        attributes = {a["key"]: a["value"].get("stringValue") for a in batch.get("resource", {}).get("attributes", [])}
        if attributes.get("deployment.environment.name") == "forge-kubernetes":
            services.add(attributes.get("service.name"))
    return sorted(services) if {"forge-api", "forge-worker"} <= services else None


def boundaries(g, report):
    subject = "system:serviceaccount:forge-observe:forge-state-reader"
    for verb, resource, namespace, expected in (("list", "pods", p.CLUSTER, "yes"), ("get", "secrets", p.CLUSTER, "no"),
            ("create", "pods/exec", p.CLUSTER, "no"), ("delete", "deployments", p.CLUSTER, "no"), ("list", "pods", "kube-system", "no")):
        output = p.k("auth", "can-i", verb, resource, "-n", namespace, "--as=" + subject, check=False).stdout.strip()
        p.require(output == expected, "Monitoring metadata reader permission changed")
    settings = json.loads((p.CACHE / "monitoring-topology.json").read_text())
    lock = json.loads((p.HERE / "tools.lock.json").read_text())
    p.run(["docker", "pull", lock["utility_image"]], timeout=180)
    result = p.run(["docker", "run", "--rm", "--pull=never", "--network", m.NETWORK, "--read-only", "--user=65534:65534",
                    "--cap-drop=ALL", "--security-opt=no-new-privileges", "--memory=32m", "--cpus=0.2", "--pids-limit=32",
                    lock["utility_image"], "wget", "-qO-", "-T", "3", "http://" + settings["prometheus_node_ip"] + ":30090/-/ready"],
                    timeout=20, check=False)
    p.require(result.returncode == 1 and any(s in result.stderr.lower() for s in ("timed out", "refused")), "Non-Grafana peer reached Prometheus or probe failed to execute")
    p.require(all(row["value"][1] == "1" for row in g.query('up{job=~"kubernetes-.*"}')), "Authorized Grafana access failed")
    report["boundaries"] = {"scoped_metadata_reader": True, "secrets_exec_writes_denied": True,
                            "unrelated_namespace_denied": True, "non_grafana_docker_peer_denied": True, "grafana_allowed": True}


def instance_identity(g):
    expected = {o["metadata"]["uid"] for o in p.get("pods")["items"]
                if o["metadata"]["labels"].get("app") in ("forge-api", "forge-relay", "forge-worker")}
    rows = g.query('forge_process_heartbeat_seconds{service_instance_id!=""} > time() - 15')
    return (len(expected) == 4 and {r["metric"].get("service_instance_id") for r in rows} == expected
            and len([r for r in rows if r["metric"].get("service_name") == "forge-api"]) == 2)


def main():
    p.os.umask(0o077)
    p.guard()
    p.owned_node()
    p.wait_sync()
    p.wait_sync(application="forge-monitoring")
    before = p.primary()
    g = m.Grafana()
    report = {"schema": "forge-kubernetes-monitoring-acceptance-v1", "started_at": datetime.now(timezone.utc).isoformat(), "passed": False}
    folder = p.CACHE / "monitoring"
    try:
        boundaries(g, report)
        v.wait(lambda: instance_identity(g))
        report["instance_identity"] = {"live_pod_uids_match_metrics": True, "distinct_workload_instances": 4, "api_instances": 2}
        v.wait(lambda: len(g.query("max by(service_name)(forge_process_heartbeat_seconds)")) == 3)
        with v.forward():
            trace_id = uuid.uuid4().hex
            with outage("forge-supply", p.CLUSTER, "worker"):
                order = checkout(trace_id)
                v.wait(lambda: g.query('ALERTS{alertname="ForgeKubernetesWorkerUnavailable",alertstate="firing"}'))
                p.require(payment(order) is None, "Payment settled while worker was absent")
                p.require(v.request("/api/v1/products")[0] == 200, "Catalogue failed during worker outage")
            settled = v.wait(lambda: payment(order))
            p.require(settled["attempts"] == 2, "Worker recovery did not preserve exactly two payment attempts")
            # UUID parsed from our own API response; no arbitrary SQL input.
            uuid.UUID(order)
            count = p.k("-n", p.CLUSTER, "exec", "db-0", "--", "psql", "-XAt", "-U", "forge_owner", "-d", "forge_commerce", "-c",
                        "SELECT count(*) FROM commerce.fake_charges WHERE payment_id=(SELECT id FROM commerce.payments WHERE order_id='" + order + "');").stdout.strip()
            p.require(count == "1", "Payment replay created duplicate provider records")
            services = v.wait(lambda: trace(trace_id))
            report["worker_outage"] = {"order_id": order, "alert_fired": True, "catalogue_available": True,
                                       "payment_recovered": True, "payment_attempts": 2, "provider_records": 1,
                                       "trace_id": trace_id, "trace_services": services, "trace_environment": "forge-kubernetes"}
            print("PASS: worker outage visible, checkout retained, payment recovered once and Kubernetes trace reached Tempo", flush=True)
            with outage("forge-monitoring", m.NAMESPACE, "collector"):
                v.wait(lambda: g.query('ALERTS{alertname="ForgeKubernetesCollectorUnavailable",alertstate="firing"}'))
                started = time.monotonic()
                order = checkout()
                settled = v.wait(lambda: payment(order))
                p.require(settled["attempts"] == 2, "Business processing failed without telemetry")
                report["collector_outage"] = {"order_id": order, "alert_fired": True, "payment_succeeded_without_telemetry": True,
                                              "checkout_and_settlement_seconds": round(time.monotonic() - started, 2)}
            v.wait(lambda: not g.query('ALERTS{alertname=~"ForgeKubernetesWorkerUnavailable|ForgeKubernetesCollectorUnavailable",alertstate="firing"}'))
            v.wait(lambda: len(g.query("max by(service_name)(forge_process_heartbeat_seconds)")) == 3)
            print("PASS: collector outage visible; real checkout/payment continued and fresh heartbeats recovered", flush=True)
        old = next(o for o in p.get("pods", namespace=m.NAMESPACE)["items"] if o["metadata"]["labels"].get("app") == "forge-prometheus")
        pvc = p.get("pvc", "forge-prometheus", m.NAMESPACE)["metadata"]["uid"]
        sample_time = int(time.time()) - 10
        expression = 'up{job="kubernetes-state"} @ ' + str(sample_time)
        p.require(g.query(expression)[0]["value"][1] == "1", "No historical sample before persistence test")
        p.k("-n", m.NAMESPACE, "delete", "pod", old["metadata"]["name"], "--wait=true")
        v.wait(lambda: p.get("deployment", "prometheus", m.NAMESPACE).get("status", {}).get("availableReplicas") == 1)
        rows = v.wait(lambda: g.query(expression))
        p.require(rows[0]["value"][1] == "1" and p.get("pvc", "forge-prometheus", m.NAMESPACE)["metadata"]["uid"] == pvc, "Prometheus lost historical data or its PVC")
        report["prometheus_pod_recovery"] = {"same_pvc": True, "historical_sample_retained": True, "sample_timestamp": sample_time}
        p.wait_sync(application="forge-monitoring")
        p.require(p.primary() == before, "Primary data/runtime changed during monitoring tests")
        report.update(passed=True, primary_preserved=True, kubernetes_database_sha256=v.db_fingerprint())
        print("PASS: monitoring PVC retained historical metrics after pod loss; primary Compose preserved", flush=True)
    finally:
        report["finished_at"] = datetime.now(timezone.utc).isoformat()
        report["primary_preserved"] = p.primary() == before
        identity = report["started_at"].replace(":", "").replace("+", "-")
        p.write(folder / ("acceptance-" + identity + ".json"), report)
        if report["passed"]:
            p.write(folder / "acceptance.json", report)


if __name__ == "__main__":
    main()
