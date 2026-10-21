"""Bind a curated build snapshot to the exact clean Git checkout requested by CI."""
import hashlib
import json
from pathlib import Path
import subprocess

from common import require


def git(root, *args):
    return subprocess.check_output(["git", "-C", str(root), *args])


def capture(root, expected_commit, source, manifest):
    require(len(expected_commit) in (40, 64) and all(c in "0123456789abcdef" for c in expected_commit), "Invalid expected Git commit")
    require(git(root, "rev-parse", "HEAD").decode().strip() == expected_commit, "Checkout differs from the triggering Git commit")
    require(not git(root, "status", "--porcelain", "--untracked-files=all").strip(), "Git CI requires a clean checkout")
    algorithm = git(root, "rev-parse", "--show-object-format").decode().strip()
    require(algorithm in ("sha1", "sha256"), "Unsupported Git object format")
    objects = {}
    for row in git(root, "ls-tree", "-rz", "HEAD").split(b"\0"):
        if not row:
            continue
        metadata, name = row.split(b"\t", 1)
        mode, kind, oid = metadata.decode().split()
        objects[name.decode()] = (mode, kind, oid)
    for name in manifest["files"]:
        require(name in objects, "Build input is not tracked by Git: " + name)
        mode, kind, oid = objects[name]
        require(mode in ("100644", "100755") and kind == "blob", "Unsupported Git build input: " + name)
        content = (Path(source) / name).read_bytes()
        actual = hashlib.new(algorithm, b"blob " + str(len(content)).encode() + b"\0" + content).hexdigest()
        require(actual == oid, "Build input bytes differ from the Git object: " + name)
    return {"commit": expected_commit, "tree": git(root, "rev-parse", "HEAD^{tree}").decode().strip(), "object_format": algorithm, "source_sha256": manifest["sha256"]}
