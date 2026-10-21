"""Security boundaries for the root-operated private ingress helpers."""
import importlib.util
import io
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
    def test_wrong_host_denied_before_any_command(self):
        with patch.object(access.os, "geteuid", return_value=0), patch.object(access.socket, "gethostname", return_value="other-host"), patch.object(access, "read") as command:
            with self.assertRaisesRegex(RuntimeError, "enrolled ARM64"):
                access.configure(None)
            command.assert_not_called()

    def test_nonroot_proxy_install_denied_before_download(self):
        with patch.object(proxy.os, "geteuid", return_value=1000), patch.object(proxy, "download") as download:
            with self.assertRaisesRegex(RuntimeError, "Root installation"):
                proxy.install()
            download.assert_not_called()

    def test_tampered_download_never_written(self):
        class Response(io.BytesIO):
            url = "https://release-assets.githubusercontent.com/official-release"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "caddy.tar.gz"
            with patch.object(proxy.urllib.request, "urlopen", return_value=Response(b"modified executable")):
                with self.assertRaisesRegex(RuntimeError, "checksum mismatch"):
                    proxy.download("https://github.com/caddyserver/caddy/releases/download/v2.11.7/test", "0" * 64, path)
            self.assertFalse(path.exists())
            self.assertEqual(list(Path(folder).iterdir()), [])

    def test_nonpublisher_download_denied_without_network(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(proxy.urllib.request, "urlopen") as network:
            with self.assertRaisesRegex(RuntimeError, "Unexpected binary publisher"):
                proxy.download("https://unrelated.invalid/binary", "0" * 64, Path(folder) / "binary")
            network.assert_not_called()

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
