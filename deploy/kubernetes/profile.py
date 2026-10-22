#!/usr/bin/env python3
"""Bounded, isolated K3s/Helm/Argo CD profile on the verified ARM64 lab host.

No sudo, host networking, Docker socket mounts, primary-volume mounts, public
listeners, personal files, GitHub credentials or cloud accounts are required.
Docker operators remain root-equivalent. This is a single failure domain.
"""
import argparse
from datetime import datetime, timezone
import fcntl
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import subprocess
import tempfile
import time
import urllib.request
import urllib.parse

import yaml

HERE = Path(__file__).resolve().parent
CACHE = Path.home() / ".cache/forge-lab/kubernetes"
CLUSTER = "forge-k8s"
NODE = "k3d-forge-k8s-server-0"
VOLUME = "forge-k8s-node-data"
CONTEXT = "k3d-forge-k8s"
KUBECONFIG = CACHE / "kubeconfig"
OWNER = "io.forge.lab.profile=kubernetes-v1"
LOCK_HANDLE = None
PRIMARY = ["forge-runtime-" + part + "-1" for part in
           ("api", "relay", "worker", "db", "broker", "collector", "prometheus", "tempo", "grafana")]
TABLES = ("products", "inventory", "orders", "order_items", "order_requests",
          "schema_migrations", "payments", "outbox_events", "payment_inbox", "fake_charges")


def require(value, message):
    if not value:
        raise RuntimeError(message)


def run(args, *, data=None, timeout=180, check=True, quiet=False, cwd=None):
    result = subprocess.run([str(a) for a in args], input=data, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            timeout=timeout, cwd=cwd)
    if check and result.returncode:
        # Secret manifests are passed on stdin, never in argv or diagnostics.
        raise RuntimeError("Command failed: " + str(args[0]) + " " + str(args[1]) +
                           "\n" + ("Private operation rejected" if quiet else (result.stdout + result.stderr)[-5000:]))
    return result


def k(*args, data=None, **kwargs):
    return run(["kubectl", "--kubeconfig", KUBECONFIG, "--context", CONTEXT, *args], data=data, **kwargs)


def get(kind, name=None, namespace="forge-k8s"):
    return json.loads(k("-n", namespace, "get", kind, *([name] if name else []), "-o", "json").stdout)


def apply(objects, namespace=None, private=False):
    if isinstance(objects, dict):
        objects = [objects]
    args = (["-n", namespace] if namespace else []) + ["apply", "--server-side", "--field-manager=forge-lab-bootstrap", "-f", "-"]
    k(*args, data=json.dumps({"apiVersion": "v1", "kind": "List", "items": objects}), quiet=private)


def write(path, value):
    path = Path(path)
    pending = path.with_suffix(path.suffix + ".tmp")
    pending.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n")
    pending.chmod(0o600)
    pending.replace(path)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def download(item, target):
    if not target.exists():
        with urllib.request.urlopen(item["url"], timeout=60) as response:
            body = response.read(32 * 1024 * 1024)
        require(hashlib.sha256(body).hexdigest() == item["sha256"], "Upstream checksum mismatch")
        target.write_bytes(body)
    require(sha(target) == item["sha256"], "Cached upstream artifact changed")
    return target


def guard():
    global LOCK_HANDLE
    require(os.uname().sysname == "Linux" and os.uname().machine == "aarch64" and os.geteuid() != 0,
            "Run as the non-root Mac Ubuntu ARM64 operator")
    require(socket.gethostname() == "mac-svr", "Wrong host: expected mac-svr")
    require(run(["tailscale", "ip", "-4"]).stdout.strip() == "100.64.68.77", "Unexpected host identity")
    require(run(["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"])
            .stdout.strip() == "unix:///var/run/docker.sock", "Use only the local Mac Docker daemon")
    require(shutil.disk_usage("/").free >= 8 * 1024**3, "Need 8 GiB free; no primary cleanup is attempted")
    for command in ("kubectl", "helm", "git"):
        require(shutil.which(command), "Missing prerequisite: " + command)
    CACHE.mkdir(parents=True, exist_ok=True, mode=0o700)
    require(not CACHE.is_symlink() and CACHE.stat().st_uid == os.getuid(), "Unsafe cache ownership")
    CACHE.chmod(0o700)
    LOCK_HANDLE = (CACHE / "profile.lock").open("a")
    fcntl.flock(LOCK_HANDLE, fcntl.LOCK_EX | fcntl.LOCK_NB)


