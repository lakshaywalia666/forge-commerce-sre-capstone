#!/usr/bin/env python3
"""Render the real Helm chart and reject seeded privilege/credential regressions."""
import copy
import json
from pathlib import Path
import re
import subprocess
import unittest

import yaml

HERE = Path(__file__).resolve().parent


def validate(objects):
    by_name = {(o["kind"], o["metadata"]["name"]): o for o in objects}
    assert not any(o["kind"] in ("Secret", "Ingress", "ClusterRole", "ClusterRoleBinding") for o in objects)
    for obj in objects:
        assert "namespace" not in obj["metadata"], "Chart must stay in its selected namespace"
        if obj["kind"] == "Service":
            assert obj["spec"].get("type", "ClusterIP") == "ClusterIP"
        if obj["kind"] not in ("Deployment", "StatefulSet", "Job"):
            continue
        pod = obj["spec"]["template"]["spec"]
        assert pod["automountServiceAccountToken"] is False
        assert not any(pod.get(flag) for flag in ("hostNetwork", "hostPID", "hostIPC"))
        assert pod["securityContext"]["runAsNonRoot"] is True
        assert pod["securityContext"]["runAsUser"] > 0
        assert pod["securityContext"]["seccompProfile"]["type"] == "RuntimeDefault"
        assert all("hostPath" not in v for v in pod.get("volumes", []))
        for c in pod["containers"] + pod.get("initContainers", []):
            assert re.search(r"@sha256:[0-9a-f]{64}$", c["image"]), "Images must be digest selected"
            security = c["securityContext"]
            assert security["allowPrivilegeEscalation"] is False
            assert security["readOnlyRootFilesystem"] is True
            assert security["capabilities"]["drop"] == ["ALL"]
            assert not security.get("privileged", False)
            assert all(c["resources"].get(side, {}).get(unit) for side in ("requests", "limits") for unit in ("cpu", "memory"))
            assert all(not re.search(r"(PASSWORD|DATABASE_URL|BROKER_URL)$", env["name"]) for env in c.get("env", [])), "Use scoped mounted secrets"
        name = obj["metadata"]["name"]
        mounted = [v["secret"]["secretName"] for v in pod.get("volumes", []) if "secret" in v]
        expected = {"api": ["forge-api"], "relay": ["forge-relay"], "worker": ["forge-worker"],
                    "db": ["forge-db-owner"], "broker": ["forge-broker"], "forge-migrate": ["forge-migration"]}
        assert mounted == expected[name], "Credential boundary changed"
    api = by_name[("Deployment", "api")]
    assert api["spec"]["replicas"] == 2
    assert api["spec"]["strategy"]["rollingUpdate"] == {"maxUnavailable": 0, "maxSurge": 1}
    c = api["spec"]["template"]["spec"]["containers"][0]
    assert c["readinessProbe"]["httpGet"]["path"] == "/readyz"
    assert c["livenessProbe"]["httpGet"]["path"] == "/healthz", "Database outage must not cause API liveness restarts"
    deny = by_name[("NetworkPolicy", "default-deny")]["spec"]
    assert deny == {"podSelector": {}, "policyTypes": ["Ingress", "Egress"]}
    assert by_name[("Job", "forge-migrate")]["metadata"]["annotations"]["argocd.argoproj.io/sync-wave"] == "1"
    assert by_name[("StatefulSet", "db")]["metadata"]["annotations"]["argocd.argoproj.io/sync-wave"] == "0"
    broker = by_name[("StatefulSet", "broker")]["spec"]["template"]["spec"]
    assert broker["securityContext"]["fsGroupChangePolicy"] == "OnRootMismatch"
    assert broker["initContainers"][0]["name"] == "cookie-permissions"
    assert "chmod 600" in broker["initContainers"][0]["command"][-1]
    return True


class ManifestControls(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        rendered = subprocess.check_output(["helm", "template", "forge-supply", HERE, "--namespace", "forge-k8s"], text=True)
        cls.objects = [o for o in yaml.safe_load_all(rendered) if o]

    def test_real_profile(self):
        self.assertTrue(validate(self.objects))

    def test_seeded_regressions(self):
        def app(objects):
            return next(o for o in objects if o["kind"] == "Deployment" and o["metadata"]["name"] == "api")
        def pod(objects):
            return app(objects)["spec"]["template"]["spec"]
        def container(objects):
            return pod(objects)["containers"][0]
        mutations = {
            "root": lambda o: pod(o)["securityContext"].update(runAsUser=0),
            "host-network": lambda o: pod(o).update(hostNetwork=True),
            "host-volume": lambda o: pod(o)["volumes"].append({"name": "socket", "hostPath": {"path": "/var/run/docker.sock"}}),
            "token": lambda o: pod(o).update(automountServiceAccountToken=True),
            "privileged": lambda o: container(o)["securityContext"].update(privileged=True),
            "mutable-image": lambda o: container(o).update(image="forge-commerce:latest"),
            "owner-secret": lambda o: pod(o)["volumes"][0]["secret"].update(secretName="forge-migration"),
            "no-memory-bound": lambda o: container(o)["resources"]["limits"].pop("memory"),
            "database-liveness": lambda o: container(o)["livenessProbe"]["httpGet"].update(path="/readyz"),
            "unavailable-rollout": lambda o: app(o)["spec"]["strategy"]["rollingUpdate"].update(maxUnavailable=1),
            "public-service": lambda o: next(x for x in o if x["kind"] == "Service" and x["metadata"]["name"] == "api")["spec"].update(type="NodePort"),
            "no-default-deny": lambda o: next(x for x in o if x["kind"] == "NetworkPolicy" and x["metadata"]["name"] == "default-deny")["spec"].update(ingress=[{}]),
        }
        for name, change in mutations.items():
            with self.subTest(name=name):
                candidate = copy.deepcopy(self.objects)
                change(candidate)
                with self.assertRaises(AssertionError):
                    validate(candidate)

    def test_gitops_boundary(self):
        objects = [o for o in yaml.safe_load_all((HERE / "bootstrap/application.yaml").read_text()) if o]
        project, app = objects
        self.assertEqual(project["spec"]["clusterResourceWhitelist"], [])
        self.assertEqual(project["spec"]["destinations"][0]["namespace"], "forge-k8s")
        self.assertEqual(app["spec"]["source"]["repoURL"], project["spec"]["sourceRepos"][0])
        self.assertTrue(app["spec"]["syncPolicy"]["automated"]["selfHeal"])
        self.assertNotIn("Secret", [r["kind"] for r in project["spec"]["namespaceResourceWhitelist"]])
        namespace = list(yaml.safe_load_all((HERE / "bootstrap/namespace.yaml").read_text()))[0]
        self.assertEqual(namespace["metadata"]["labels"]["pod-security.kubernetes.io/enforce"], "restricted")


if __name__ == "__main__":
    unittest.main(verbosity=2)
