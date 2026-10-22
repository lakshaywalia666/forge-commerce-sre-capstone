#!/usr/bin/env python3
"""Adversarial checks for the add-on import and chart publication boundaries."""
import copy
import hashlib
import importlib.util
import io
import json
from pathlib import Path
import tarfile
import tempfile
import unittest

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("forge_addon_controls", HERE / "addons.py")
a = importlib.util.module_from_spec(spec)
spec.loader.exec_module(a)


def layout(architecture="arm64", user="999:999"):
    files = {"oci-layout": b'{"imageLayoutVersion":"1.0.0"}'}
    def blob(value, media):
        body = json.dumps(value, sort_keys=True).encode()
        sha = hashlib.sha256(body).hexdigest()
        files["blobs/sha256/" + sha] = body
        return {"digest": "sha256:" + sha, "size": len(body), "mediaType": media}
    config = blob({"architecture": architecture, "os": "linux", "config": {"User": user}},
                  "application/vnd.oci.image.config.v1+json")
    manifest = blob({"schemaVersion": 2, "config": config, "layers": []},
                    "application/vnd.oci.image.manifest.v1+json")
    files["index.json"] = json.dumps({"schemaVersion": 2, "manifests": [manifest]}).encode()
    return files, manifest, config


def archive(path, files, extra=None):
    with tarfile.open(path, "w") as tar:
        for name, body in files.items():
            entry = tarfile.TarInfo(name)
            entry.size = len(body)
            tar.addfile(entry, io.BytesIO(body))
        if extra:
            tar.addfile(extra[0], io.BytesIO(extra[1]))


class ImportControls(unittest.TestCase):
    def inspect(self, files, extra=None):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "candidate.tar"
            archive(path, files, extra)
            return a.inspect_archive(path)

    def test_single_native_manifest(self):
        files, manifest, config = layout()
        result = self.inspect(files)
        self.assertEqual(result["manifest"], manifest["digest"])
        self.assertEqual(result["config"], config["digest"])

    def test_reject_platform_and_root(self):
        for arch, user in (("amd64", "999:999"), ("arm64", "0:0"), ("arm64", "root")):
            with self.subTest(arch=arch, user=user), self.assertRaises(RuntimeError):
                self.inspect(layout(arch, user)[0])

    def test_reject_corrupt_or_wrong_size_blob(self):
        files, manifest, config = layout()
        wrong = copy.deepcopy(files)
        wrong["blobs/sha256/" + config["digest"][7:]] += b" "
        with self.assertRaises(RuntimeError):
            self.inspect(wrong)
        index = json.loads(files["index.json"])
        index["manifests"][0]["size"] += 1
        files["index.json"] = json.dumps(index).encode()
        with self.assertRaises(RuntimeError):
            self.inspect(files)

    def test_reject_multiple_manifests(self):
        files, manifest, _ = layout()
        files["index.json"] = json.dumps({"manifests": [manifest, manifest]}).encode()
        with self.assertRaises(RuntimeError):
            self.inspect(files)

    def test_reject_traversal_link_and_duplicate(self):
        files, _, _ = layout()
        for name, kind in (("../../outside", tarfile.REGTYPE), ("blobs/link", tarfile.SYMTYPE),
                           ("index.json", tarfile.REGTYPE), ("device", tarfile.CHRTYPE)):
            with self.subTest(name=name, kind=kind), self.assertRaises(RuntimeError):
                entry = tarfile.TarInfo(name)
                entry.type = kind
                entry.linkname = "/etc/passwd" if kind == tarfile.SYMTYPE else ""
                self.inspect(files, (entry, b""))

    def test_recipe_and_selected_output(self):
        output = json.loads((HERE / "addons/outputs.lock.json").read_text())
        selected = json.loads((HERE / "tools.lock.json").read_text())
        self.assertEqual(output["recipe_sha256"], a.recipe_hash())
        self.assertEqual(selected["argocd"]["image"], output["images"]["argocd"]["image"])
        inputs = json.loads((HERE / "addons/inputs.lock.json").read_text())
        self.assertIn("FROM " + inputs["base_image"], (HERE / "addons/Dockerfile").read_text())
        for item in inputs["sources"]:
            self.assertRegex(item["sha256"], r"^[0-9a-f]{64}$")
            self.assertTrue(item["url"].endswith(item["commit"]))
            self.assertTrue((HERE / "addons/patches" / (item["name"] + ".go.sum")).is_file())

    def test_chart_publication_excludes_operator_files(self):
        with tempfile.TemporaryDirectory() as folder:
            destination = Path(folder) / "chart"
            a.p.copy_chart(HERE, destination)
            self.assertEqual({f.name for f in destination.iterdir()}, {"Chart.yaml", "values.yaml", "templates"})
            self.assertFalse((destination / "addons").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
