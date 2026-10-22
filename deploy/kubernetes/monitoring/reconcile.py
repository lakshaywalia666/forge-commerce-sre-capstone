#!/usr/bin/env python3
"""Reconcile private Kubernetes monitoring through local Git and existing Grafana."""
import base64
import argparse
from datetime import datetime, timezone
import importlib.util
import ipaddress
import json
import os
from pathlib import Path
import time
import urllib.error
import urllib.request

import yaml

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("forge_observe_build", HERE / "build.py")
b = importlib.util.module_from_spec(spec)
spec.loader.exec_module(b)
a, p = b.a, b.a.p
NAMESPACE = "forge-observe"
NETWORK = "forge-runtime_telemetry"
OWNER = "forge-kubernetes-monitoring-v1"


class Grafana:
    def __init__(self):
        password = p.run(["docker", "exec", "forge-runtime-grafana-1", "cat", "/run/secrets/grafana_admin"], quiet=True).stdout.strip()
        self.authorization = "Basic " + base64.b64encode(("admin:" + password).encode()).decode()
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def call(self, path, body=None, method=None, missing=False):
        request = urllib.request.Request("http://127.0.0.1:3000" + path,
                  data=None if body is None else json.dumps(body).encode(), method=method,
                  headers={"Authorization": self.authorization, "Content-Type": "application/json"})
        try:
            with self.opener.open(request, timeout=15) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            if missing and error.code == 404:
                return None
            raise RuntimeError("Grafana request failed: " + str(error.code) + " " + path) from None

    def query(self, expression):
        from urllib.parse import urlencode
        response = self.call("/api/datasources/proxy/uid/forge-kubernetes/api/v1/query?" + urlencode({"query": expression}))
        p.require(response["status"] == "success", "Prometheus query failed")
        return response["data"]["result"]


def topology():
    network = json.loads(p.run(["docker", "network", "inspect", NETWORK]).stdout)[0]
    p.require(network["Internal"] and network["Driver"] == "bridge" and
              network["Labels"].get("com.docker.compose.project") == "forge-runtime" and
              network["Labels"].get("com.docker.compose.network") == "telemetry", "Unexpected telemetry network ownership")
    allowed = set(p.PRIMARY) | {p.NODE}
    p.require(all(c["Name"] in allowed for c in network["Containers"].values()), "Foreign peer on telemetry network")
    node = p.owned_node()
    p.require(set(node["NetworkSettings"]["Networks"]) <= {NETWORK, "k3d-forge-k8s"}, "Unexpected node network attachment")
    if NETWORK not in node["NetworkSettings"]["Networks"]:
        p.run(["docker", "network", "connect", NETWORK, p.NODE])
        node = p.owned_node()
    peers = json.loads(p.run(["docker", "inspect", "forge-runtime-grafana-1", "forge-runtime-tempo-1"]).stdout)
    result = {"grafanaIP": peers[0]["NetworkSettings"]["Networks"][NETWORK]["IPAddress"],
              "tempoIP": peers[1]["NetworkSettings"]["Networks"][NETWORK]["IPAddress"],
              "apiNodeIP": node["NetworkSettings"]["Networks"]["k3d-forge-k8s"]["IPAddress"],
              "prometheus_node_ip": node["NetworkSettings"]["Networks"][NETWORK]["IPAddress"],
              "network_id": network["Id"]}
    for key in ("grafanaIP", "tempoIP", "apiNodeIP", "prometheus_node_ip"):
        address = ipaddress.ip_address(result[key])
        p.require(address.version == 4 and address.is_private and not address.is_loopback, "Invalid private topology")
    return result


def rbac():
    objects = [o for o in yaml.safe_load_all((HERE / "bootstrap.yaml").read_text()) if o]
    # Namespace-scoped object metadata only; no credentials, exec or write verbs.
    rules = [{"apiGroups": [""], "resources": ["pods", "persistentvolumeclaims"], "verbs": ["get", "list", "watch"]},
             {"apiGroups": ["apps"], "resources": ["deployments", "statefulsets"], "verbs": ["get", "list", "watch"]},
             {"apiGroups": ["batch"], "resources": ["jobs"], "verbs": ["get", "list", "watch"]}]
    for namespace in (p.CLUSTER, "argocd", NAMESPACE):
        objects.extend([
            {"apiVersion": "rbac.authorization.k8s.io/v1", "kind": "Role", "metadata": {"name": "forge-state-reader", "namespace": namespace}, "rules": rules},
            {"apiVersion": "rbac.authorization.k8s.io/v1", "kind": "RoleBinding", "metadata": {"name": "forge-state-reader", "namespace": namespace},
             "subjects": [{"kind": "ServiceAccount", "name": "forge-state-reader", "namespace": NAMESPACE}],
             "roleRef": {"apiGroup": "rbac.authorization.k8s.io", "kind": "Role", "name": "forge-state-reader"}}])
    p.apply(objects)


