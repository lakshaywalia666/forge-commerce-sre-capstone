#!/usr/bin/env python3
"""Build checksum-locked ARM64 lab add-ons; scan before import or rollout.

These are locally maintained derivatives, not unmodified vendor releases. The
Argo flavour supplies Core/Helm/Kustomize, without UI assets, Git LFS or Pebble.
No scanner exclusions, severity overrides or public registry publication exist.
"""
import argparse
from datetime import datetime, timezone
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import tarfile
import tempfile
import urllib.request

HERE = Path(__file__).resolve().parent
RECIPE = HERE / "addons"
CACHE = Path.home() / ".cache/forge-lab/kubernetes/addons"
spec = importlib.util.spec_from_file_location("forge_addon_profile", HERE / "profile.py")
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)


def recipe_files():
    selected = [Path(__file__), RECIPE / "inputs.lock.json", *sorted(RECIPE.glob("*Dockerfile")),
                RECIPE / ".dockerignore", *sorted((RECIPE / "patches").glob("*"))]
    return {str(f.relative_to(HERE)): hashlib.sha256(f.read_bytes()).hexdigest() for f in selected if f.is_file()}


def recipe_hash():
    return hashlib.sha256(json.dumps(recipe_files(), sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def inspect_archive(path):
    """Validate every file before Docker/containerd sees an archive."""
    with tarfile.open(path) as archive:
        members = archive.getmembers()
        p.require(len(members) <= 2000 and sum(m.size for m in members) <= 2 * 1024**3, "Unexpected add-on archive size")
        files = {}
        for member in members:
            name = member.name.removeprefix("./").rstrip("/")
            p.require(member.isdir() or member.isfile(), "Links/devices forbidden in image archive")
            if member.isdir():
                p.require(name in ("", "blobs", "blobs/sha256"), "Unexpected archive directory")
                continue
            p.require(name not in files, "Duplicate archive entry")
            p.require(name in ("index.json", "oci-layout") or re.fullmatch(r"blobs/sha256/[0-9a-f]{64}", name), "Unsafe archive path")
            body = archive.extractfile(member).read()
            if name.startswith("blobs/"):
                p.require(hashlib.sha256(body).hexdigest() == name.rsplit("/", 1)[1], "Corrupt image blob")
            files[name] = body
        p.require(json.loads(files["oci-layout"])["imageLayoutVersion"] == "1.0.0", "Expected OCI layout")
        def blob(desc):
            p.require(re.fullmatch(r"sha256:[0-9a-f]{64}", desc["digest"]), "Invalid descriptor digest")
            body = files["blobs/sha256/" + desc["digest"][7:]]
            p.require(len(body) == desc["size"], "Wrong descriptor length")
            return body
        index = json.loads(files["index.json"])
        # BuildKit may wrap the platform manifest in a single image index.
        selected = index["manifests"]
        while len(selected) == 1 and "index" in selected[0]["mediaType"]:
            selected = json.loads(blob(selected[0]))["manifests"]
        p.require(len(selected) == 1, "Expected exactly one native platform, without attestations")
        desc = selected[0]
        manifest = json.loads(blob(desc))
        config = json.loads(blob(manifest["config"]))
        for layer in manifest["layers"]:
            blob(layer)
        p.require(config["architecture"] == "arm64" and config["os"] == "linux", "Wrong add-on platform")
        p.require(config["config"]["User"] in ("999:999", "65534:65534"), "Add-on must run non-root")
        return {"manifest": desc["digest"], "config": manifest["config"]["digest"], "user": config["config"]["User"],
                "labels": config["config"].get("Labels", {})}


def scan(archive, name, folder):
    identity = inspect_archive(archive)
    report = folder / (name + ".trivy.json")
    # This Trivy OCI reader accepts a directory, not an OCI tar. Validate the
    # full archive first, then give it exactly the selected platform manifest.
    with tempfile.TemporaryDirectory(dir=folder) as temporary:
        layout = Path(temporary)
        with tarfile.open(archive) as tar:
            tar.extractall(layout, filter="data")
        manifest = layout / "blobs/sha256" / identity["manifest"][7:]
        (layout / "index.json").write_text(json.dumps({"schemaVersion": 2, "manifests": [{
            "mediaType": "application/vnd.oci.image.manifest.v1+json", "digest": identity["manifest"],
            "size": manifest.stat().st_size, "platform": {"os": "linux", "architecture": "arm64"}}]}))
        p.run(["trivy", "image", "--input", layout, "--platform", "linux/arm64", "--scanners", "vuln",
               "--severity", "HIGH,CRITICAL", "--exit-code", "1", "--format", "json", "--output", report, "--timeout", "5m"], timeout=360)
    data = json.loads(report.read_text())
    p.require(data["Metadata"]["ImageConfig"]["architecture"] == "arm64", "Scanner platform mismatch")
    p.require(not any(r.get("Vulnerabilities") for r in data.get("Results", [])), "High/Critical findings block import")
    sbom = folder / (name + ".sbom.json")
    p.run(["syft", "scan", "oci-archive:" + str(archive), "--platform", "linux/arm64", "--output",
           "cyclonedx-json=" + str(sbom)], timeout=180)
    p.require(json.loads(sbom.read_text())["metadata"]["component"]["version"] == identity["manifest"],
              "SBOM selected a different manifest")
    return {"report_sha256": p.sha(report), "sbom_sha256": p.sha(sbom), "high": 0, "critical": 0,
            "scanned_at": datetime.now(timezone.utc).isoformat()}


def flags(item, binary):
    value = "-s -w"
    if binary == "argocd":
        value += " -X github.com/argoproj/argo-cd/v3/common.version=3.5.6+forge.1"
        value += " -X github.com/argoproj/argo-cd/v3/common.gitCommit=" + item["commit"]
        value += " -X github.com/argoproj/argo-cd/v3/common.extraBuildInfo=forge-core-security-patch"
    elif binary == "helm":
        value += " -X helm.sh/helm/v4/internal/version.version=v4.3.1+forge.1"
    elif binary == "kustomize":
        value += " -X sigs.k8s.io/kustomize/api/provenance.version=v5.8.3+forge.1"
    elif binary in ("prometheus", "promtool"):
        value += " -X github.com/prometheus/common/version.Version=" + item["version"].removeprefix("v")
        value += " -X github.com/prometheus/common/version.Revision=" + item["commit"]
    return value


def build(record=False):
    inputs = json.loads((RECIPE / "inputs.lock.json").read_text())
    p.require(p.run(["go", "version"]).stdout.split()[2] == inputs["go_version"], "Use the reviewed Go toolchain")
    CACHE.mkdir(parents=True, exist_ok=True, mode=0o700)
    recipe = recipe_hash()
    folder = CACHE / recipe
    folder.mkdir(exist_ok=True, mode=0o700)
    bins = folder / "bin"
    bins.mkdir(exist_ok=True)
    env = {"PATH": os.environ["PATH"], "HOME": str(Path.home()), "LANG": "C.UTF-8", "GOTOOLCHAIN": "local",
           "GOPROXY": "https://proxy.golang.org", "GOSUMDB": "sum.golang.org", "CGO_ENABLED": "0",
           "GOOS": "linux", "GOARCH": "arm64", "GOMAXPROCS": "2", "GOFLAGS": "-p=2"}
    binary_hashes = {}
    for item in inputs["sources"]:
        archive = CACHE / (item["name"] + "-" + item["sha256"] + ".tar.gz")
        if not archive.exists():
            with urllib.request.urlopen(item["url"], timeout=90) as response:
                body = response.read(128 * 1024**2)
            p.require(hashlib.sha256(body).hexdigest() == item["sha256"], "Source archive checksum mismatch")
            archive.write_bytes(body)
        p.require(p.sha(archive) == item["sha256"], "Cached source checksum mismatch")
        source_parent = folder / item["name"]
        # Extract only regular files/directories; upstream malicious-link test
        # fixtures are intentionally omitted, never followed into host paths.
        source_parent.mkdir(exist_ok=True)
        def safe(member, destination):
            return tarfile.data_filter(member, destination) if member.isfile() or member.isdir() else None
        with tarfile.open(archive) as tar:
            tar.extractall(source_parent, filter=safe)
        source = source_parent / item["prefix"] / item["module"]
        for name in ("go.mod", "go.sum"):
            shutil.copyfile(RECIPE / "patches" / (item["name"] + "." + name), source / name)
        targets = item["binaries"] if "binaries" in item else [{"name": item["name"], "package": item["package"]}]
        for target in targets:
            print("BUILD", target["name"], flush=True)
            import subprocess
            subprocess.run(["go", "build", "-mod=readonly", "-trimpath", "-ldflags=" + flags(item, target["name"]),
                            "-o", str(bins / target["name"]), target["package"]], cwd=source, env=env, check=True)
            binary_hashes[target["name"]] = p.sha(bins / target["name"])
    # Constrain the Docker client to public pulls, excluding saved registries.
    docker_config = folder / "docker-config"
    docker_config.mkdir(exist_ok=True, mode=0o700)
    p.write(docker_config / "config.json", {"auths": {}})
    images = {}
    for name, image in inputs["images"].items():
        context = folder / ("context-" + name)
        (context / "bin").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(RECIPE / image["dockerfile"], context / "Dockerfile")
        shutil.copyfile(RECIPE / ".dockerignore", context / ".dockerignore")
        for binary in image["binaries"]:
            shutil.copyfile(bins / binary, context / "bin" / binary)
        archive = folder / (name + ".oci.tar")
        print("IMAGE", name, flush=True)
        p.run(["docker", "--config", docker_config, "buildx", "build", "--platform", "linux/arm64", "--provenance=false",
               "--build-arg", "SOURCE_DATE_EPOCH=0", "--build-arg", "FORGE_RECIPE=" + recipe, "--tag", image["tag"],
               "--output", "type=oci,rewrite-timestamp=true,dest=" + str(archive), context], timeout=600)
        identity = inspect_archive(archive)
        p.require(identity["labels"].get("io.forge.lab.recipe") == recipe, "Image recipe label mismatch")
        gate = scan(archive, name, folder)
        images[name] = {"image": image["tag"].rsplit(":", 1)[0] + "@" + identity["manifest"], **identity}
        print("PASS: zero High/Critical findings:", name, flush=True)
        p.write(folder / (name + ".receipt.json"), {"archive_sha256": p.sha(archive), "identity": identity, "scan": gate,
                "recipe_sha256": recipe, "binary_sha256": binary_hashes})
    result = {"schema": "forge-addon-outputs-v1", "recipe_sha256": recipe, "binary_sha256": binary_hashes, "images": images}
    if record:
        p.write(RECIPE / "outputs.lock.json", result)
    else:
        p.require(result == json.loads((RECIPE / "outputs.lock.json").read_text()), "Rebuilt outputs differ from reviewed lock")
    print("PASS: source-bound add-on build and scan gates; no runtime changes", flush=True)
    return result


def install():
    output = json.loads((RECIPE / "outputs.lock.json").read_text())
    p.require(output["recipe_sha256"] == recipe_hash(), "Build recipe changed; rebuild and review output pins")
    folder = CACHE / output["recipe_sha256"]
    for name, selected in output["images"].items():
        archive = folder / (name + ".oci.tar")
        receipt = json.loads((folder / (name + ".receipt.json")).read_text())
        p.require(p.sha(archive) == receipt["archive_sha256"], "Archive differs from its build receipt")
        identity = inspect_archive(archive)
        p.require(all(identity[k] == selected[k] for k in ("manifest", "config", "user", "labels")), "Unreviewed add-on image")
        scan(archive, name, folder)  # Current advisory data, never an old scan exemption.
        remote = "/tmp/forge-addon-" + name + ".tar"
        p.run(["docker", "cp", archive, p.NODE + ":" + remote], timeout=120)
        p.run(["docker", "exec", p.NODE, "ctr", "images", "import", remote], timeout=180)
        tag = json.loads((RECIPE / "inputs.lock.json").read_text())["images"][name]["tag"]
        p.run(["docker", "exec", p.NODE, "ctr", "images", "tag", "--force", tag, selected["image"]])
        resolved = json.loads(p.run(["docker", "exec", p.NODE, "crictl", "inspecti", selected["image"]]).stdout)
        p.require(resolved["status"]["id"] == selected["config"], "CRI add-on platform binding mismatch")
        p.run(["docker", "exec", p.NODE, "rm", remote])
    print("PASS: reviewed and freshly scanned add-ons imported; deployments unchanged", flush=True)


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("command", choices=("build", "install"))
    args.add_argument("--record", action="store_true", help="Write output pins for operator review; deploy nothing")
    options = args.parse_args()
    os.umask(0o077)
    p.guard()
    p.owned_node()
    before = p.primary()
    build(options.record) if options.command == "build" else install()
    p.require(p.primary() == before, "Primary changed during add-on preparation")


if __name__ == "__main__":
    main()
