#!/usr/bin/env python3
"""Operator-reviewed private ingress for the dedicated Mac and its local CA.

Default: validate and print a plan. --apply changes the API origin and installs
the native Caddy profile. This is root administration, not a release verifier.
Run from a reviewed source tree containing deploy/containers/{stack.py,compose.yaml}.
"""
import argparse
from datetime import datetime, timezone
import fcntl
import grp
import hashlib
import importlib.machinery
import importlib.util
import json
import os
from pathlib import Path
import socket
import subprocess
import urllib.error
import urllib.request

DOMAIN = "mac-svr.tail4b0f9e.ts.net"
IP = "100.64.68.77"
ORIGIN = "https://" + DOMAIN
ROOT = Path("/etc/forge/containers")
BIN = Path("/opt/forge/bin/container-stack")
PATHS = [BIN, ROOT / "compose.yaml", ROOT / "settings.json", ROOT / "stack.env"]


def require(value, message):
    if not value:
        raise RuntimeError(message)


def read(*args):
    return subprocess.check_output(args, text=True, timeout=30)


def serve():
    return json.loads(read("tailscale", "serve", "status", "--json")) or {}


def request(path, origin=None):
    headers = {} if origin is None else {"Origin": origin, "Content-Type": "application/json"}
    req = urllib.request.Request("http://127.0.0.1:8081" + path, headers=headers,
                                 data=None if origin is None else b"{}")
    try:
        with urllib.request.urlopen(req, timeout=10) as response:
            return response.status, json.load(response)
    except urllib.error.HTTPError as error:
        return error.code, json.load(error)


def load_stack():
    import sys
    sys.path.insert(0, str(BIN.parent))
    loader = importlib.machinery.SourceFileLoader("forge_access_stack", str(BIN))
    spec = importlib.util.spec_from_loader(loader.name, loader)
    module = importlib.util.module_from_spec(spec)
    loader.exec_module(module)
    return module


def containers():
    result = json.loads(read("docker", "container", "inspect", *[
        f"forge-runtime-{name}-1" for name in ("api", "relay", "worker", "db", "broker", "collector", "prometheus", "tempo", "grafana")]))
    require(all(c["State"]["Running"] for c in result), "All nine runtime services must be running")
    return {c["Name"].strip("/"): c["Id"] for c in result}


def atomic(path, content, mode, gid):
    temporary = path.with_name("." + path.name + ".private-access-next")
    with temporary.open("xb") as output:
        output.write(content)
    temporary.chmod(mode)
    os.chown(temporary, 0, gid)
    temporary.replace(path)


def rendered(compose, env):
    return json.loads(read("docker", "compose", "--env-file", str(env), "-f", str(compose),
                           "-f", "/etc/forge/observability/compose.yaml", "-p", "forge-runtime", "config", "--format", "json"))


