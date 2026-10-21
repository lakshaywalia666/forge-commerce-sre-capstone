"""Seed real failures: broken tests, leaked fixture token and untrusted artifacts."""
import json
import os
from pathlib import Path
import secrets
import shutil
import subprocess
import tempfile

from common import digest, require, write_json
from signing import sign
from verify import verify_bundle


def negative_controls(pipeline):
    tools, work = pipeline.tools, pipeline.work
    secret_fixture = work / "seeded-secret"
    secret_fixture.mkdir(mode=0o700)
    # A newly generated, nonfunctional fixture; never a real registry token.
    token = "gh" + "p_" + "".join(secrets.choice("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789") for _ in range(36))
    (secret_fixture / "fixture.txt").write_text("GITHUB_TOKEN=" + token + "\n")
    pipeline.step("reject-seeded-secret", [tools["gitleaks"], "dir", "--no-banner", "--redact=100", "--report-format", "json", "--report-path", pipeline.bundle / "negative-secret.json", secret_fixture], expected_failure=(1, "leaks found"))
    findings = json.loads((pipeline.bundle / "negative-secret.json").read_text())
    require(any(f["RuleID"] == "github-pat" for f in findings), "Expected GitHub-token fixture detection")
    (secret_fixture / "fixture.txt").unlink()

    broken = work / "seeded-broken-code"
    shutil.copytree(pipeline.source, broken, copy_function=os.link)
    target = broken / "internal/controlplane/ci_negative_test.go"
    require(not target.exists(), "Unexpected negative fixture collision")
    target.write_text('package controlplane\n\nimport "testing"\n\nfunc TestCIIntentionalFailure(t *testing.T) {\n\tt.Fatal("intentional CI failure must block release")\n}\n')
    pipeline.step("reject-broken-code", ["docker", "buildx", "build", "--builder", "default", "--progress", "plain", "--file", "ci/Dockerfile", "--target", "go-check", "--output", "type=cacheonly", "."], cwd=broken, expected_failure=(1, "intentional CI failure must block release"))

    context = work / "seeded-secret-context"
    context.mkdir()
    (context / "Dockerfile").write_text("FROM scratch\nCOPY .env.canary /must-not-exist\n")
    (context / ".dockerignore").write_bytes((pipeline.source / ".dockerignore").read_bytes())
    (context / ".env.canary").write_text("FORGE_SYNTHETIC_CONTEXT_CANARY=not-an-operational-secret\n")
    pipeline.step("reject-secret-copy", ["docker", "buildx", "build", "--builder", "default", "--progress", "plain", "--output", "type=cacheonly", "."], cwd=context, expected_failure=(1, "not found"))


def trust_controls(pipeline):
    outcomes = {}
    with tempfile.TemporaryDirectory(prefix="trust-rejection-", dir=pipeline.work) as temporary:
        root = Path(temporary)
        other_password = secrets.token_urlsafe(40)
        environment = dict(pipeline.environment, COSIGN_PASSWORD=other_password)
        subprocess.run([pipeline.tools["cosign"], "generate-key-pair", "--output-key-prefix", str(root / "other")], env=environment, capture_output=True, check=True, timeout=30)

        def reject(name, expected, alter=None, key=None, source=None):
            clone = root / name
            shutil.copytree(pipeline.bundle, clone, copy_function=os.link)
            if alter:
                alter(clone)
            try:
                verify_bundle(clone, key or pipeline.public, source or pipeline.source_digest, pipeline.tools, pipeline.root / "policies/artifact.rego", acceptance_required=False)
            except RuntimeError as error:
                require(expected in str(error), "Unexpected rejection reason for " + name + ": " + str(error))
                outcomes[name] = "passed"
            else:
                raise RuntimeError("Untrusted artifact was accepted: " + name)

        def replace(name, data):
            def apply(clone):
                target = clone / name
                target.unlink()  # break the hardlink before replacing fixture bytes
                target.write_bytes(data)
            return apply

        original = (pipeline.bundle / "release.json").read_bytes()
        reject("modified-manifest", "Signature verification failed", replace("release.json", original + b" \n"))
        reject("modified-image", "Artifact digest mismatch", replace("app.oci.tar", b"synthetic tamper\n"))
        reject("wrong-signer", "Signature verification failed", key=root / "other.pub")
        reject("replayed-source", "different source snapshot", source="0" * 64)
        reject("missing-signature", "Missing or unsafe artifact", lambda clone: (clone / "release.sigstore.json").unlink())

        def signed_report_error(filename, mutate):
            def apply(clone):
                report = json.loads((clone / filename).read_text())
                mutate(report)
                (clone / filename).unlink()
                write_json(clone / filename, report)
                release = json.loads((clone / "release.json").read_text())
                release["files"][filename] = digest(clone / filename)
                (clone / "release.json").unlink()
                write_json(clone / "release.json", release)
                (clone / "release.sigstore.json").unlink()
                sign(pipeline.tools, clone / "release.json", clone / "release.sigstore.json", pipeline.key, pipeline.password, pipeline.environment)
            return apply

        reject("wrong-scan-architecture", "Scan architecture does not match", signed_report_error("trivy-arm64.json", lambda report: report["Metadata"]["ImageConfig"].update(architecture="amd64")))
        reject("wrong-sbom-subject", "SBOM does not identify", signed_report_error("sbom-arm64.json", lambda report: report["metadata"]["component"].update(version="sha256:" + "0" * 64)))

        def add_untrusted_key(clone):
            (clone / "untrusted.pub").write_bytes((root / "other.pub").read_bytes())

        clone = root / "bundled-key"
        shutil.copytree(pipeline.bundle, clone, copy_function=os.link)
        add_untrusted_key(clone)
        try:
            verify_bundle(clone, clone / "untrusted.pub", pipeline.source_digest, pipeline.tools, pipeline.root / "policies/artifact.rego", acceptance_required=False)
        except RuntimeError as error:
            require("outside the release bundle" in str(error), "Unexpected bundled-key rejection")
            outcomes["bundled-key"] = "passed"
        else:
            raise RuntimeError("A public key supplied by the bundle was accepted")
    print("PASS: eight signature/digest/source/report trust rejection controls.", flush=True)
    return outcomes