def primary():
    rows = json.loads(run(["docker", "inspect", *PRIMARY]).stdout)
    require(len(rows) == 9 and all(row["State"]["Running"] for row in rows), "All nine primary containers must be running")
    parts = []
    for table in TABLES:
        parts.extend(["'" + table + "'", "(SELECT jsonb_agg(row ORDER BY row::text) FROM "
                      "(SELECT to_jsonb(t) AS row FROM commerce." + table + " t) s)"])
    query = "SELECT jsonb_build_object(" + ",".join(parts) + ");"
    output = run(["docker", "exec", "forge-runtime-db-1", "psql", "-XAt", "-U", "forge_owner",
                  "-d", "forge_commerce", "-c", query]).stdout
    fingerprint = hashlib.sha256(json.dumps(json.loads(output), sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    return {"containers": {row["Name"].lstrip("/"): {"id": row["Id"], "restarts": row["RestartCount"]} for row in rows},
            "database_sha256": fingerprint}


def owned_node():
    row = json.loads(run(["docker", "inspect", NODE]).stdout)[0]
    require(row["Config"]["Labels"].get("io.forge.lab.profile") == "kubernetes-v1", "Refuse to adopt an unrelated cluster")
    require(row["HostConfig"]["Memory"] == 4096 * 1024**2, "Cluster memory limit drift")
    require(row["HostConfig"]["NanoCpus"] == 3_000_000_000, "Cluster CPU limit drift")
    require(row["HostConfig"]["RestartPolicy"]["Name"] == "unless-stopped", "Cluster boot policy drift")
    require(any(m.get("Name") == VOLUME and m["Destination"] == "/var/lib/rancher/k3s" for m in row["Mounts"]),
            "Cluster data must remain in its dedicated retained volume")
    for bindings in (row["HostConfig"].get("PortBindings") or {}).values():
        require(all(binding["HostIp"] == "127.0.0.1" for binding in bindings), "A cluster port is publicly bound")
    require(not any(m.get("Source") == "/var/run/docker.sock" for m in row["Mounts"]), "Docker socket must never enter the cluster")
    return row


def up(lock):
    tools = CACHE / "tools"
    tools.mkdir(exist_ok=True, mode=0o700)
    binary = download(lock["k3d"], tools / "k3d")
    binary.chmod(0o700)
    exists = run(["docker", "inspect", NODE], check=False).returncode == 0
    if not exists:
        mem = dict(line.split(":", 1) for line in Path("/proc/meminfo").read_text().splitlines())
        require(int(mem["MemAvailable"].split()[0]) >= 5 * 1024**2, "Need 5 GiB available before creating the bounded cluster")
        require(not run(["docker", "volume", "inspect", VOLUME], check=False).returncode == 0,
                "A retained cluster volume exists without its node; use the recovery runbook, never silently reinitialize")
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 6445))
        run(["docker", "volume", "create", "--label", OWNER, VOLUME])
        print("Creating a single-node K3s cluster; primary services are untouched", flush=True)
        run([binary, "cluster", "create", CLUSTER, "--servers", "1", "--agents", "0", "--no-lb",
             "--servers-memory", "4096m", "--image", lock["k3s_image"],
             "--api-port", "127.0.0.1:6445", "--volume", VOLUME + ":/var/lib/rancher/k3s@server:0",
             "--runtime-label", OWNER + "@server:0", "--kubeconfig-update-default=false", "--kubeconfig-switch-context=false",
             "--k3s-arg", "--disable=traefik,servicelb,metrics-server@server:0",
             "--k3s-arg", "--secrets-encryption@server:0", "--k3s-arg", "--write-kubeconfig-mode=600@server:0",
             "--k3s-arg", "--cluster-cidr=10.52.0.0/16@server:0", "--k3s-arg", "--service-cidr=10.53.0.0/16@server:0",
             "--k3s-arg", "--cluster-dns=10.53.0.10@server:0",
             "--k3s-arg", "--kubelet-arg=max-pods=40@server:0",
             "--k3s-arg", "--kubelet-arg=system-reserved=cpu=200m,memory=256Mi@server:0",
             "--k3s-arg", "--kubelet-arg=kube-reserved=cpu=200m,memory=256Mi@server:0",
             "--timeout", "240s"], timeout=300)
        run(["docker", "update", "--cpus", "3", "--pids-limit", "4096", "--restart", "unless-stopped", NODE])
    owned_node()
    config = run([binary, "kubeconfig", "get", CLUSTER]).stdout
    require("https://127.0.0.1:6445" in config, "Kubeconfig must target the loopback API")
    KUBECONFIG.write_text(config)
    KUBECONFIG.chmod(0o600)
    k("wait", "--for=condition=Ready", "node", "--all", "--timeout=120s")
    encrypt = run(["docker", "exec", NODE, "/bin/k3s", "secrets-encrypt", "status"]).stdout
    require("Encryption Status: Enabled" in encrypt, "Kubernetes secrets encryption is not enabled")
    print("PASS: node Ready; loopback API; encrypted secrets; 4 GiB/3 CPU outer limits", flush=True)