def configure(args):
    require(os.geteuid() == 0 and socket.gethostname() == "mac-svr" and os.uname().machine == "aarch64",
            "This operation requires root on the enrolled ARM64 mac-svr")
    os.umask(0o077)
    lock = open("/run/lock/forge-container-stack.lock", "a")
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    status = json.loads(read("tailscale", "status", "--json"))
    require(status["BackendState"] == "Running" and status["Self"]["DNSName"].rstrip(".") == DOMAIN
            and IP in status["Self"]["TailscaleIPs"] and status["CurrentTailnet"]["MagicDNSEnabled"],
            "Enrolled Tailscale identity or MagicDNS differs; review constants before changing ingress")
    require(serve() == {}, "Existing Serve/Funnel configuration needs separate review")
    if args.disable:
        unit = Path("/etc/systemd/system/forge-ingress.service")
        require(unit.read_bytes() == Path(__file__).with_name("forge-ingress.service").read_bytes(),
                "Installed ingress unit differs from this reviewed profile")
        subprocess.run(["systemctl", "disable", "--now", "forge-ingress.service"], check=True, timeout=30)
        print("Private HTTPS disabled; application, loopback forwards and data retained.")
        return
    if args.apply:
        require(args.binary is not None, "Select the reviewed native Caddy build with --binary")
        expected_binary = json.loads(Path(__file__).with_name("caddy.lock.json").read_text())["native_build"]["binary_sha256"]
        require(not args.binary.is_symlink() and args.binary.is_file() and args.binary.stat().st_size < 128 * 1024 * 1024
                and hashlib.sha256(args.binary.read_bytes()).hexdigest() == expected_binary,
                "Selected native Caddy binary differs from the reviewed lock; no live files changed")
    old_bytes = {str(path): path.read_bytes() for path in PATHS}
    old_modes = {str(path): (path.stat().st_mode & 0o777, path.stat().st_gid) for path in PATHS}
    original_stack = old_bytes[str(BIN)]
    source = Path(__file__).resolve().parents[2] / "deploy/containers"
    candidate_stack = (source / "stack.py").read_bytes()
    addition = b'    if data.get("public_origin"):\n        env += "COMMERCE_PUBLIC_ORIGIN=" + data["public_origin"] + "\\n"\n'
    require(candidate_stack == original_stack or candidate_stack.replace(addition, b"") == original_stack,
            "Installed controller differs beyond the reviewed public-origin addition")
    candidate_compose = (source / "compose.yaml").read_bytes()
    data = json.loads(old_bytes[str(ROOT / "settings.json")])
    require(data["phase"] == "primary" and data.get("telemetry_enabled") and data.get("payments_enabled"),
            "Only the current payment/telemetry primary is supported")
    require(data.get("public_origin") in (None, ORIGIN), "An unrelated public origin is configured")
    before_ids = containers()
    require(request("/readyz")[0] == 200, "The current business API must be ready")
    plan = {"origin": ORIGIN, "grafana": ORIGIN + ":8443/d/forge-runtime", "issuer": "caddy/internal", "public_acme": False,
            "source_sha256": {"stack.py": hashlib.sha256(candidate_stack).hexdigest(),
                              "compose.yaml": hashlib.sha256(candidate_compose).hexdigest()},
            "changes_requested": bool(args.apply)}
    print(json.dumps(plan, indent=2), flush=True)
    if not args.apply:
        return
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    folder = Path("/var/backups/forge/private-access") / stamp
    folder.mkdir(parents=True, mode=0o700)
    for path, content in old_bytes.items():
        (folder / Path(path).name).write_bytes(content)
    # Render and compare before installing any live configuration.
    candidate_file = folder / "candidate.yaml"
    candidate_file.write_bytes(candidate_compose)
    old_config = rendered(ROOT / "compose.yaml", ROOT / "stack.env")
    new_config = rendered(candidate_file, ROOT / "stack.env")
    expected = json.loads(json.dumps(old_config))
    expected["services"]["api"]["environment"]["COMMERCE_PUBLIC_ORIGIN"] = data.get("public_origin", "")
    require(new_config == expected, "Candidate Compose differs beyond the one API origin environment field")
    stack = load_stack()
    before_fingerprint = stack.fingerprint()
    changed = False
    try:
        for path, content in ((BIN, candidate_stack), (ROOT / "compose.yaml", candidate_compose)):
            if path.read_bytes() != content:
                mode, gid = old_modes[str(path)]
                atomic(path, content, mode, gid)
                changed = True
        stack = load_stack()
        if data.get("public_origin") != ORIGIN:
            stack.save(dict(data, public_origin=ORIGIN))
            changed = True
        if changed:
            stack.compose("config", "--quiet")
            stack.compose("up", "-d", "--no-deps", "--pull", "never", "--wait", "--wait-timeout", "90", "api")
        stack.ready()
        require(request("/api/v1/orders", ORIGIN)[0] == 400, "Deployed API must accept the configured HTTPS origin")
        require(request("/api/v1/orders", "https://untrusted.example")[0] == 403, "Unrelated browser origins must remain rejected")
        require(args.binary is not None, "Select the reviewed native Caddy build with --binary")
        subprocess.run(["/usr/bin/python3", str(Path(__file__).with_name("install-proxy.py")), "--binary", str(args.binary)], check=True, timeout=240)
        require(serve() == {}, "Tailscale Serve/Funnel must remain unused")
        after_ids = containers()
        require(all(after_ids[name] == value for name, value in before_ids.items() if name != "forge-runtime-api-1"),
                "Only the API container may be replaced")
        require(stack.fingerprint() == before_fingerprint, "All ten business tables must retain their canonical fingerprint")
        receipt = dict(plan, format="forge-private-access-v1", created_at=datetime.now(timezone.utc).isoformat(),
                       changed=changed, backup=str(folder),
                       before_containers=before_ids, after_containers=after_ids,
                       fingerprint=before_fingerprint, business_rows_preserved=True, funnel_enabled=False)
        evidence = Path("/srv/forge/artifacts") / ("private-access-" + stamp + ".json")
        evidence.write_text(json.dumps(receipt, indent=2) + "\n")
        evidence.chmod(0o640)
        os.chown(evidence, 0, grp.getgrnam("forge-ops").gr_gid)
        print("Configured local-CA HTTPS. Transfer only the public root through pinned SSH, then verify on Gateway.")
        print("Receipt:", evidence)
    except BaseException:
        # Preserve the primary database; restore only application configuration.
        # The proxy installer independently restores its previous unit/config.
        for path, content in old_bytes.items():
            mode, gid = old_modes[path]
            atomic(Path(path), content, mode, gid)
        if changed:
            load_stack().compose("up", "-d", "--no-deps", "--pull", "never", "--wait", "--wait-timeout", "90", "api")
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--apply", action="store_true")
    group.add_argument("--disable", action="store_true", help="Stop only the matching ingress unit, retaining data and app configuration")
    parser.add_argument("--binary", type=Path, help="Reviewed native Caddy executable; required for apply")
    try:
        configure(parser.parse_args())
    except (RuntimeError, ValueError, OSError, subprocess.SubprocessError) as error:
        raise SystemExit("PRIVATE ACCESS DENIED/FAILED: " + str(error))
