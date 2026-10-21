"""Security boundaries for the root-operated private ingress helpers."""
import importlib.util
import copy
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


def module(name, filename):
    spec = importlib.util.spec_from_file_location(name, Path(__file__).with_name(filename))
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


access = module("forge_access", "configure.py")
proxy = module("forge_proxy", "install-proxy.py")


class BoundaryTests(unittest.TestCase):
    def test_implicit_certificate_policy_and_public_issuer_rejected(self):
        selected = json.loads(Path(__file__).with_name("caddy.json").read_text())
        proxy.validate_local_config(selected)
        for fault in ("implicit", "public", "automatic"):
            bad = copy.deepcopy(selected)
            policy = bad["apps"]["tls"]["automation"]["policies"][0]
            if fault == "implicit":
                policy.pop("subjects")
            elif fault == "public":
                policy["issuers"] = [{"module": "acme"}]
            else:
                bad["apps"]["http"]["servers"]["storefront"]["automatic_https"] = {"disable_redirects": True}
            with self.assertRaisesRegex(RuntimeError, "explicit local issuance"):
                proxy.validate_local_config(bad)

    def test_wrong_host_denied_before_any_command(self):
        with patch.object(access.os, "geteuid", return_value=0), patch.object(access.socket, "gethostname", return_value="other-host"), patch.object(access, "read") as command:
            with self.assertRaisesRegex(RuntimeError, "enrolled ARM64"):
                access.configure(None)
            command.assert_not_called()

    def test_nonroot_proxy_install_denied_before_binary_read(self):
        with patch.object(proxy.os, "geteuid", return_value=1000), patch.object(proxy, "binary_bytes") as binary:
            with self.assertRaisesRegex(RuntimeError, "Root installation"):
                proxy.install(None)
            binary.assert_not_called()

    def test_modified_native_binary_rejected_before_execution(self):
        with tempfile.TemporaryDirectory() as folder:
            binary = Path(folder) / "caddy"
            binary.write_bytes(b"modified executable")
            with self.assertRaisesRegex(RuntimeError, "digest differs"):
                proxy.binary_bytes(binary, "0" * 64)

    def test_symlink_binary_rejected_before_read(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "target"
            target.write_bytes(b"retained")
            link = Path(folder) / "link"
            link.symlink_to(target)
            with self.assertRaisesRegex(RuntimeError, "regular rebuilt"):
                proxy.binary_bytes(link, "0" * 64)

    def test_symlink_write_denied_even_if_contents_match(self):
        with tempfile.TemporaryDirectory() as folder:
            real = Path(folder) / "real"
            real.write_bytes(b"retained")
            link = Path(folder) / "link"
            link.symlink_to(real)
            with self.assertRaisesRegex(RuntimeError, "symlink"):
                proxy.write(link, b"retained", 0o644)
            self.assertEqual(real.read_bytes(), b"retained")


if __name__ == "__main__":
    unittest.main(verbosity=2)
