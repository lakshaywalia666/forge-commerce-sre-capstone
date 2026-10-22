#!/usr/bin/env python3
"""Prove recovery cannot publish workload/image changes or overwrite foreign data."""
import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import yaml

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("forge_recovery_controls", HERE / "recover.py")
c = importlib.util.module_from_spec(spec)
spec.loader.exec_module(c)
p = c.p


class RecoveryControls(unittest.TestCase):
    settings = {"grafanaIP": "172.20.0.4", "tempoIP": "172.20.0.7", "apiNodeIP": "172.21.0.2",
                "prometheus_node_ip": "172.20.0.3"}

    def test_topology_publication_scope_and_dirty_refusal(self):
        with tempfile.TemporaryDirectory() as folder:
            cache = Path(folder)
            work = cache / "git-work"
            (work / "monitoring").mkdir(parents=True)
            (work / "chart").mkdir()
            (cache / "forge.git").mkdir()
            values = yaml.safe_load((HERE / "chart/values.yaml").read_text())
            (work / "monitoring/values.yaml").write_text(yaml.safe_dump(values))
            (work / "chart/values.yaml").write_text("revision: deliberate-operator-revision\n")
            (work / "monitoring/Chart.yaml").write_text("apiVersion: v2\nname: test\nversion: 1.0.0\n")
            for args in (("init",), ("config", "user.name", "test"), ("config", "user.email", "test@localhost"),
                         ("add", "."), ("commit", "-m", "baseline")):
                subprocess.run(["git", "-C", str(work), *args], check=True, capture_output=True)
            workload = (work / "chart/values.yaml").read_bytes()
            with patch.object(p, "CACHE", cache), patch.object(p, "require_addons"), \
                    patch.object(p, "publish_worktree", return_value="commit") as publish:
                self.assertEqual(p.publish_topology(self.settings), "commit")
                names = subprocess.check_output(["git", "-C", str(work), "diff", "--cached", "--name-only"], text=True).splitlines()
                self.assertEqual(names, ["monitoring/values.yaml"])
                selected = yaml.safe_load((work / "monitoring/values.yaml").read_text())
                self.assertEqual({k: v for k, v in selected.items() if k.endswith("Image")},
                                 {k: v for k, v in values.items() if k.endswith("Image")})
                self.assertEqual((work / "chart/values.yaml").read_bytes(), workload)
                publish.assert_called_once()
                with self.assertRaisesRegex(RuntimeError, "dirty"):
                    p.publish_topology(self.settings)

    def test_invalid_endpoints_rejected(self):
        values = yaml.safe_load((HERE / "chart/values.yaml").read_text())
        for address in ("8.8.8.8", "127.0.0.1", "0.0.0.0", "::1", "not-an-address"):
            with self.subTest(address=address), self.assertRaises((RuntimeError, ValueError)):
                p.topology_values(values, dict(self.settings, grafanaIP=address))

    def test_grafana_preservation_and_foreign_owner(self):
        selected = {"url": "http://172.20.0.9:30090", "uid": "forge-kubernetes", "isDefault": False,
                    "jsonData": {"forgeOwner": c.m.OWNER, "httpMethod": "POST", "extra": "preserve"}}
        class Grafana:
            def __init__(self): self.put = None
            def call(self, path, body=None, method=None):
                if method == "PUT": self.put = copy.deepcopy(body)
                return copy.deepcopy(selected)
        g = Grafana()
        self.assertTrue(c.datasource(g, self.settings))
        self.assertEqual(g.put["jsonData"], selected["jsonData"])
        self.assertEqual(g.put["url"], "http://172.20.0.3:30090")
        selected["jsonData"]["forgeOwner"] = "foreign"
        g = Grafana()
        with self.assertRaisesRegex(RuntimeError, "foreign"):
            c.datasource(g, self.settings)
        self.assertIsNone(g.put)


if __name__ == "__main__":
    unittest.main()
