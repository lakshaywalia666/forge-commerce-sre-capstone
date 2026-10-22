#!/usr/bin/env python3
"""Render actual charts and reject scoped monitoring privilege regressions."""
import copy
import importlib.util
import json
from pathlib import Path
import re
import subprocess
import unittest
from unittest.mock import patch
import yaml

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("forge_monitoring_controls", HERE / "reconcile.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def validate(objects, bootstrap):
    allowed = {"ServiceAccount", "PersistentVolumeClaim", "ConfigMap", "Deployment", "Service", "NetworkPolicy"}
    assert all(o["kind"] in allowed and "namespace" not in o["metadata"] for o in objects)
    by_name = {(o["kind"], o["metadata"]["name"]): o for o in objects}
    for name in ("state", "collector", "prometheus"):
        pod = by_name[("Deployment", name)]["spec"]["template"]["spec"]
        assert not any(pod.get(v) for v in ("hostNetwork", "hostPID", "hostIPC"))
        assert pod["automountServiceAccountToken"] is (name == "state")
        assert pod["securityContext"]["runAsNonRoot"] and pod["securityContext"]["runAsUser"] == 65534
        assert pod["securityContext"]["seccompProfile"]["type"] == "RuntimeDefault"
        assert all("hostPath" not in v and "secret" not in v for v in pod["volumes"])
        for c in pod["containers"]:
            assert re.search(r"@sha256:[0-9a-f]{64}$", c["image"])
            assert c["imagePullPolicy"] == ("IfNotPresent" if name == "collector" else "Never")
            assert c["securityContext"] == {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True, "capabilities": {"drop": ["ALL"]}}
            assert all(c["resources"].get(k, {}).get(v) for k in ("requests", "limits") for v in ("cpu", "memory"))
        service = by_name[("Service", name)]["spec"]
        if name == "prometheus":
            assert service["type"] == "NodePort" and service["externalTrafficPolicy"] == "Local"
            assert service["ports"][0]["nodePort"] == 30090
        else:
            assert service.get("type", "ClusterIP") == "ClusterIP"
    assert by_name[("NetworkPolicy", "default-deny")]["spec"] == {"podSelector": {}, "policyTypes": ["Ingress", "Egress"]}
    rules = by_name[("NetworkPolicy", "prometheus")]["spec"]["ingress"]
    assert rules == [{"from": [{"ipBlock": {"cidr": "192.0.2.10/32"}}], "ports": [{"port": 9090, "protocol": "TCP"}]}]
    for obj in bootstrap:
        if obj["kind"] in ("Role", "ClusterRole"):
            for rule in obj["rules"]:
                assert set(rule["verbs"]) == {"get", "list", "watch"}
                assert set(rule["resources"]) <= {"nodes", "namespaces", "pods", "persistentvolumeclaims", "deployments", "statefulsets", "jobs"}
                if obj["kind"] == "ClusterRole":
                    assert set(rule["resources"]) == {"nodes", "namespaces"}
    return True


class MonitoringControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.objects = [o for o in yaml.safe_load_all(subprocess.check_output(["helm", "template", "forge-monitoring", HERE / "chart", "-n", "forge-observe"], text=True)) if o]
        with patch.object(m.p, "apply") as apply:
            m.rbac()
            cls.bootstrap = apply.call_args.args[0]

    def test_real_chart_and_rbac(self):
        self.assertTrue(validate(self.objects, self.bootstrap))

    def test_seeded_regressions(self):
        def pod(o):
            return next(x for x in o if x["kind"] == "Deployment" and x["metadata"]["name"] == "prometheus")["spec"]["template"]["spec"]
        changes = {
            "token": lambda o,b: pod(o).update(automountServiceAccountToken=True),
            "root": lambda o,b: pod(o)["securityContext"].update(runAsUser=0),
            "host-network": lambda o,b: pod(o).update(hostNetwork=True),
            "host-path": lambda o,b: pod(o)["volumes"].append({"name": "host", "hostPath": {"path": "/"}}),
            "mutable-image": lambda o,b: pod(o)["containers"][0].update(image="prom/prometheus:latest"),
            "memory-limit": lambda o,b: pod(o)["containers"][0]["resources"].pop("limits"),
            "public-ingress": lambda o,b: next(x for x in o if x["kind"] == "NetworkPolicy" and x["metadata"]["name"] == "prometheus")["spec"].update(ingress=[{}]),
            "secret-rbac": lambda o,b: next(x for x in b if x["kind"] == "Role")["rules"][0]["resources"].append("secrets"),
            "write-rbac": lambda o,b: next(x for x in b if x["kind"] == "ClusterRole")["rules"][0]["verbs"].append("delete"),
        }
        for name, mutate in changes.items():
            with self.subTest(name=name):
                objects, bootstrap = copy.deepcopy(self.objects), copy.deepcopy(self.bootstrap)
                mutate(objects, bootstrap)
                with self.assertRaises(AssertionError):
                    validate(objects, bootstrap)

    def test_source_bound_images(self):
        output = json.loads((m.a.RECIPE / "outputs.lock.json").read_text())
        self.assertEqual(output["recipe_sha256"], m.a.recipe_hash())
        values = yaml.safe_load((HERE / "chart/values.yaml").read_text())
        for image, key in (("ksm", "ksmImage"), ("prometheus", "prometheusImage")):
            self.assertEqual(values[key], output["images"][image]["image"])

    def test_workload_telemetry_scope(self):
        rendered = subprocess.check_output(["helm", "template", "forge-supply", HERE.parent, "--set", "telemetry.enabled=true"], text=True)
        objects = [o for o in yaml.safe_load_all(rendered) if o]
        endpoints = []
        for o in objects:
            if o["kind"] in ("Deployment", "StatefulSet", "Job"):
                for c in o["spec"]["template"]["spec"]["containers"]:
                    endpoints.extend((o["metadata"]["name"], v["value"]) for v in c.get("env", []) if v["name"] == "FORGE_TELEMETRY_ENDPOINT")
        self.assertEqual({name for name, _ in endpoints}, {"api", "relay", "worker"})
        self.assertTrue(all(url == "http://collector.forge-observe.svc.cluster.local:4318" for _, url in endpoints))
        for obj in objects:
            if obj["kind"] == "Deployment" and obj["metadata"]["name"] in ("api", "relay", "worker"):
                env = {v["name"]: v for v in obj["spec"]["template"]["spec"]["containers"][0]["env"]}
                self.assertEqual(env["FORGE_POD_UID"]["valueFrom"]["fieldRef"]["fieldPath"], "metadata.uid")
                self.assertIn("service.instance.id=$(FORGE_POD_UID)", env["OTEL_RESOURCE_ATTRIBUTES"]["value"])
        policy = next(o for o in objects if o["kind"] == "NetworkPolicy" and o["metadata"]["name"] == "telemetry")
        peer = policy["spec"]["egress"][0]["to"][0]
        self.assertEqual(peer["namespaceSelector"]["matchLabels"], {"kubernetes.io/metadata.name": "forge-observe"})
        self.assertEqual(peer["podSelector"]["matchLabels"], {"app": "forge-collector"})

    def test_project_and_dashboard_scope(self):
        project, app = yaml.safe_load_all((HERE / "application.yaml").read_text())
        self.assertEqual(project["spec"]["clusterResourceWhitelist"], [])
        self.assertEqual(app["spec"]["destination"]["namespace"], "forge-observe")
        self.assertNotIn("Secret", [o["kind"] for o in project["spec"]["namespaceResourceWhitelist"]])
        dashboard = json.loads((HERE / "dashboard.json").read_text())
        metrics = [o for o in dashboard["panels"] if o["type"] != "table"]
        self.assertTrue(all(o["datasource"]["uid"] == "forge-kubernetes" for o in metrics))
        search = next(o for o in dashboard["panels"] if o["title"] == "Kubernetes traces")
        self.assertEqual(search["datasource"]["uid"], "forge-tempo")
        self.assertEqual(search["targets"][0]["query"], '{ resource.deployment.environment.name = "forge-kubernetes" }')
        self.assertTrue(all("/explore" not in link["url"] for link in dashboard["links"]))
        self.assertIn(m.OWNER, dashboard["tags"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