def require_images():
    output = json.loads((a.RECIPE / "outputs.lock.json").read_text())
    p.require(output["recipe_sha256"] == a.recipe_hash(), "Monitoring image recipe changed; rebuild first")
    values = yaml.safe_load((HERE / "chart/values.yaml").read_text())
    for name, key in (("ksm", "ksmImage"), ("prometheus", "prometheusImage")):
        selected = output["images"][name]
        p.require(values[key] == selected["image"], "Chart must select the reviewed monitoring image")
        actual = json.loads(p.run(["docker", "exec", p.NODE, "crictl", "inspecti", selected["image"]]).stdout)
        p.require(actual["status"]["id"] == selected["config"], "Import reviewed monitoring images before reconciliation")
        folder = a.CACHE / output["recipe_sha256"]
        a.scan(folder / (name + ".oci.tar"), name, folder)
    return values


def validate_configs(values):
    rendered = p.run(["helm", "template", "forge-monitoring", HERE / "chart", "--namespace", NAMESPACE]).stdout
    objects = [o for o in yaml.safe_load_all(rendered) if o]
    config = next(o["data"] for o in objects if o["kind"] == "ConfigMap")
    folder = p.CACHE / "monitoring/config-check"
    folder.mkdir(parents=True, exist_ok=True)
    folder.chmod(0o755)  # These generated configuration files contain no secrets.
    for name, text in config.items():
        (folder / name).write_text(text.replace("/config/alerts.yaml", str(folder / "alerts.yaml")) if name == "prometheus.yaml" else text)
        (folder / name).chmod(0o644)
    outputs = json.loads((a.RECIPE / "outputs.lock.json").read_text())
    promtool = a.CACHE / outputs["recipe_sha256"] / "bin/promtool"
    p.require(p.sha(promtool) == outputs["binary_sha256"]["promtool"], "Unreviewed promtool binary")
    p.run([promtool, "check", "config", folder / "prometheus.yaml"])
    cases = yaml.safe_load((HERE / "alerts.test.yaml").read_text())
    cases["rule_files"] = [str(folder / "alerts.yaml")]
    dashboard = json.loads((HERE / "dashboard.json").read_text())
    expressions = {panel["title"]: panel["targets"][0]["expr"] for panel in dashboard["panels"] if "expr" in panel["targets"][0]}
    # Prometheus can replay old UID series after restart without a scrape-cache
    # staleness marker. Missing samples still match the default five-minute
    # lookback. Prove the actual dashboard expressions exclude them.
    old = " _ _ _ _ _ _"
    cases["tests"].append({"interval": "5s", "input_series": [
        {"series": 'kube_pod_status_ready{namespace="forge-k8s",condition="true",pod="old",uid="old"}', "values": "1" + old},
        {"series": 'kube_pod_status_ready{namespace="forge-k8s",condition="true",pod="new",uid="new"}', "values": "1+0x6"},
        {"series": 'kube_pod_container_resource_requests{namespace="forge-k8s",resource="cpu",pod="old",uid="old"}', "values": "0.1" + old},
        {"series": 'kube_pod_container_resource_requests{namespace="forge-k8s",resource="cpu",pod="new",uid="new"}', "values": "0.05+0x6"},
        {"series": 'kube_pod_container_resource_requests{namespace="forge-k8s",resource="memory",pod="old",uid="old"}', "values": "134217728" + old},
        {"series": 'kube_pod_container_resource_requests{namespace="forge-k8s",resource="memory",pod="new",uid="new"}', "values": "67108864+0x6"}],
        "promql_expr_test": [
            {"expr": expressions["Ready workload pods"], "eval_time": "30s", "exp_samples": [{"labels": "{}", "value": 1}]},
            {"expr": expressions["CPU requested by namespace"], "eval_time": "30s", "exp_samples": [{"labels": '{namespace="forge-k8s"}', "value": 0.05}]},
            {"expr": expressions["Memory requested by namespace"], "eval_time": "30s", "exp_samples": [{"labels": '{namespace="forge-k8s"}', "value": 67108864}]}]})
    p.write(folder / "alerts.test.json", cases)
    p.run([promtool, "test", "rules", folder / "alerts.test.json"])
    p.run(["docker", "run", "--rm", "--network=none", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
           "--user=65534:65534", "--memory=192m", "--cpus=0.5", "--pids-limit=64",
           "--mount", "type=bind,src=" + str(folder) + ",dst=/config,readonly", values["collectorImage"],
           "validate", "--config=/config/collector.yaml"], timeout=90)
    print("PASS: real promtool/config/rule tests and collector configuration validation", flush=True)


