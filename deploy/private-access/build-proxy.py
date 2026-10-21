#!/usr/bin/env python3
"""Rebuild the locked Caddy source with the reviewed patched dependency graph.

Run without sudo on native Linux ARM64. The installer separately checks the
selected output digest; this script does not install or run a network service.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

HERE = Path(__file__).resolve().parent


def build(output):
    lock = json.loads((HERE / "caddy.lock.json").read_text())["native_build"]
    if os.geteuid() == 0 or os.uname().machine != "aarch64":
        raise RuntimeError("Build without sudo on the native ARM64 host")
    environment = dict(os.environ, GOTOOLCHAIN="local", GOMAXPROCS="2", GOMEMLIMIT="1536MiB", CGO_ENABLED="0",
                       GOOS="linux", GOARCH="arm64", GOARM64="v8.0", GOEXPERIMENT="",
                       GOPROXY="https://proxy.golang.org", GOSUMDB="sum.golang.org", GOPRIVATE="", GONOSUMDB="", GONOPROXY="")
    if subprocess.check_output(["go", "version"], text=True).strip() != "go version go1.27.3 linux/arm64":
        raise RuntimeError("The reviewed Go 1.27.3 Linux ARM64 toolchain is required")
    metadata = json.loads(subprocess.check_output(["go", "mod", "download", "-json", "github.com/caddyserver/caddy/v2@v2.11.7"], env=environment))
    if metadata["Sum"] != lock["module_sum"] or metadata["GoModSum"] != lock["upstream_mod_sum"]:
        raise RuntimeError("Upstream source differs from the reviewed checksum-database identities")
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=False, mode=0o700)
    source = output / "source"
    shutil.copytree(metadata["Dir"], source)
    source.chmod(0o755)
    for path in source.rglob("*"):
        path.chmod(0o755 if path.is_dir() else 0o644)
    for name in ("go.mod", "go.sum"):
        data = (HERE / ("caddy-build." + name)).read_bytes()
        if hashlib.sha256(data).hexdigest() != lock[name + "_sha256"]:
            raise RuntimeError("Reviewed dependency graph changed: " + name)
        (source / name).write_bytes(data)
    main = (HERE / "caddy-main.go.txt").read_bytes()
    if hashlib.sha256(main).hexdigest() != lock["main_sha256"]:
        raise RuntimeError("Reviewed minimal module selection changed")
    entrypoint = source / "cmd/forge-ingress"
    entrypoint.mkdir()
    (entrypoint / "main.go").write_bytes(main)
    subprocess.run(["go", "mod", "download"], cwd=source, env=environment, check=True)
    subprocess.run(["go", "mod", "verify"], cwd=source, env=environment, check=True)
    subprocess.run(["go", "build", "-mod=readonly", "-buildvcs=false", "-p", "2", "-trimpath",
                    "-ldflags=-s -w -buildid= -X github.com/caddyserver/caddy/v2.CustomVersion=v2.11.7-forge.1",
                    "-o", str(output / "caddy"), "./cmd/forge-ingress"], cwd=source, env=environment, check=True)
    actual = hashlib.sha256((output / "caddy").read_bytes()).hexdigest()
    if actual != lock["binary_sha256"]:
        raise RuntimeError("Rebuilt executable differs from the independently selected binary digest: " + actual)
    (output / "verified-build.json").write_text(json.dumps({"format": "forge-caddy-build-v1", **lock}, indent=2) + "\n")
    print("Verified native Caddy:", output / "caddy", actual)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New nonsynced private build directory")
    build(parser.parse_args().output)