def import_application(lock):
    values = yaml.safe_load((HERE / "values.yaml").read_text())
    tag = values["image"].split("@", 1)[0]
    expected_index = values["image"].split("@", 1)[1]
    # Resolve the already promoted image; do not build, publish, pull or retag a candidate.
    selected = json.loads(run(["docker", "image", "inspect", expected_index]).stdout)[0]
    require(selected["Id"] in (expected_index, lock["accepted_application_config_arm64"]), "Wrong application artifact")
    image = CACHE / "accepted-app.tar"
    if not image.exists():
        run(["docker", "image", "save", "--output", image, tag], timeout=240)
    run(["docker", "cp", image, NODE + ":/tmp/forge-accepted-app.tar"], timeout=120)
    run(["docker", "exec", NODE, "ctr", "images", "import", "/tmp/forge-accepted-app.tar"], timeout=180)
    canonical = tag.rsplit(":", 1)[0] + "@" + expected_index
    run(["docker", "exec", NODE, "ctr", "images", "tag", "--force", tag, canonical])
    identity = json.loads(run(["docker", "exec", NODE, "crictl", "inspecti", canonical]).stdout)
    require(identity["status"]["id"] == lock["accepted_application_config_arm64"], "Container runtime resolved a different platform image")
    run(["docker", "exec", NODE, "rm", "/tmp/forge-accepted-app.tar"])
    print("PASS: previously signed/promoted application imported into the isolated container runtime", flush=True)


def dns(lock):
    # k3d adds a NodeHosts volume key, but K3s rewrites its bundled ConfigMap
    # after restart. Own this small baseline explicitly and persist the skip
    # marker in the dedicated node volume. The packaged Service/RBAC stay put.
    run(["docker", "exec", NODE, "touch", "/var/lib/rancher/k3s/server/manifests/coredns.yaml.skip"])
    corefile = """.:53 {
    errors
    health
    ready
    kubernetes cluster.local in-addr.arpa ip6.arpa {
        pods insecure
        fallthrough in-addr.arpa ip6.arpa
        ttl 30
    }
    prometheus :9153
    forward . /etc/resolv.conf
    cache 30
    loop
    reload
    loadbalance
}
"""
    k("-n", "kube-system", "patch", "configmap", "coredns", "--type=merge", "-p",
      json.dumps({"data": {"Corefile": corefile, "NodeHosts": None}}))
    patch = {"spec": {"template": {"spec": {
        "containers": [{"name": "coredns", "image": lock["coredns_image"]}],
        "volumes": [{"name": "config-volume", "configMap": {"name": "coredns", "items": [{"key": "Corefile", "path": "Corefile"}]}}]
    }}}}
    k("-n", "kube-system", "patch", "deployment", "coredns", "--type=strategic", "-p", json.dumps(patch))
    k("-n", "kube-system", "rollout", "status", "deployment/coredns", "--timeout=120s")
    print("PASS: explicit pinned CoreDNS baseline removes the non-durable NodeHosts dependency", flush=True)


