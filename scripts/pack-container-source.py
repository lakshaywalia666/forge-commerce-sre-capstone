#!/usr/bin/env python3
"""Package synthetic build inputs outside synced source; exclude local secrets.
Use this snapshot for remote native builds. Print metadata, never credentials.
"""
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import tarfile

root = Path(__file__).resolve().parent.parent
cache = Path.home() / ".cache/forge-lab/container-builds"
cache.mkdir(parents=True, exist_ok=True)
selected = ["Dockerfile", ".dockerignore", "go.mod", "go.sum", "cmd", "internal", "package.json", "pnpm-lock.yaml", "pnpm-workspace.yaml", ".npmrc", "apps", "deploy/containers", "deploy/observability", "scripts/test-container-native.sh", "scripts/build-observability-dashboard.py", "experiments/observability"]
selected += ["README.md", "docs", "infra/hosts/mac-svr", "scripts/mac.cmd", "scripts/verify-offhost-backup.sh"]
selected += ["ci", "policies", "scripts/ci.cmd"]


def allowed(file):
    parts = file.relative_to(root).parts
    return not any(p in {"node_modules", "dist", "coverage", ".git", "__pycache__"} or p.startswith(".env") for p in parts) and file.suffix not in {".key", ".pem", ".tsbuildinfo", ".log"}


files = {}
for name in selected:
    path = root / name
    for file in ([path] if path.is_file() else path.rglob("*")):
        if file.is_file() and not file.is_symlink() and allowed(file):
            files[file.relative_to(root).as_posix()] = hashlib.sha256(file.read_bytes()).hexdigest()
manifest = json.dumps(dict(sorted(files.items())), separators=(",", ":"))
identity = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + hashlib.sha256(manifest.encode()).hexdigest()[:12]
archive = cache / (identity + ".tar.gz")
with tarfile.open(archive, "w:gz") as bundle:
    for name in sorted(files):
        info = bundle.gettarinfo(str(root / name), arcname=name)
        info.mode, info.uid, info.gid, info.uname, info.gname, info.mtime = 0o644, 0, 0, "", "", 0
        with (root / name).open("rb") as content:
            bundle.addfile(info, content)
metadata = {"id": identity, "archive": str(archive), "sha256": hashlib.sha256(archive.read_bytes()).hexdigest(), "files": files}
(cache / "latest.json").write_text(json.dumps(metadata, indent=2) + "\n")
print(json.dumps({key: value for key, value in metadata.items() if key != "files"}))
