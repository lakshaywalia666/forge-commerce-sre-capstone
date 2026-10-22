#!/usr/bin/env python3
"""Build, test, scan and sign a private local release; publish/deploy nothing."""
import argparse
import fcntl
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import secrets
import shutil
import subprocess
import sys
import tarfile
import time

from common import digest, inspect_oci, require, snapshot, tool_paths, write_json
from signing import initialize, sign
from verify import verify_bundle
from selftest import negative_controls, trust_controls


class Pipeline:
    def __init__(self, root, expected_commit=None):
        self.root = root
        self.tools = tool_paths()
        self.key, self.password, self.public = initialize(self.tools, root)
        self.identity = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + secrets.token_hex(4)
        self.work = Path.home() / ".cache/forge-lab/ci/runs" / self.identity
        self.work.mkdir(parents=True, mode=0o700)
        self.source, self.bundle = self.work / "source", self.work / "bundle"
        self.source.mkdir()
        self.bundle.mkdir()
        (self.bundle / "logs").mkdir()
        self.checks = {}
        endpoint = subprocess.check_output(["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"], text=True).strip()
        require(endpoint.startswith("unix://"), "Build only on Gateway's local Docker socket, never a remote workload daemon")
        docker_config = self.work / "public-docker-config"
        docker_config.mkdir(mode=0o700)
        write_json(docker_config / "config.json", {"auths": {}})
        # Do not propagate registry/cloud credentials, agents or signing secrets.
        self.environment = {"PATH": os.environ["PATH"], "HOME": str(Path.home()), "LANG": "C.UTF-8", "DOCKER_HOST": endpoint, "DOCKER_CONFIG": str(docker_config), "TRIVY_CACHE_DIR": str(Path.home() / ".cache/forge-lab/ci-trivy")}
        self.source_digest = snapshot(root, self.source, self.bundle)
        self.git = None
        if expected_commit:
            from git_source import capture
            self.git = capture(root, expected_commit, self.source, json.loads((self.bundle / "source-manifest.json").read_text()))
            write_json(self.bundle / "git-source.json", self.git)
        self.app = "forge-commerce:ci-" + self.source_digest[:16]
        self.tests = "forge-commerce-tests:ci-" + self.source_digest[:16]
        print("CI run:", self.work, flush=True)
        print("Expected source SHA256:", self.source_digest, flush=True)

    def step(self, name, command, timeout=1200, cwd=None, expected_failure=None):
        start = time.monotonic()
        print("START", name, flush=True)
        log = self.bundle / "logs" / (name + ".txt")
        with log.open("wb") as output:
            result = subprocess.run([str(a) for a in command], cwd=cwd or self.source, env=self.environment, stdout=output, stderr=subprocess.STDOUT, timeout=timeout)
        if expected_failure is None:
            passed = result.returncode == 0
        else:
            passed = result.returncode == expected_failure[0] and expected_failure[1] in log.read_text(errors="replace")
        require(passed, "Step failed: " + name + "; inspect " + str(log))
        self.checks[name] = {"status": "passed", "seconds": round(time.monotonic() - start, 2), "log": "logs/" + log.name}
        print("PASS", name, self.checks[name]["seconds"], "seconds", flush=True)

    def build(self):
        self.step("source-secrets", [self.tools["gitleaks"], "dir", "--no-banner", "--redact=100", "--report-format", "json", "--report-path", self.bundle / "source-secrets.json", self.source])
        self.step("trust-policy-tests", [self.tools["opa"], "test", "policies", "--verbose"])
        self.step("release-control-tests", [sys.executable, "ci/test_release_control.py"])
        self.step("private-ingress-controls", [sys.executable, "deploy/private-access/test_configure.py"])
        self.step("monitoring-budget-consistency", [sys.executable, "deploy/containers/test_observability_budgets.py"])
        common = ["docker", "buildx", "build", "--builder", "default", "--progress", "plain"]
        self.step("unit-race-frontend", common + ["--file", "ci/Dockerfile", "--target", "checks", "--build-arg", "CI_RUN_ID=" + self.identity, "--output", "type=local,dest=" + str(self.bundle / "unit-results"), "."])
        self.step("dependency-vulns", [self.tools["trivy"], "fs", "--scanners", "vuln", "--include-dev-deps", "--severity", "HIGH,CRITICAL", "--exit-code", "1", "--format", "json", "--output", self.bundle / "dependency-vulns.json", "--timeout", "5m", self.source], timeout=420)
        for target, name, tag in (("final", "app", self.app), ("integration-test", "tests", self.tests)):
            self.step("build-" + name, common + ["--platform", "linux/amd64,linux/arm64", "--target", target, "--build-arg", "SOURCE_DATE_EPOCH=0", "--provenance=mode=max,version=v1", "--tag", tag, "--metadata-file", self.bundle / ("build-" + name + ".json"), "--output", "type=oci,dest=" + str(self.bundle / (name + ".oci.tar")), "."])
            self.step("load-" + name, ["docker", "image", "load", "--input", self.bundle / (name + ".oci.tar")])
        images = inspect_oci(self.bundle / "app.oci.tar")
        require(all(image["provenance"] for image in images.values()), "BuildKit provenance missing for a platform")
        self.step("loaded-image-identity", [sys.executable, "ci/test_image_identity.py", self.bundle / "app.oci.tar", self.bundle / "tests.oci.tar"])
        layout = self.work / "runtime-oci-layout"
        layout.mkdir()
        with tarfile.open(self.bundle / "app.oci.tar", "r:*") as archive:
            archive.extractall(layout, filter="data")
        bindings = {}
        self.step("integration-amd64", ["bash", "scripts/test-container-native.sh", self.app, self.tests])
        for arch in ("amd64", "arm64"):
            # Trivy's --input OCI reader ignores --platform on a multi-image
            # layout. Give it exactly the selected manifest, retaining its blobs.
            selected = self.work / ("scan-layout-" + arch)
            selected.mkdir()
            shutil.copytree(layout / "blobs", selected / "blobs", copy_function=os.link)
            shutil.copyfile(layout / "oci-layout", selected / "oci-layout")
            image = images["linux/" + arch]
            manifest_path = layout / "blobs/sha256" / image["digest"][7:]
            media_type = json.loads(manifest_path.read_text())["mediaType"]
            write_json(selected / "index.json", {"schemaVersion": 2, "mediaType": "application/vnd.oci.image.index.v1+json", "manifests": [{"mediaType": media_type, "digest": image["digest"], "size": manifest_path.stat().st_size, "platform": {"os": "linux", "architecture": arch}}]})
            self.step("scan-" + arch, [self.tools["trivy"], "image", "--input", selected, "--platform", "linux/" + arch, "--scanners", "vuln", "--severity", "HIGH,CRITICAL", "--exit-code", "1", "--format", "json", "--output", self.bundle / ("trivy-" + arch + ".json"), "--timeout", "5m"], timeout=420)
            self.step("sbom-" + arch, [self.tools["syft"], "scan", "oci-archive:" + str(self.bundle / "app.oci.tar"), "--platform", "linux/" + arch, "--output", "cyclonedx-json=" + str(self.bundle / ("sbom-" + arch + ".json"))])
            scan = json.loads((self.bundle / ("trivy-" + arch + ".json")).read_text())
            sbom = json.loads((self.bundle / ("sbom-" + arch + ".json")).read_text())
            require(scan["Metadata"]["ImageConfig"].get("architecture") == arch, "Scanner selected the wrong architecture")
            require(sbom["metadata"]["component"].get("version") == image["digest"], "SBOM selected a different manifest")
            bindings[arch] = {"image_manifest": image["digest"], "trivy_architecture": arch, "sbom_manifest": sbom["metadata"]["component"]["version"]}
        write_json(self.bundle / "scan-bindings.json", bindings)
        self.checks["scan-platform-binding"] = {"status": "passed"}
        return images

    def arm_acceptance(self):
        config = subprocess.check_output(["ssh", "-G", "forge-mac"], text=True)
        require("hostname 100.64.68.77\n" in config, "forge-mac must target the pinned Tailscale address")
        remote = "/home/lw/.cache/forge-lab/ci-acceptance/" + self.identity
        self.step("arm-prepare", ["ssh", "forge-mac", "mkdir -p -- " + remote + "/scripts " + remote + "/deploy/containers"])
        self.step("kubernetes-manifest-transfer", ["scp", "-r", self.source / "deploy/kubernetes", "forge-mac:" + remote + "/deploy/"])
        self.step("kubernetes-manifest-controls", ["ssh", "forge-mac", "python3 " + remote + "/deploy/kubernetes/profile.py check"])
        self.step("kubernetes-monitoring-config-controls", ["ssh", "forge-mac", "python3 " + remote + "/deploy/kubernetes/monitoring/reconcile.py check"])
        receipt = self.work / "arm-receipt.json"
        write_json(receipt, {"app": self.app, "tests": self.tests, "files": {name: digest(self.bundle / name) for name in ("app.oci.tar", "tests.oci.tar")}})
        for name in ("app.oci.tar", "tests.oci.tar"):
            self.step("arm-transfer-" + name.split(".")[0], ["scp", self.bundle / name, "forge-mac:" + remote + "/" + name], timeout=1200)
        for origin, destination in ((receipt, "receipt.json"), (self.source / "ci/arm-acceptance.py", "arm-acceptance.py"), (self.source / "ci/common.py", "common.py"), (self.source / "scripts/test-container-native.sh", "scripts/test-container-native.sh"), (self.source / "deploy/containers/broker_config.py", "deploy/containers/broker_config.py")):
            self.step("arm-transfer-" + Path(destination).stem, ["scp", origin, "forge-mac:" + remote + "/" + destination])
        self.step("integration-arm64", ["ssh", "-o", "ServerAliveInterval=20", "forge-mac", "cd " + remote + " && python3 arm-acceptance.py"], timeout=1500)
        self.step("arm-receipt", ["scp", "forge-mac:" + remote + "/verified.json", self.bundle / "arm-verified.json"])

    def release(self, images):
        # Imported only after all build/test work; signing material is never
        # passed to Docker or the source snapshot.
        negative_controls(self)
        self.checks["negative-controls"] = {"status": "passed"}
        files = {file.relative_to(self.bundle).as_posix(): digest(file) for file in self.bundle.rglob("*") if file.is_file()}
        release = {"schema": "forge-release-v1", "builder": "forge-local-ci/v1", "source_sha256": self.source_digest, "created_at": datetime.now(timezone.utc).isoformat(), "images": images, "checks": self.checks, "files": files, "tools": json.loads((self.source / "ci/tools.lock.json").read_text()), "trust_scope": "Operator-controlled local lab; no SLSA level, public log, hosted CI or deployment claim"}
        if self.git:
            release["git"] = self.git
        write_json(self.bundle / "release.json", release)
        sign(self.tools, self.bundle / "release.json", self.bundle / "release.sigstore.json", self.key, self.password, self.environment)
        verify_bundle(self.bundle, self.public, self.source_digest, self.tools, self.root / "policies/artifact.rego", acceptance_required=False)
        outcomes = trust_controls(self)
        write_json(self.bundle / "acceptance.json", {"release_sha256": digest(self.bundle / "release.json"), "source_sha256": self.source_digest, "trust_controls": outcomes})
        sign(self.tools, self.bundle / "acceptance.json", self.bundle / "acceptance.sigstore.json", self.key, self.password, self.environment)
        verify_bundle(self.bundle, self.public, self.source_digest, self.tools, self.root / "policies/artifact.rego")
        write_json(self.work / "verified.json", {"bundle": str(self.bundle), "source_sha256": self.source_digest, "git": self.git, "trusted_public_key_sha256": digest(self.public), "release_sha256": digest(self.bundle / "release.json"), "all_acceptance_passed": True})
        write_json(self.work.parent.parent / "latest.json", json.loads((self.work / "verified.json").read_text()))
        print("PASS: local CI, both native integration suites, signed release and rejection controls.", flush=True)
        print("Release bundle:", self.bundle, flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--init-key", action="store_true", help="Generate/reuse local lab key and enroll only its public key")
    parser.add_argument("--expected-commit", help="Require every selected source byte to match this clean Git checkout")
    args = parser.parse_args()
    require(platform.system() == "Linux" and platform.machine() == "x86_64", "Run on Gateway Ubuntu WSL AMD64")
    os.umask(0o077)
    root = Path(__file__).resolve().parent.parent
    if args.init_key:
        _, _, public = initialize(tool_paths(), root)
        print("Trusted public key:", public, "SHA256:", digest(public))
        return
    lockdir = Path.home() / ".cache/forge-lab/ci"
    lockdir.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock = (lockdir / "pipeline.lock").open("a")
    fcntl.flock(lock, fcntl.LOCK_EX)
    pipeline = Pipeline(root, args.expected_commit)
    try:
        images = pipeline.build()
        pipeline.arm_acceptance()
        pipeline.release(images)
    except BaseException:
        write_json(pipeline.work / "failed.json", {"completed_checks": pipeline.checks, "source_sha256": pipeline.source_digest, "release_accepted": False})
        raise


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, subprocess.SubprocessError, OSError) as error:
        raise SystemExit("CI FAILED: " + str(error))
