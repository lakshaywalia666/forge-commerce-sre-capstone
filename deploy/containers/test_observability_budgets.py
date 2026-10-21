#!/usr/bin/env python3
"""Compare the independently enforced runtime budgets with resolved Compose.

No daemon, container, secret contents or workload is accessed. Seeded stale,
oversized and wrong-CPU configurations must fail the production predicate.
"""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("forge_stack_budget", HERE / "stack.py")
stack = importlib.util.module_from_spec(spec)
spec.loader.exec_module(stack)

with tempfile.TemporaryDirectory(prefix="forge-compose-budget-") as folder:
    env = {name: os.environ[name] for name in ("PATH", "HOME") if name in os.environ}
    env.update(FORGE_IMAGE="forge-budget-check:fixture", FORGE_TEST_IMAGE="forge-budget-check:fixture",
               FORGE_PORT="8081", FORGE_VOLUME="forge-budget-fixture", FORGE_SECRET_DIR=folder,
               FORGE_OBS_DIR=folder, COMPOSE_MENU="false")
    empty = Path(folder) / "empty.env"
    empty.touch()
    config = json.loads(subprocess.check_output(["docker", "compose", "--env-file", str(empty),
        "-f", str(HERE / "compose.yaml"), "-f", str(HERE.parent / "observability/compose.yaml"),
        "config", "--format", "json"], env=env))
    for service in stack.MONITORING_BUDGETS:
        selected = config["services"][service]
        observed = {"Memory": int(selected["mem_limit"]), "NanoCpus": round(float(selected["cpus"]) * 1_000_000_000)}
        assert stack.monitoring_budget_matches(service, observed), service + " Compose/runtime-verifier drift"
    for seeded in ({"Memory": 384 * 1024 * 1024, "NanoCpus": 1_000_000_000},
                   {"Memory": 1536 * 1024 * 1024, "NanoCpus": 1_000_000_000},
                   {"Memory": 768 * 1024 * 1024, "NanoCpus": 500_000_000}):
        assert not stack.monitoring_budget_matches("grafana", seeded), "Incorrect Grafana budget was accepted"
print("PASS: four Compose/verifier budgets match; stale, oversized and wrong-CPU fixtures rejected")
