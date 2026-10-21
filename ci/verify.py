#!/usr/bin/env python3
"""Verify a local release with an independently selected trust key/source digest."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tarfile

from common import canonical, digest, inspect_oci, require, safe_file, tool_paths


def verify_bundle(bundle, key, expected_source, tools, policy, acceptance_required=True, expected_commit=None):
    bundle, key = Path(bundle).resolve(), Path(key).resolve()
    require(not key.is_relative_to(bundle), "Select a trusted public key outside the release bundle")
    require(len(expected_source) == 64 and all(c in "0123456789abcdef" for c in expected_source), "Expected source must be a SHA256 digest selected by the verifier")
    manifest = safe_file(bundle, "release.json")
    signature = safe_file(bundle, "release.sigstore.json")
    # This private-lab mode intentionally uses a pinned public key without Rekor.
    result = subprocess.run([tools["cosign"], "verify-blob", "--key", str(key), "--bundle", str(signature), "--insecure-ignore-tlog", str(manifest)], capture_output=True, text=True, timeout=30)
    require(result.returncode == 0, "Signature verification failed")
    release = json.loads(manifest.read_text())
    require(release.get("source_sha256") == expected_source, "Release is for a different source snapshot")
    files = release.get("files", {})
    mandatory = {"source-manifest.json", "source.tar.gz", "app.oci.tar", "tests.oci.tar", "source-secrets.json", "sbom-amd64.json", "sbom-arm64.json", "trivy-amd64.json", "trivy-arm64.json", "dependency-vulns.json", "scan-bindings.json", "build-app.json", "build-tests.json"}
    require(mandatory <= set(files), "Required release evidence is missing")
    for name, checksum in files.items():
        require(digest(safe_file(bundle, name)) == checksum, "Artifact digest mismatch: " + name)
    if "git" in release or expected_commit is not None:
        require("git-source.json" in files, "Git identity evidence is missing")
        identity = json.loads(safe_file(bundle, "git-source.json").read_text())
        require(identity == release.get("git") and identity.get("source_sha256") == expected_source, "Git identity does not bind this source snapshot")
        require(identity.get("object_format") in ("sha1", "sha256"), "Invalid Git object format")
        length = 40 if identity["object_format"] == "sha1" else 64
        require(all(len(identity.get(k, "")) == length and all(c in "0123456789abcdef" for c in identity[k]) for k in ("commit", "tree")), "Invalid Git object identity")
        if expected_commit is not None:
            require(identity["commit"] == expected_commit, "Release differs from the expected Git commit")
    source = json.loads(safe_file(bundle, "source-manifest.json").read_text())
    require(source["sha256"] == expected_source == hashlib.sha256(canonical(source["files"])).hexdigest(), "Source manifest digest mismatch")
    with tarfile.open(safe_file(bundle, "source.tar.gz"), "r:gz") as archive:
        members = archive.getmembers()
        require(len(members) == len(source["files"]), "Source archive inventory mismatch")
        seen = set()
        for member in members:
            require(member.isfile() and member.name not in seen and member.size <= 8 * 1024 * 1024, "Unsafe source archive")
            seen.add(member.name)
            require(member.name in source["files"] and hashlib.sha256(archive.extractfile(member).read()).hexdigest() == source["files"][member.name], "Source archive file mismatch")
    images = inspect_oci(safe_file(bundle, "app.oci.tar"))
    require(images == release["images"], "Image descriptors/configuration differ from signed release")
    require(json.loads(safe_file(bundle, "source-secrets.json").read_text()) == [], "Source secret findings remain")
    for name in ("dependency-vulns.json", "trivy-amd64.json", "trivy-arm64.json"):
        scan = json.loads(safe_file(bundle, name).read_text())
        require(scan.get("SchemaVersion") == 2 and "Results" in scan, "Invalid vulnerability report")
        vulnerabilities = [v for result in scan["Results"] for v in result.get("Vulnerabilities", []) if v.get("Severity") in ("HIGH", "CRITICAL")]
        require(not vulnerabilities, "High/Critical vulnerability gate failed")
        if name == "dependency-vulns.json":
            require({"gomod", "pnpm"} <= {r.get("Type") for r in scan["Results"]}, "Required dependency lockfile was not scanned")
    for arch in ("amd64", "arm64"):
        scan = json.loads(safe_file(bundle, "trivy-" + arch + ".json").read_text())
        require(scan.get("Metadata", {}).get("ImageConfig", {}).get("architecture") == arch, "Scan architecture does not match its release platform")
        sbom = json.loads(safe_file(bundle, "sbom-" + arch + ".json").read_text())
        require(sbom.get("bomFormat") == "CycloneDX" and len(sbom.get("components", [])) > 0, "Missing or empty CycloneDX SBOM")
        require(sbom.get("metadata", {}).get("component", {}).get("version") == images["linux/" + arch]["digest"], "SBOM does not identify its platform manifest")
    policy_input = {"signature_verified": True, "release": release, "expected_source": expected_source}
    result = subprocess.run([tools["opa"], "eval", "--stdin-input", "--format", "json", "--data", str(policy), "data.forge.artifact.allow"], input=canonical(policy_input), capture_output=True, timeout=20)
    require(result.returncode == 0, "OPA evaluation failed")
    decision = json.loads(result.stdout)
    require(decision.get("result", [{}])[0].get("expressions", [{}])[0].get("value") is True, "Artifact trust policy denied the release")
    if acceptance_required:
        acceptance = safe_file(bundle, "acceptance.json")
        receipt_signature = safe_file(bundle, "acceptance.sigstore.json")
        result = subprocess.run([tools["cosign"], "verify-blob", "--key", str(key), "--bundle", str(receipt_signature), "--insecure-ignore-tlog", str(acceptance)], capture_output=True, text=True, timeout=30)
        require(result.returncode == 0, "Acceptance receipt signature verification failed")
        receipt = json.loads(acceptance.read_text())
        controls = {"modified-manifest", "modified-image", "wrong-signer", "replayed-source", "missing-signature", "bundled-key", "wrong-scan-architecture", "wrong-sbom-subject"}
        require(receipt.get("release_sha256") == digest(manifest) and receipt.get("source_sha256") == expected_source, "Acceptance receipt does not bind this release")
        require(set(receipt.get("trust_controls", {})) == controls and all(v == "passed" for v in receipt["trust_controls"].values()), "Trust rejection acceptance is incomplete")
    return release


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--key", type=Path, required=True)
    parser.add_argument("--expected-source", required=True)
    parser.add_argument("--expected-commit")
    arguments = parser.parse_args()
    verify_bundle(arguments.bundle, arguments.key, arguments.expected_source, tool_paths(), Path(__file__).resolve().parent.parent / "policies/artifact.rego", expected_commit=arguments.expected_commit)
    print("PASS: signature, source, artifact hashes, OCI descriptors/provenance, scans, SBOMs and OPA trust policy.")


if __name__ == "__main__":
    try:
        main()
    except (RuntimeError, KeyError, ValueError, OSError) as error:
        raise SystemExit("DENIED: " + str(error))
