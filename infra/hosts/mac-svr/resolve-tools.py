#!/usr/bin/env python3
"""Resolve reviewed official ARM64 release metadata into a version/checksum lock.
Run explicitly when selecting upgrades; installation consumes the saved lock.
No downloaded installer scripts are executed and TLS validation stays enabled.
"""
import concurrent.futures
import json
from pathlib import Path
import re
import sys
import urllib.request

REPOS = ["helm/helm", "opentofu/opentofu", "aquasecurity/trivy", "anchore/syft", "gitleaks/gitleaks", "getsops/sops", "terraform-linters/tflint", "open-policy-agent/conftest", "open-policy-agent/opa", "grafana/k6", "argoproj/argo-cd"]


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "ForgeLab-setup"})
    with urllib.request.urlopen(request, timeout=45) as response:
        if not response.url.startswith("https://"):
            raise ValueError("Refusing a non-HTTPS download")
        return response.read()


def main():
    def release(repo):
        return repo, json.loads(fetch("https://api.github.com/repos/" + repo + "/releases/latest"))
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        metadata = dict(pool.map(release, REPOS))
    entries = []

    def add(name, version, url, sha, kind, members=None):
        if not re.fullmatch("[0-9a-f]{64}", sha):
            raise ValueError("Missing authenticated checksum for " + name)
        entries.append(dict(name=name, version=version, url=url, sha256=sha, format=kind, members=members or {}))

    for name, repo, template, kind, member in [
        ("tofu", "opentofu/opentofu", "tofu_{v}_linux_arm64.zip", "zip", "tofu"),
        ("trivy", "aquasecurity/trivy", "trivy_{v}_Linux-ARM64.tar.gz", "tar", "trivy"),
        ("syft", "anchore/syft", "syft_{v}_linux_arm64.tar.gz", "tar", "syft"),
        ("gitleaks", "gitleaks/gitleaks", "gitleaks_{v}_linux_arm64.tar.gz", "tar", "gitleaks"),
        ("sops", "getsops/sops", "sops-v{v}.linux.arm64", "binary", None),
        ("tflint", "terraform-linters/tflint", "tflint_linux_arm64.zip", "zip", "tflint"),
        ("conftest", "open-policy-agent/conftest", "conftest_{v}_Linux_arm64.tar.gz", "tar", "conftest"),
        ("opa", "open-policy-agent/opa", "opa_linux_arm64_static", "binary", None),
        ("k6", "grafana/k6", "k6-v{v}-linux-arm64.tar.gz", "tar", "k6-v{v}-linux-arm64/k6"),
        ("argocd", "argoproj/argo-cd", "argocd-linux-arm64", "binary", None),
    ]:
        data = metadata[repo]
        version = data["tag_name"].removeprefix("v")
        asset = next(asset for asset in data["assets"] if asset["name"] == template.format(v=version))
        add(name, data["tag_name"], asset["browser_download_url"], asset["digest"].removeprefix("sha256:"), kind, {name: member.format(v=version)} if member else None)
    helm = metadata["helm/helm"]["tag_name"]
    url = f"https://get.helm.sh/helm-{helm}-linux-arm64.tar.gz"
    add("helm", helm, url, fetch(url + ".sha256sum").decode().split()[0], "tar", {"helm": "linux-arm64/helm"})
    kube = fetch("https://dl.k8s.io/release/stable-1.36.txt").decode().strip()
    url = f"https://dl.k8s.io/release/{kube}/bin/linux/arm64/kubectl"
    add("kubectl", kube, url, fetch(url + ".sha256").decode().strip(), "binary")
    versions = json.loads(fetch("https://go.dev/dl/?mode=json&include=all"))
    go = next(version for version in versions if version["version"] == "go1.27.3")
    asset = next(asset for asset in go["files"] if asset["filename"] == "go1.27.3.linux-arm64.tar.gz")
    add("go", "1.27.3", "https://go.dev/dl/" + asset["filename"], asset["sha256"], "tar", {"go": "go/bin/go", "gofmt": "go/bin/gofmt"})
    nodes = json.loads(fetch("https://nodejs.org/dist/index.json"))
    node = next(version for version in nodes if version["version"].startswith("v24.") and version["lts"])["version"]
    filename = f"node-{node}-linux-arm64.tar.xz"
    lines = fetch(f"https://nodejs.org/dist/{node}/SHASUMS256.txt").decode().splitlines()
    sha = next(line.split()[0] for line in lines if line.split()[-1] == filename)
    add("node", node, f"https://nodejs.org/dist/{node}/{filename}", sha, "tar", {name: f"node-{node}-linux-arm64/bin/{name}" for name in ("node", "npm", "npx")})
    python = []
    for name in ("semgrep", "checkov"):
        data = json.loads(fetch("https://pypi.org/pypi/" + name + "/json"))
        python.append({"name": name, "version": data["info"]["version"], "requires_python": data["info"]["requires_python"]})
    module = json.loads(fetch("https://proxy.golang.org/golang.org/x/vuln/@latest"))
    lock = {"target": "linux-arm64", "artifacts": entries, "pnpm": "11.25.0", "python_tools": python, "go_tools": [{"name": "govulncheck", "module": "golang.org/x/vuln/cmd/govulncheck", "version": module["Version"]}]}
    output = Path(sys.argv[1] if len(sys.argv) > 1 else "tools.lock.json")
    output.write_text(json.dumps(lock, indent=2) + "\n")
    for entry in entries:
        print(entry["name"], entry["version"])
    print("Python tools:", python)
    print("Go audit:", module["Version"])


if __name__ == "__main__":
    main()