def credentials():
    path = CACHE / "credentials.json"
    if path.exists():
        require(path.stat().st_mode & 0o077 == 0, "Credential file must be private")
        value = json.loads(path.read_text())
    else:
        require(not get("persistentvolumeclaims")["items"], "Never generate new passwords against an existing database volume")
        value = {key: secrets.token_hex(32) for key in ("owner_password", "app_password", "jobs_password")}
        for role, key in (("forge_owner", "owner_url"), ("forge_app", "app_url"), ("forge_jobs", "jobs_url")):
            password = value[{"forge_owner": "owner_password", "forge_app": "app_password", "forge_jobs": "jobs_password"}[role]]
            value[key] = "postgresql://" + role + ":" + password + "@db.forge-k8s.svc.cluster.local:5432/forge_commerce?sslmode=disable"
        source = HERE.parent / "containers/broker_config.py"
        spec = importlib.util.spec_from_file_location("forge_broker_bootstrap", source)
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with tempfile.TemporaryDirectory(dir=CACHE) as folder:
            module.generate(folder, host="broker.forge-k8s.svc.cluster.local", root_owned=False)
            for name in ("relay_url", "worker_url", "broker-definitions.json", "rabbitmq.conf"):
                value[name] = (Path(folder) / name).read_text().strip()
        write(path, value)
    # Short names resolved inconsistently in the scratch Go migration process
    # after DNS recovery. Bind credentials to explicit in-namespace services;
    # retain every password, database and broker identity.
    for key, short in (("owner_url", "db"), ("app_url", "db"), ("jobs_url", "db"),
                       ("relay_url", "broker"), ("worker_url", "broker")):
        full = short + ".forge-k8s.svc.cluster.local"
        require(urllib.parse.urlparse(value[key]).hostname in (short, full), "Unexpected credential endpoint")
        value[key] = value[key].replace("@" + short + ":", "@" + full + ":")
    write(path, value)
    scopes = {"forge-db-owner": ["owner_password"], "forge-migration": ["owner_url", "app_password", "jobs_password"],
              "forge-api": ["app_url"], "forge-relay": ["jobs_url", "relay_url"],
              "forge-worker": ["jobs_url", "worker_url"], "forge-broker": ["broker-definitions.json"]}
    for name, keys in scopes.items():
        apply({"apiVersion": "v1", "kind": "Secret", "metadata": {"name": name, "namespace": CLUSTER},
               "type": "Opaque", "stringData": {key: value[key] for key in keys}}, private=True)
    apply({"apiVersion": "v1", "kind": "ConfigMap", "metadata": {"name": "forge-broker-config", "namespace": CLUSTER},
           "data": {"rabbitmq.conf": value["rabbitmq.conf"]}})


def utility(lock, name, *, seed=False):
    return {"apiVersion": "v1", "kind": "Pod", "metadata": {"name": name, "namespace": "argocd",
            "labels": {"app": name}}, "spec": {"restartPolicy": "Never", "terminationGracePeriodSeconds": 1,
            "automountServiceAccountToken": False,
            "securityContext": {"runAsNonRoot": True, "runAsUser": 10001, "runAsGroup": 10001,
                                "fsGroup": 10001, "seccompProfile": {"type": "RuntimeDefault"}},
            "containers": [{"name": "git", "image": lock["utility_image"],
                "command": ["sleep", "3600"] if seed else ["httpd", "-f", "-p", "8080", "-h", "/git"],
                "resources": {"requests": {"cpu": "10m", "memory": "16Mi"}, "limits": {"cpu": "100m", "memory": "32Mi"}},
                "securityContext": {"allowPrivilegeEscalation": False, "readOnlyRootFilesystem": True, "capabilities": {"drop": ["ALL"]}},
                "volumeMounts": [{"name": "git", "mountPath": "/git", "readOnly": not seed}]}],
            "volumes": [{"name": "git", "persistentVolumeClaim": {"claimName": "forge-git"}}]}}


