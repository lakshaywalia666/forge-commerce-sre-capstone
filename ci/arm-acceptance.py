#!/usr/bin/env python3
"""Run only this release's disposable ARM64 suite on the Mac over SSH."""
import hashlib
import json
from pathlib import Path
import platform
import shutil
import socket
import subprocess

from common import oci_identity, verify_loaded_image


def main():
    root = Path.cwd().resolve()
    allowed = Path.home() / ".cache/forge-lab/ci-acceptance"
    if socket.gethostname() != "mac-svr" or platform.machine() != "aarch64" or not root.is_relative_to(allowed.resolve()):
        raise SystemExit("Expected mac-svr ARM64 and a scoped CI acceptance directory")
    if shutil.disk_usage(root).free < 1536 * 1024 * 1024:
        raise SystemExit("Less than 1.5 GiB free; stop rather than prune or resize")
    receipt = json.loads((root / "receipt.json").read_text())
    for name in ("app.oci.tar", "tests.oci.tar"):
        checksum = hashlib.file_digest((root / name).open("rb"), "sha256").hexdigest()
        if checksum != receipt["files"][name]:
            raise SystemExit("Transferred archive digest mismatch")
        subprocess.run(["docker", "image", "load", "--input", str(root / name)], check=True)
    for image, name in ((receipt["app"], "app.oci.tar"), (receipt["tests"], "tests.oci.tar")):
        loaded = json.loads(subprocess.check_output(["docker", "image", "inspect", image]))[0]
        verify_loaded_image(loaded, oci_identity(root / name, "linux/arm64"))
    subprocess.run(["bash", "scripts/test-container-native.sh", receipt["app"], receipt["tests"]], check=True, timeout=1200)
    (root / "verified.json").write_text(json.dumps({"platform": "linux/arm64", "files": receipt["files"], "disposable_acceptance_passed": True}, indent=2) + "\n")
    # Only the two exact newly transferred archives are removed, never images,
    # live volumes, retained receipts or broad Docker caches.
    for name in ("app.oci.tar", "tests.oci.tar"):
        (root / name).unlink()
    print("PASS: native ARM64 acceptance for the transferred archive digests.")


if __name__ == "__main__":
    main()
