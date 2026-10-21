#!/usr/bin/env python3
"""Install the locked AMD64 CI tools into the operator's nonsynced cache."""
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import tarfile
import urllib.request


def main():
    if platform.system() != "Linux" or platform.machine() not in ("x86_64", "amd64"):
        raise SystemExit("Run in Gateway Ubuntu WSL (Linux AMD64).")
    lock = json.loads(Path(__file__).with_name("tools.lock.json").read_text())
    root = Path.home() / ".cache/forge-lab/ci-tools"
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    for item in lock["artifacts"]:
        target = root / item["version"] / item["name"]
        receipt = target.with_suffix(".receipt.json")
        if target.is_file() and receipt.is_file():
            saved = json.loads(receipt.read_text())
            if saved.get("archive_sha256") == item["sha256"] and saved.get("binary_sha256") == hashlib.sha256(target.read_bytes()).hexdigest():
                print("Verified cached tool:", item["name"], flush=True)
                continue
        print("Downloading locked tool:", item["name"], item["version"], flush=True)
        request = urllib.request.Request(item["url"], headers={"User-Agent": "Forge-Lab-CI"})
        with urllib.request.urlopen(request, timeout=120) as response:
            data = response.read(256 * 1024 * 1024 + 1)
        if len(data) > 256 * 1024 * 1024 or hashlib.sha256(data).hexdigest() != item["sha256"]:
            raise SystemExit("Tool archive checksum/size mismatch: " + item["name"])
        if item["format"] == "tar.gz":
            with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as archive:
                member = archive.getmember(item["member"])
                if not member.isfile() or member.size > 256 * 1024 * 1024:
                    raise SystemExit("Expected one regular executable member")
                data = archive.extractfile(member).read()
        target.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        temporary = target.with_suffix(".partial")
        temporary.write_bytes(data)
        temporary.chmod(0o700)
        os.replace(temporary, target)
        receipt.write_text(json.dumps({"archive_sha256": item["sha256"], "binary_sha256": hashlib.sha256(data).hexdigest()}, indent=2) + "\n")
    print("CI tools ready:", root)


if __name__ == "__main__":
    main()
