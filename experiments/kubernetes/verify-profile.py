#!/usr/bin/env python3
"""Exercise only the owned synthetic Kubernetes profile, preserving Compose.

Creates synthetic orders, deletes one disposable API/DB pod, introduces a bad
readiness probe, and restarts the single K3s node. Never targets primary data.
"""
from contextlib import contextmanager
from datetime import datetime, timezone
import importlib.util
import json
from pathlib import Path
import subprocess
import time
import urllib.error
import urllib.request
import uuid

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("forge_k8s_profile", ROOT / "deploy/kubernetes/profile.py")
p = importlib.util.module_from_spec(spec)
spec.loader.exec_module(p)
LOCK = json.loads((p.HERE / "tools.lock.json").read_text())


def wait(check, timeout=120):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            value = check()
            if value:
                return value
        except (OSError, ValueError, KeyError, RuntimeError):
            pass
        time.sleep(2)
    raise RuntimeError("Acceptance condition timed out")


@contextmanager
def forward():
    log = p.CACHE / "port-forward.log"
    with log.open("w") as output:
        job = subprocess.Popen(["kubectl", "--kubeconfig", str(p.KUBECONFIG), "--context", p.CONTEXT,
                                "-n", p.CLUSTER, "port-forward", "--address=127.0.0.1", "service/api", "18081:8081"],
                               stdout=output, stderr=subprocess.STDOUT)
        try:
            wait(lambda: request("/readyz")[0] == 200, 30)
            yield
        finally:
            job.terminate()
            try:
                job.wait(10)
            except subprocess.TimeoutExpired:
                job.kill()
                job.wait()


def request(path, body=None, key=None):
    headers = {"Accept": "application/json"}
    if body is not None:
        headers.update({"Content-Type": "application/json", "Idempotency-Key": key})
    req = urllib.request.Request("http://127.0.0.1:18081" + path, headers=headers,
                                 data=None if body is None else json.dumps(body).encode())
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=8) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, json.load(error)