def argo(lock):
    require_addons(lock)
    apply({"apiVersion": "v1", "kind": "Namespace", "metadata": {"name": "argocd", "labels": {"forge.local/profile": "kubernetes-v1"}}})
    manifest = download(lock["argocd"], CACHE / "argocd-core-upstream.yaml")
    resources = []
    budgets = {"argocd-application-controller": ("200m", "192Mi", "700m", "768Mi"),
               "argocd-repo-server": ("100m", "128Mi", "500m", "512Mi"),
               "argocd-redis": ("25m", "32Mi", "250m", "128Mi")}
    for obj in yaml.safe_load_all(manifest.read_text()):
        if not obj:
            continue
        name = obj["metadata"]["name"]
        if "applicationset-controller" in name:
            continue
        if obj["kind"] not in ("CustomResourceDefinition", "ClusterRole", "ClusterRoleBinding"):
            obj["metadata"]["namespace"] = "argocd"
        if obj["kind"] in ("Deployment", "StatefulSet"):
            obj["spec"]["replicas"] = 1
            pod = obj["spec"]["template"]["spec"]
            for c in pod.get("containers", []) + pod.get("initContainers", []):
                if c["image"].startswith("quay.io/argoproj/argocd:"):
                    c["image"] = lock["argocd"]["image"]
                elif "redis:" in c["image"]:
                    c["image"] = lock["argocd"]["redis_image"]
                else:
                    raise RuntimeError("Unreviewed upstream Argo image")
                c["imagePullPolicy"] = "Never" if c["image"] == lock["argocd"]["image"] else "IfNotPresent"
                cpu, memory, maxcpu, maxmemory = budgets[name]
                c["resources"] = {"requests": {"cpu": cpu, "memory": memory}, "limits": {"cpu": maxcpu, "memory": maxmemory}}
        if name == "argocd-cm":
            obj.setdefault("data", {}).update({"timeout.reconciliation": "30s", "timeout.reconciliation.jitter": "0s"})
        resources.append(obj)
    apply(resources)
    for kind, name in (("deployment", "argocd-redis"), ("deployment", "argocd-repo-server"), ("statefulset", "argocd-application-controller")):
        k("-n", "argocd", "rollout", "status", kind + "/" + name, "--timeout=240s", timeout=260)
    print("PASS: bounded Argo CD Core controller, repository server and Redis are running", flush=True)


def copy_chart(source, destination):
    """Publish only deployable chart inputs, never operator code/build sources."""
    destination.mkdir()
    for name in ("Chart.yaml", "values.yaml"):
        require(not (source / name).is_symlink(), "Symlink in chart input")
        shutil.copyfile(source / name, destination / name)
    templates = source / "templates"
    require(not templates.is_symlink() and all(not f.is_symlink() for f in templates.rglob("*")),
            "Symlink in chart templates")
    shutil.copytree(templates, destination / "templates")


