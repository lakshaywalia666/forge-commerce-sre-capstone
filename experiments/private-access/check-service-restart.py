#!/usr/bin/env python3
"""Restart only the installed private proxy and prove certificate persistence.

Root on mac-svr only. Retains CA state and never exports private keys or changes
an application/database container. Full VM reboot and leaf renewal are separate.
"""
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import socket
import ssl
import subprocess
import time
import urllib.request

DOMAIN = "mac-svr.tail4b0f9e.ts.net"
NAMES = ["forge-runtime-" + name + "-1" for name in
         ("api", "relay", "worker", "db", "broker", "collector", "prometheus", "tempo", "grafana")]


def read(*args):
    return subprocess.check_output(args, text=True, timeout=15).strip()


def certificate():
    context = ssl.create_default_context(cafile="/srv/forge/artifacts/forge-local-root.crt")
    with socket.create_connection(("100.64.68.77", 443), timeout=5) as connection:
        with context.wrap_socket(connection, server_hostname=DOMAIN) as tls:
            return hashlib.sha256(tls.getpeercert(binary_form=True)).hexdigest()


def ready():
    with urllib.request.urlopen("http://127.0.0.1:8081/readyz", timeout=5) as response:
        return json.load(response)


def main():
    if os.geteuid() != 0 or socket.gethostname() != "mac-svr":
        raise RuntimeError("Root on the dedicated Mac is required")
    unit = read("systemctl", "cat", "forge-ingress.service")
    assert "User=forge-ingress" in unit and "IPAddressDeny=any" in unit
    assert "IPAddressAllow=localhost" in unit and "IPAddressAllow=100.64.0.0/10" in unit
    before = read("docker", "inspect", "--format", "{{.Id}} {{.State.Running}} {{.RestartCount}}", *NAMES)
    assert len(before.splitlines()) == 9 and all(" true " in line for line in before.splitlines())
    root = Path("/srv/forge/artifacts/forge-local-root.crt").read_bytes()
    leaf = certificate()
    backend = ready()
    pid = read("systemctl", "show", "forge-ingress.service", "--property=MainPID", "--value")
    subprocess.run(["systemctl", "restart", "forge-ingress.service"], check=True, timeout=30)
    for attempt in range(20):
        try:
            after_leaf = certificate()
            break
        except OSError:
            if attempt == 19:
                raise
            time.sleep(0.5)
    after_pid = read("systemctl", "show", "forge-ingress.service", "--property=MainPID", "--value")
    assert pid != after_pid and after_pid != "0"
    assert root == Path("/srv/forge/artifacts/forge-local-root.crt").read_bytes() and leaf == after_leaf
    assert backend == ready() and before == read("docker", "inspect", "--format", "{{.Id}} {{.State.Running}} {{.RestartCount}}", *NAMES)
    result = {"format": "forge-private-proxy-restart-v1", "created_at": datetime.now(timezone.utc).isoformat(),
              "before_pid": pid, "after_pid": after_pid, "leaf_sha256": leaf,
              "root_certificate_retained": True, "leaf_certificate_retained": True,
              "all_nine_container_ids_and_restart_counts_retained": True, "api_instance_retained": backend["instance_id"]}
    output = Path("/srv/forge/artifacts/private-proxy-restart-20261021.json")
    output.write_text(json.dumps(result, indent=2) + "\n")
    output.chmod(0o644)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