def grafana(g, settings):
    before = {s["uid"]: (s["id"], s.get("isDefault")) for s in g.call("/api/datasources") if s["uid"] != "forge-kubernetes"}
    p.require(before.get("forge-prometheus", (None, False))[1], "Existing primary data source must remain default")
    selected = g.call("/api/datasources/uid/forge-kubernetes", missing=True)
    if selected:
        p.require(selected.get("jsonData", {}).get("forgeOwner") == OWNER, "Refuse to overwrite a foreign Grafana data source")
    datasource = {"uid": "forge-kubernetes", "name": "Forge Kubernetes", "type": "prometheus", "access": "proxy",
                  "url": "http://" + settings["prometheus_node_ip"] + ":30090", "isDefault": False,
                  "jsonData": {"httpMethod": "POST", "timeInterval": "5s", "forgeOwner": OWNER,
                               "exemplarTraceIdDestinations": [{"name": "trace_id", "datasourceUid": "forge-tempo"}]}}
    g.call("/api/datasources/uid/forge-kubernetes" if selected else "/api/datasources", datasource, "PUT" if selected else "POST")
    dashboard = json.loads((HERE / "dashboard.json").read_text())
    existing = g.call("/api/dashboards/uid/forge-kubernetes", missing=True)
    if existing:
        p.require(OWNER in existing["dashboard"].get("tags", []), "Refuse to overwrite a foreign Grafana dashboard")
    g.call("/api/dashboards/db", {"dashboard": dashboard, "overwrite": True, "message": "Reconcile reviewed local Kubernetes dashboard"})
    after = {s["uid"]: (s["id"], s.get("isDefault")) for s in g.call("/api/datasources") if s["uid"] != "forge-kubernetes"}
    p.require(after == before, "An existing Grafana data source changed")


def reconcile():
    p.guard()
    p.owned_node()
    before = p.primary()
    values = require_images()
    validate_configs(values)
    folder = p.CACHE / "monitoring"
    folder.mkdir(exist_ok=True, mode=0o700)
    report = folder / "collector-scan.json"
    p.run(["trivy", "image", "--platform", "linux/arm64", "--scanners", "vuln", "--severity", "HIGH,CRITICAL",
           "--exit-code", "1", "--format", "json", "--output", report, "--timeout", "5m", values["collectorImage"]], timeout=360)
    scan = json.loads(report.read_text())
    p.require(scan["Metadata"]["ImageConfig"]["architecture"] == "arm64" and
              not any(r.get("Vulnerabilities") for r in scan.get("Results", [])), "Collector scan rejected")
    settings = topology()
    path = p.CACHE / "monitoring-topology.json"
    settings["workload_telemetry_enabled"] = path.exists() and json.loads(path.read_text()).get("workload_telemetry_enabled") is True
    p.write(path, settings)
    rbac()
    lock = json.loads((p.HERE / "tools.lock.json").read_text())
    commit = p.publish(lock)
    p.apply([o for o in yaml.safe_load_all((HERE / "application.yaml").read_text()) if o])
    result = p.wait_sync(commit, application="forge-monitoring")
    if not settings["workload_telemetry_enabled"]:
        settings["workload_telemetry_enabled"] = True
        p.write(path, settings)
        commit = p.publish(lock)
    p.wait_sync(commit)
    result = p.wait_sync(commit, application="forge-monitoring")
    g = Grafana()
    grafana(g, settings)
    deadline = time.monotonic() + 90
    while time.monotonic() < deadline:
        rows = g.query('up{job=~"kubernetes-.*"}')
        if len(rows) == 3 and all(row["value"][1] == "1" for row in rows):
            break
        time.sleep(3)
    else:
        raise RuntimeError("Grafana cannot query all three Kubernetes scrape targets")
    p.require(p.primary() == before, "Primary runtime changed during monitoring reconciliation")
    receipt = {"created_at": datetime.now(timezone.utc).isoformat(), "gitops": result,
               "primary_preserved": True, "collector_scan_sha256": p.sha(report), "topology": settings,
               "scrape_targets": rows, "dashboard_uid": "forge-kubernetes"}
    p.write(folder / "reconcile.json", receipt)
    print("PASS: Kubernetes telemetry Healthy/Synced; Grafana queries all targets; primary preserved", flush=True)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("check", "reconcile"), nargs="?", default="reconcile")
    if parser.parse_args().command == "check":
        p.guard()
        validate_configs(yaml.safe_load((HERE / "chart/values.yaml").read_text()))
    else:
        reconcile()