def require_addons(lock):
    spec = importlib.util.spec_from_file_location("forge_reviewed_addons", HERE / "addons.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    selected = json.loads((HERE / "addons/outputs.lock.json").read_text())
    require(selected["recipe_sha256"] == module.recipe_hash(), "Add-on recipe changed; rebuild before deployment")
    image = selected["images"]["argocd"]
    require(lock["argocd"]["image"] == image["image"], "Argo image must match reviewed add-on output")
    installed = json.loads(run(["docker", "exec", NODE, "crictl", "inspecti", image["image"]]).stdout)
    require(installed["status"]["id"] == image["config"], "Import the reviewed add-on before deployment")


def publish(lock, revision=None):
    require_addons(lock)
    """Publish only this reviewed chart; the Git server has no write endpoint."""
    work, bare = CACHE / "git-work", CACHE / "forge.git"
    if not work.exists():
        work.mkdir(mode=0o700)
        run(["git", "init", "--initial-branch=main", work])
        run(["git", "-C", work, "config", "user.name", "Forge Lab"])
        run(["git", "-C", work, "config", "user.email", "forge@localhost"])
    chart = work / "chart"
    if chart.exists():
        require(chart.resolve().is_relative_to(work.resolve()) and not chart.is_symlink(), "Unsafe temporary chart path")
        # SCP from a Windows read-only source directory can preserve 0555.
        # Normalize only our generated worktree, never the source checkout.
        for entry in [chart, *chart.rglob("*")]:
            require(not entry.is_symlink(), "Symlink in generated chart")
            entry.chmod(0o700 if entry.is_dir() else 0o600)
        shutil.rmtree(chart)
    copy_chart(HERE, chart)
    for entry in [chart, *chart.rglob("*")]:
        entry.chmod(0o700 if entry.is_dir() else 0o600)
    values = yaml.safe_load((chart / "values.yaml").read_text())
    topology_path = CACHE / "monitoring-topology.json"
    if topology_path.exists():
        topology = json.loads(topology_path.read_text())
        monitoring = work / "monitoring"
        if monitoring.exists():
            require(not monitoring.is_symlink() and monitoring.resolve().is_relative_to(work.resolve()), "Unsafe monitoring chart path")
            for entry in [monitoring, *monitoring.rglob("*")]:
                require(not entry.is_symlink(), "Symlink in generated monitoring chart")
                entry.chmod(0o700 if entry.is_dir() else 0o600)
            shutil.rmtree(monitoring)
        copy_chart(HERE / "monitoring/chart", monitoring)
        observe_values = yaml.safe_load((monitoring / "values.yaml").read_text())
        import ipaddress
        for key in ("grafanaIP", "tempoIP", "apiNodeIP"):
            require(ipaddress.ip_address(topology[key]).version == 4, "Invalid monitoring topology")
            observe_values[key] = topology[key]
        (monitoring / "values.yaml").write_text(yaml.safe_dump(observe_values, sort_keys=False))
        values["telemetry"] = {"enabled": topology["workload_telemetry_enabled"] is True}
        run(["helm", "lint", monitoring])
        run(["git", "-C", work, "add", "monitoring"])
    if revision:
        require(re.fullmatch(r"[a-z0-9-]{1,50}", revision), "Use a simple revision name")
        values["revision"] = revision
    if revision or topology_path.exists():
        (chart / "values.yaml").write_text(yaml.safe_dump(values, sort_keys=False))
    run(["helm", "lint", chart])
    run(["git", "-C", work, "add", "chart"])
    return publish_worktree(lock, work, bare)


def publish_topology(settings):
    """Change only three addresses in the already published monitoring chart.

    Boot recovery must never copy a new chart, select an image, enable telemetry,
    bootstrap RBAC, or reset an operator's workload revision.
    """
    work, bare = CACHE / "git-work", CACHE / "forge.git"
    require(work.is_dir() and bare.is_dir(), "Bootstrap the reviewed profile before topology recovery")
    require(not run(["git", "-C", work, "status", "--porcelain", "--untracked-files=all"]).stdout.strip(),
            "Refuse to publish a dirty GitOps worktree")
    path = work / "monitoring/values.yaml"
    require(path.is_file() and not path.is_symlink(), "Missing reviewed monitoring values")
    original = yaml.safe_load(path.read_text())
    selected = topology_values(original, settings)
    lock = json.loads((HERE / "tools.lock.json").read_text())
    require_addons(lock)
    if selected != original:
        path.write_text(yaml.safe_dump(selected, sort_keys=False))
        run(["helm", "lint", work / "monitoring"])
        run(["git", "-C", work, "add", "monitoring/values.yaml"])
    return publish_worktree(lock, work, bare)


def topology_values(original, settings):
    import ipaddress
    result = dict(original)
    for key in ("grafanaIP", "tempoIP", "apiNodeIP"):
        require(key in original, "Missing topology field: " + key)
        address = ipaddress.ip_address(settings[key])
        require(address.version == 4 and address.is_private and not address.is_loopback and not address.is_unspecified,
                "Topology recovery requires private unicast IPv4 addresses")
        result[key] = str(address)
    return result


def publish_worktree(lock, work, bare):
    """Transfer immutable objects before refs to the existing private Git server."""
    if run(["git", "-C", work, "diff", "--cached", "--quiet"], check=False).returncode:
        run(["git", "-C", work, "commit", "-m", "Reconcile reviewed Forge Kubernetes profile"])
    commit = run(["git", "-C", work, "rev-parse", "HEAD"]).stdout.strip()
    if not bare.exists():
        run(["git", "clone", "--bare", work, bare])
    else:
        run(["git", "--git-dir", bare, "fetch", str(work), "main:main"])
    # HTTP reads use immutable packed objects; publish objects before refs.
    run(["git", "--git-dir", bare, "update-server-info"])
    for p in bare.rglob("*"):
        p.chmod(0o755 if p.is_dir() else 0o644)
    bare.chmod(0o755)
    apply({"apiVersion": "v1", "kind": "PersistentVolumeClaim", "metadata": {"name": "forge-git", "namespace": "argocd"},
           "spec": {"accessModes": ["ReadWriteOnce"], "storageClassName": "local-path", "resources": {"requests": {"storage": "1Gi"}}}})
    k("-n", "argocd", "delete", "pod", "forge-git-seed", "--ignore-not-found", "--wait=true")
    apply(utility(lock, "forge-git-seed", seed=True))
    try:
        k("-n", "argocd", "wait", "--for=condition=Ready", "pod/forge-git-seed", "--timeout=120s")
        # Copy objects first, then heads/info. A controller can see old or new
        # commits during transfer, never a ref whose objects are absent.
        k("-n", "argocd", "exec", "forge-git-seed", "--", "mkdir", "-p", "/git/forge.git")
        for name in ("objects", "HEAD", "config", "refs", "packed-refs", "info"):
            if (bare / name).exists():
                k("-n", "argocd", "cp", str(bare / name), "forge-git-seed:/git/forge.git/", timeout=120)
    finally:
        k("-n", "argocd", "delete", "pod", "forge-git-seed", "--ignore-not-found", "--wait=true")
    gitpod = utility(lock, "forge-git")
    container = gitpod["spec"]["containers"][0]
    # Argo's Go ref discovery requires the smart Git protocol; a static HTTP
    # server works with git CLI but is insufficient for the actual controller.
    container["image"] = lock["argocd"]["image"]
    container["imagePullPolicy"] = "Never"
    container["command"] = ["git", "daemon", "--base-path=/git", "--export-all", "--reuseaddr",
                            "--listen=0.0.0.0", "--port=9418", "--max-connections=4", "--timeout=20",
                            "--forbid-override=receive-pack", "/git/forge.git"]
    container["readinessProbe"] = {"tcpSocket": {"port": 9418}, "periodSeconds": 3}
    # A Deployment recreates the read-only server after pod loss.
    apply({"apiVersion": "apps/v1", "kind": "Deployment", "metadata": {"name": "forge-git", "namespace": "argocd"},
           "spec": {"replicas": 1, "selector": {"matchLabels": {"app": "forge-git"}},
                    "template": {"metadata": {"labels": {"app": "forge-git"}}, "spec": gitpod["spec"] | {"restartPolicy": "Always"}}}})
    apply({"apiVersion": "v1", "kind": "Service", "metadata": {"name": "forge-git", "namespace": "argocd"},
           "spec": {"selector": {"app": "forge-git"}, "ports": [{"port": 9418, "targetPort": 9418}]}})
    apply({"apiVersion": "networking.k8s.io/v1", "kind": "NetworkPolicy", "metadata": {"name": "forge-git", "namespace": "argocd"},
           "spec": {"podSelector": {"matchLabels": {"app": "forge-git"}}, "policyTypes": ["Ingress", "Egress"],
                    "ingress": [{"from": [{"podSelector": {"matchLabels": {"app.kubernetes.io/name": "argocd-repo-server"}}}],
                                 "ports": [{"port": 9418, "protocol": "TCP"}]}]}})
    k("-n", "argocd", "rollout", "status", "deployment/forge-git", "--timeout=90s")
    if k("-n", "argocd", "get", "application", "forge-supply", check=False).returncode == 0:
        k("-n", "argocd", "annotate", "application", "forge-supply", "argocd.argoproj.io/refresh=hard", "--overwrite")
    if k("-n", "argocd", "get", "application", "forge-monitoring", check=False).returncode == 0:
        k("-n", "argocd", "annotate", "application", "forge-monitoring", "argocd.argoproj.io/refresh=hard", "--overwrite")
    print("PASS: published local GitOps commit " + commit, flush=True)
    return commit


def wait_sync(commit=None, timeout=300, application="forge-supply"):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        status = get("application", application, "argocd").get("status", {})
        last = {key: status.get(key) for key in ("sync", "health", "conditions", "operationState")}
        if (status.get("sync", {}).get("status") == "Synced" and status.get("health", {}).get("status") == "Healthy"
                and (not commit or status["sync"].get("revision") == commit)
                and status.get("operationState", {}).get("phase") == "Succeeded"):
            return {"revision": status["sync"]["revision"], "health": "Healthy", "sync": "Synced"}
        time.sleep(3)
    raise RuntimeError("GitOps did not converge: " + json.dumps(last)[-6000:])


def retry_failed_sync(commit):
    app = get("application", "forge-supply", "argocd")
    if not app.get("operation") and app.get("status", {}).get("operationState", {}).get("phase") in ("Failed", "Error"):
        require(app["spec"]["project"] == "forge-lab" and app["spec"]["destination"]["namespace"] == CLUSTER,
                "Refuse to retry an unrelated application")
        k("-n", "argocd", "patch", "application", "forge-supply", "--type=merge", "-p", json.dumps({"operation": {
            "initiatedBy": {"username": "forge-local-bootstrap"}, "sync": {"revision": commit, "prune": True}}}))


def bootstrap(lock):
    up(lock)
    dns(lock)
    apply([o for o in yaml.safe_load_all((HERE / "bootstrap/namespace.yaml").read_text()) if o])
    import_application(lock)
    credentials()
    argo(lock)
    commit = publish(lock)
    apply([o for o in yaml.safe_load_all((HERE / "bootstrap/application.yaml").read_text()) if o])
    retry_failed_sync(commit)
    result = wait_sync(commit)
    print("PASS: Argo CD reconciled Helm from real local Git; Forge Supply is Healthy/Synced", flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "bootstrap", "status", "publish", "check"))
    args = parser.parse_args()
    os.umask(0o077)
    lock = json.loads((HERE / "tools.lock.json").read_text())
    if args.command == "check":
        run(["helm", "lint", HERE])
        run(["python3", HERE / "test_profile.py"])
        run(["python3", HERE / "test_addons.py"])
        run(["helm", "lint", HERE / "monitoring/chart"])
        run(["python3", HERE / "monitoring/test_profile.py"])
        run(["python3", HERE / "monitoring/test_recovery.py"])
        print("PASS: Helm lint and seeded manifest/security policy controls", flush=True)
        return
    guard()
    before = primary()
    try:
        if args.command == "prepare":
            up(lock)
            result = {"node": NODE, "ready_for_addon_import": True}
        elif args.command == "bootstrap":
            result = bootstrap(lock)
        elif args.command == "publish":
            owned_node()
            result = wait_sync(publish(lock))
        else:
            owned_node()
            result = {"node": get("node", namespace="default")["items"][0]["status"]["allocatable"],
                      "application": get("application", "forge-supply", "argocd").get("status", {}).get("sync"),
                      "pods": [{"name": p["metadata"]["name"], "phase": p["status"]["phase"]} for p in get("pods")["items"]]}
        after = primary()
        require(before == after, "Primary runtime or database changed during this operation")
        receipt = {"schema": "forge-kubernetes-profile-v1", "created_at": datetime.now(timezone.utc).isoformat(),
                   "command": args.command, "result": result, "primary_preserved": True, "primary": after,
                   "limits": "Single node/host; local PVC storage is not HA, PITR or independent DR; Argo controller is cluster privileged"}
        write(CACHE / (args.command + "-receipt.json"), receipt)
        print(json.dumps(receipt, indent=2))
    except Exception:
        # Do not remove failed cluster state, primary containers or volumes.
        write(CACHE / "last-failure.json", {"created_at": datetime.now(timezone.utc).isoformat(),
              "command": args.command, "primary_preserved": primary() == before})
        raise


if __name__ == "__main__":
    main()