def db_fingerprint():
    parts = []
    for table in p.TABLES:
        parts.extend(["'" + table + "'", "(SELECT jsonb_agg(row ORDER BY row::text) FROM "
                      "(SELECT to_jsonb(t) AS row FROM commerce." + table + " t) s)"])
    output = p.k("-n", p.CLUSTER, "exec", "db-0", "--", "psql", "-XAt", "-U", "forge_owner", "-d", "forge_commerce",
                 "-c", "SELECT jsonb_build_object(" + ",".join(parts) + ");").stdout
    import hashlib
    return hashlib.sha256(json.dumps(json.loads(output), sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def replica_ready():
    d = p.get("deployment", "api")
    return d["status"].get("availableReplicas") == 2 and d["status"].get("updatedReplicas") == 2


def workload_ready():
    apps = {"forge-api", "forge-db", "forge-broker", "forge-relay", "forge-worker"}
    pods = [pod for pod in p.get("pods")["items"] if pod["metadata"]["labels"].get("app") in apps
            and not pod["metadata"].get("deletionTimestamp")]
    return len(pods) == 6 and all(pod["status"]["phase"] == "Running" and
           any(c["type"] == "Ready" and c["status"] == "True" for c in pod["status"].get("conditions", [])) for pod in pods)


def probe_pod(name, app):
    obj = p.utility(LOCK, name, seed=True)
    obj["metadata"].update(namespace=p.CLUSTER, labels={"app": app})
    obj["spec"]["containers"][0].pop("volumeMounts")
    obj["spec"].pop("volumes")
    return obj


def controls(report):
    for verb, resource, expected in (("get", "pods", "yes"), ("get", "secrets", "no"),
                                     ("delete", "deployments", "no"), ("create", "pods/exec", "no")):
        r = p.k("auth", "can-i", verb, resource, "-n", p.CLUSTER,
                "--as=system:serviceaccount:forge-k8s:forge-observer", check=False)
        p.require(r.stdout.strip() == expected, "Observer RBAC boundary changed")
    report["observer_rbac"] = "Read pods allowed; secrets, deployment deletion and exec denied"
    bad = probe_pod("forge-reject-root", "forge-untrusted")
    bad["spec"]["securityContext"]["runAsUser"] = 0
    rejection = p.k("create", "--dry-run=server", "-f", "-", data=json.dumps(bad), check=False)
    p.require(rejection.returncode and "violates PodSecurity" in rejection.stderr, "Restricted admission did not reject root")
    quota = probe_pod("forge-reject-quota", "forge-untrusted")
    first = quota["spec"]["containers"][0]
    first["resources"] = {"requests": {"cpu": "900m", "memory": "32Mi"}, "limits": {"cpu": "900m", "memory": "32Mi"}}
    quota["spec"]["containers"].append(dict(first, name="second"))
    rejection = p.k("create", "--dry-run=server", "-f", "-", data=json.dumps(quota), check=False)
    p.require(rejection.returncode and "exceeded quota" in rejection.stderr, "Resource quota did not reject excess reservations")
    report["admission"] = {"root_pod": "denied", "over_quota_pod": "denied", "server_dry_run": True}
    names = ("forge-verifier", "forge-untrusted")
    try:
        for name in names:
            p.k("-n", p.CLUSTER, "delete", "pod", name, "--ignore-not-found")
            p.apply(probe_pod(name, name))
            p.k("-n", p.CLUSTER, "wait", "--for=condition=Ready", "pod/" + name, "--timeout=90s")
        allowed = p.k("-n", p.CLUSTER, "exec", "forge-verifier", "--", "wget", "-qO-", "-T", "5", "http://api:8081/readyz")
        p.require(json.loads(allowed.stdout)["status"] == "ready", "Allowed verifier cannot reach API")
        denied = p.k("-n", p.CLUSTER, "exec", "forge-untrusted", "--", "wget", "-qO-", "-T", "3", "http://api:8081/readyz", check=False)
        p.require(denied.returncode != 0, "Untrusted pod reached API")
        for host, port in (("db", "5432"), ("broker", "5672"), ("100.64.68.77", "22")):
            denied = p.k("-n", p.CLUSTER, "exec", "forge-verifier", "--", "nc", "-z", "-w", "3", host, port, check=False)
            p.require(denied.returncode != 0, "Verifier escaped its network boundary")
        report["network_policy"] = {"verifier_to_api": "allowed", "untrusted_to_api": "denied",
                                     "verifier_to_db_broker_host_ssh": "denied"}
    finally:
        for name in names:
            p.k("-n", p.CLUSTER, "delete", "pod", name, "--ignore-not-found", "--wait=true")
    print("PASS: real RBAC, restricted admission, quotas and positive/negative network paths", flush=True)


def commerce(report):
    with forward():
        code, catalogue = request("/api/v1/products")
        p.require(code == 200 and len(catalogue["products"]) == 3, "Synthetic catalogue is not ready")
        product = next(item for item in catalogue["products"] if item["available"] >= 1)
        key = "kubernetes-acceptance-" + uuid.uuid4().hex
        body = {"items": [{"product_id": product["id"], "quantity": 1}], "fake_payment": "retry_once"}
        code, created = request("/api/v1/orders", body, key)
        p.require(code == 201, "Synthetic checkout failed")
        order = created["order"]["id"]
        code, replay = request("/api/v1/orders", body, key)
        p.require(code == 200 and replay["order"]["id"] == order and replay["idempotency"]["replayed"], "Checkout replay duplicated an order")
        def settled():
            code, value = request("/api/v1/orders/" + order + "/payment")
            payment = value.get("payment", {})
            return payment if code == 200 and payment and payment["status"] == "succeeded" else None
        payment = wait(settled)
        p.require(payment["attempts"] == 2, "Durable retry did not complete in exactly two attempts")
        after = next(item for item in request("/api/v1/products")[1]["products"] if item["id"] == product["id"])
        p.require(after["available"] == product["available"] - 1, "Stock was decremented more than once")
        report["commerce"] = {"order_id": order, "payment": "succeeded", "attempts": 2, "replay": True, "stock_decrement": 1}
    print("PASS: real Kubernetes checkout, idempotency, stock reservation and durable payment retry", flush=True)


def failures(report):
    old = p.get("pods")["items"]
    selected = next(pod for pod in old if pod["metadata"]["labels"].get("app") == "forge-api")
    p.k("-n", p.CLUSTER, "delete", "pod", selected["metadata"]["name"], "--wait=true")
    wait(replica_ready)
    p.require(all(pod["metadata"]["uid"] != selected["metadata"]["uid"] for pod in p.get("pods")["items"]), "Deleted pod was not replaced")
    report["pod_replacement"] = True
    p.k("-n", p.CLUSTER, "scale", "deployment/api", "--replicas=1")
    wait(lambda: p.get("deployment", "api")["spec"]["replicas"] == 2)
    wait(replica_ready)
    report["gitops_drift_repair"] = "Manual replica drift restored to two by Argo CD"
    print("PASS: API pod replacement and autonomous GitOps drift repair", flush=True)
    before_app = p.get("application", "forge-supply", "argocd")
    policy = before_app["spec"]["syncPolicy"]
    try:
        p.k("-n", "argocd", "patch", "application", "forge-supply", "--type=merge", "-p",
            json.dumps({"spec": {"syncPolicy": {"automated": {"enabled": False}}}}))
        patch = {"spec": {"progressDeadlineSeconds": 20, "template": {"spec": {"containers": [{"name": "api",
                     "readinessProbe": {"httpGet": {"path": "/intentionally-missing"}}}]}}}}
        with forward():
            p.k("-n", p.CLUSTER, "patch", "deployment", "api", "--type=strategic", "-p", json.dumps(patch))
            start = time.monotonic()
            requests = 0
            while time.monotonic() - start < 30:
                p.require(request("/api/v1/products")[0] == 200, "Old ready replica stopped serving during a faulty rollout")
                requests += 1
                time.sleep(1)
            deployment = p.get("deployment", "api")
            p.require(any(c["type"] == "Progressing" and c["reason"] == "ProgressDeadlineExceeded"
                          for c in deployment["status"]["conditions"]), "Faulty rollout was not detected")
            p.require(deployment["status"].get("availableReplicas") == 2, "Faulty candidate removed serving replicas")
            report["faulty_rollout"] = {"detected": "ProgressDeadlineExceeded", "serving_replicas": 2,
                                         "successful_catalogue_checks": requests, "source": "controlled manual readiness drift"}
    finally:
        p.k("-n", "argocd", "patch", "application", "forge-supply", "--type=merge", "-p", json.dumps({"spec": {"syncPolicy": policy}}))
        p.k("-n", "argocd", "annotate", "application", "forge-supply", "argocd.argoproj.io/refresh=hard", "--overwrite")
    p.wait_sync()
    p.k("-n", p.CLUSTER, "rollout", "status", "deployment/api", "--timeout=120s")
    p.require(p.get("deployment", "api")["spec"]["template"]["spec"]["containers"][0]["readinessProbe"]["httpGet"]["path"] == "/readyz",
              "GitOps did not restore the trusted probe")
    report["faulty_rollout"]["gitops_recovery"] = True
    print("PASS: bad readiness rollout detected, old replicas kept serving, GitOps restored desired configuration", flush=True)


def git_delivery(report):
    revision = "acceptance-" + uuid.uuid4().hex[:8]
    before = db_fingerprint()
    try:
        candidate = p.publish(LOCK, revision=revision)
        p.wait_sync(candidate)
        p.k("-n", p.CLUSTER, "rollout", "status", "deployment/api", "--timeout=120s")
        observed = p.get("deployment", "api")["spec"]["template"]["metadata"]["annotations"]["forge.local/revision"]
        p.require(observed == revision, "Argo CD did not deploy the new Git commit")
        report["git_commit_delivery"] = {"candidate_commit": candidate, "observed_revision": observed}
    finally:
        baseline = p.publish(LOCK)
        p.wait_sync(baseline)
    p.require(db_fingerprint() == before, "Configuration-only Git deliveries changed business data")
    report["git_commit_delivery"]["baseline_commit"] = baseline
    print("PASS: new local Git commit deployed automatically; baseline restored through a second Git commit", flush=True)


def recovery(report):
    before = db_fingerprint()
    pvc = p.get("persistentvolumeclaim", "data-db-0")["metadata"]["uid"]
    old_uid = p.get("pod", "db-0")["metadata"]["uid"]
    p.k("-n", p.CLUSTER, "delete", "pod", "db-0", "--wait=true")
    wait(lambda: p.get("pod", "db-0")["metadata"]["uid"] != old_uid)
    p.k("-n", p.CLUSTER, "wait", "--for=condition=Ready", "pod/db-0", "--timeout=120s")
    p.require(p.get("persistentvolumeclaim", "data-db-0")["metadata"]["uid"] == pvc, "Database PVC was replaced")
    p.require(db_fingerprint() == before, "Database rows changed during pod replacement")
    wait(replica_ready)
    report["database_pod_recovery"] = {"same_pvc": True, "ten_table_sha256": before}
    print("PASS: PostgreSQL pod recreated using retained PVC; all ten tables unchanged", flush=True)
    started = time.monotonic()
    p.run(["docker", "restart", "--time", "45", p.NODE], timeout=90)
    wait(lambda: p.k("get", "--raw=/readyz", check=False).returncode == 0, 150)
    p.k("wait", "--for=condition=Ready", "node", "--all", "--timeout=120s")
    # Node recovery may replace Pod objects. Re-list live UIDs instead of
    # holding a kubectl wait against the pre-replacement objects.
    wait(workload_ready, 180)
    p.wait_sync()
    p.require(db_fingerprint() == before, "Database rows changed during cluster-node restart")
    with forward():
        p.require(request("/readyz")[0] == 200, "API did not recover after node restart")
    p.owned_node()
    report["node_restart_recovery"] = {"seconds_observed": round(time.monotonic() - started, 2), "ten_table_sha256": before,
                                        "scope": "One Docker-hosted K3s node restart; not host-loss recovery or HA"}
    print("PASS: whole K3s node restart recovered the workload and retained all ten tables", flush=True)


def main():
    p.os.umask(0o077)
    p.guard()
    p.owned_node()
    p.wait_sync()
    before = p.primary()
    report = {"schema": "forge-kubernetes-acceptance-v1", "started_at": datetime.now(timezone.utc).isoformat()}
    try:
        controls(report)
        commerce(report)
        failures(report)
        git_delivery(report)
        recovery(report)
        p.require(p.primary() == before, "Primary runtime/data changed during the Kubernetes exercises")
        report.update(primary_preserved=True, primary_database_sha256=before["database_sha256"],
                      application=p.wait_sync(), finished_at=datetime.now(timezone.utc).isoformat(),
                      limitations="Local GitOps and single-node recovery; no canary controller, HA, cloud, independent identity or cluster admission signature enforcement")
        p.write(p.CACHE / "acceptance.json", report)
        print(json.dumps(report, indent=2))
    except Exception:
        report["failed"] = True
        report["primary_preserved"] = p.primary() == before
        p.write(p.CACHE / "acceptance-failed.json", report)
        raise


if __name__ == "__main__":
    main()
