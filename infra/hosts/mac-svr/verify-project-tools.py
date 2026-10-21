#!/usr/bin/env python3
"""Operator CLI smoke checks using synthetic fixtures and no cloud/cluster.
Scans target disposable fixtures only; the live app receives read-only health
requests. The report is evidence of tool function, not production security.
"""
import json
import os
from pathlib import Path
import socket
import subprocess
import tempfile
import time

ENV = dict(os.environ, PATH="/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin", SEMGREP_SEND_METRICS="off", SEMGREP_ENABLE_VERSION_CHECK="0", SYFT_CHECK_FOR_APP_UPDATE="false", CHECKOV_SKIP_DOWNLOAD="true")
RESULTS = {}


def command(args, *, accepted=(0,), timeout=60, cwd=None, env=None):
    result = subprocess.run(args, capture_output=True, text=True, timeout=timeout, cwd=cwd, env=env or ENV)
    if result.returncode not in accepted:
        raise RuntimeError("Command failed: " + " ".join(args) + "\n" + result.stdout[-1500:] + result.stderr[-1500:])
    return result


def passed(name):
    RESULTS[name] = True
    print("PASS:", name, flush=True)


def main():
    if socket.gethostname() != "mac-svr" or os.geteuid() == 0:
        raise SystemExit("Run as the lw operator on mac-svr, without sudo.")
    versions = {}
    for args in [
        ["docker", "version", "--format", "{{.Client.Version}} / {{.Server.Version}}"],
        ["docker", "compose", "version"], ["docker", "buildx", "version"],
        ["go", "version"], ["node", "--version"], ["npm", "--version"], ["pnpm", "--version"],
        ["gcc", "--version"], ["make", "--version"], ["ansible", "--version"],
        ["ansible-lint", "--version"], ["yamllint", "--version"], ["shellcheck", "--version"],
        ["kubectl", "version", "--client", "--output=json"], ["helm", "version", "--short"],
        ["argocd", "version", "--client", "--short"], ["tofu", "version"], ["tflint", "--version"],
        ["opa", "version"], ["conftest", "--version"], ["trivy", "--version"],
        ["syft", "version"], ["gitleaks", "version"], ["cosign", "version"],
        ["semgrep", "--version"], ["checkov", "--version"], ["govulncheck", "-version"],
        ["sops", "--version"], ["age", "--version"], ["k6", "version"],
        ["restic", "version"], ["pgbackrest", "version"],
    ]:
        label = " ".join(args[:2]) if args[0] == "docker" else args[0]
        result = command(args)
        versions[label] = (result.stdout + result.stderr).strip()[:1600]
        passed(label + " starts as operator")
    with tempfile.TemporaryDirectory(prefix="forge-tool-check-") as tmp:
        work = Path(tmp)
        policy = work / "policy"
        policy.mkdir()
        (policy / "main.rego").write_text('package main\ndeny contains "synthetic root denied" if { input.user == "root" }\n')
        bad = work / "bad.json"
        good = work / "good.json"
        bad.write_text('{"user":"root"}\n')
        good.write_text('{"user":"forge"}\n')
        command(["conftest", "test", str(good), "--policy", str(policy)])
        command(["conftest", "test", str(bad), "--policy", str(policy)], accepted=(1,))
        evaluated = json.loads(command(["opa", "eval", "-d", str(policy), "-i", str(bad), "data.main.deny", "--format=json"]).stdout)
        if evaluated["result"][0]["expressions"][0]["value"] != ["synthetic root denied"]:
            raise RuntimeError("OPA did not return the seeded deny")
        passed("OPA/Conftest accept valid input and reject the seeded policy violation")
        fixture = work / "source"
        fixture.mkdir()
        (fixture / "seed.py").write_text('def unsafe(user):\n    return eval(user)\n')
        rule = work / "semgrep.yml"
        rule.write_text('rules:\n- id: forge-eval-smoke\n  languages: [python]\n  severity: ERROR\n  message: synthetic smoke finding\n  pattern: eval(...)\n')
        scan = command(["semgrep", "scan", "--config", str(rule), "--metrics", "off", "--disable-version-check", "--json", str(fixture)], timeout=120)
        if len(json.loads(scan.stdout)["results"]) != 1:
            raise RuntimeError("Semgrep did not detect the seeded finding")
        passed("Semgrep detects a synthetic code defect")
        dockerfile = work / "Dockerfile"
        dockerfile.write_text("FROM scratch\nUSER root\n")
        check_args = ["checkov", "--skip-download", "--framework", "dockerfile", "--file", str(dockerfile), "--check", "CKV_DOCKER_8", "--quiet", "--output", "json"]
        checked = command(check_args, accepted=(1,), timeout=120)
        if not any(item["check_id"] == "CKV_DOCKER_8" for item in json.loads(checked.stdout)["results"]["failed_checks"]):
            raise RuntimeError("Checkov did not reject the seeded root-user Dockerfile")
        dockerfile.write_text("FROM scratch\nUSER 65532\n")
        command(check_args, timeout=120)
        passed("Checkov rejects a synthetic root-user Dockerfile")
        leaks = work / "gitleaks.toml"
        leaks.write_text('title = "Forge synthetic smoke"\n[[rules]]\nid = "forge-test-only"\ndescription = "synthetic token"\nregex = \'FORGE_TEST_SECRET_[A-Z0-9]{24}\'\n')
        (fixture / "synthetic-token.txt").write_text("FORGE_TEST_SECRET_0123456789ABCDEF01234567\n")
        report = work / "gitleaks.json"
        command(["gitleaks", "dir", str(fixture), "--config", str(leaks), "--redact=100", "--no-banner", "--report-format", "json", "--report-path", str(report)], accepted=(1,))
        if not any(item["RuleID"] == "forge-test-only" for item in json.loads(report.read_text())):
            raise RuntimeError("Gitleaks did not detect the synthetic token")
        passed("Gitleaks detects the seeded synthetic token with redacted output")
        sbom = json.loads(command(["syft", "scan", "dir:" + str(fixture), "--output", "cyclonedx-json"], timeout=120).stdout)
        if sbom.get("bomFormat") != "CycloneDX":
            raise RuntimeError("Invalid SBOM output")
        passed("Syft generates a CycloneDX SBOM from a disposable directory")
        key = work / "test-age-key.txt"
        command(["age-keygen", "-o", str(key)])
        public = command(["age-keygen", "-y", str(key)]).stdout.strip()
        encrypted = command(["sops", "--encrypt", "--age", public, str(good)]).stdout
        sealed = work / "sealed.json"
        sealed.write_text(encrypted)
        decrypted = command(["sops", "--decrypt", str(sealed)], env=dict(ENV, SOPS_AGE_KEY_FILE=str(key))).stdout
        if json.loads(decrypted) != json.loads(good.read_text()):
            raise RuntimeError("SOPS round-trip mismatch")
        passed("SOPS/age round-trip using an ephemeral fixture key")
        terraform = work / "iac"
        terraform.mkdir()
        (terraform / "main.tf").write_text('terraform { required_version = ">= 1.13.0" }\n')
        command(["tofu", "init", "-backend=false", "-input=false", "-no-color"], cwd=terraform)
        valid = json.loads(command(["tofu", "validate", "-json"], cwd=terraform).stdout)
        if not valid["valid"]:
            raise RuntimeError("OpenTofu fixture validation failed")
        command(["tflint", "--no-color"], cwd=terraform)
        passed("OpenTofu/TFLint validate a local configuration without cloud resources")
        chart = work / "chart"
        command(["helm", "create", str(chart)])
        command(["helm", "lint", str(chart)])
        configmap = json.loads(command(["kubectl", "create", "configmap", "forge-tool-check", "--from-literal=mode=synthetic", "--dry-run=client", "-o=json"]).stdout)
        if configmap["kind"] != "ConfigMap":
            raise RuntimeError("kubectl client dry-run failed")
        passed("Helm lint and kubectl client dry-run need no running cluster")
        load = work / "health.js"
        load.write_text("import http from 'k6/http'; import {check,sleep} from 'k6'; export const options={vus:1,iterations:3,thresholds:{http_req_failed:['rate==0'],checks:['rate==1']}}; export default function(){check(http.get('http://127.0.0.1:8081/healthz'),{'healthy':r=>r.status===200});sleep(0.1);}\n")
        command(["k6", "run", "--quiet", str(load)], timeout=60)
        passed("k6 completes three successful read-only application health requests")
    output = Path("/srv/forge/artifacts") / ("tool-verification-" + str(int(time.time())) + ".json")
    output.write_text(json.dumps({"checks": RESULTS, "versions": versions, "cluster_configured": False, "cloud_resources_created": False}, indent=2) + "\n")
    print("Evidence:", output)


if __name__ == "__main__":
    main()
