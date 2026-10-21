"""Generate private broker bootstrap files. Never print credential values."""
import base64
import hashlib
import json
import os
from pathlib import Path
import secrets

IMAGE = "rabbitmq:4.4.0-alpine@sha256:8668a6ed4a878a6619213d9d5721dd4983ecb662312fe233816e1d1ff8a96753"


def generate(directory, host="broker", root_owned=True):
    directory = Path(directory)
    names = ("relay_url", "worker_url", "broker-definitions.json", "rabbitmq.conf")
    if any((directory / name).exists() for name in names):
        raise RuntimeError("Broker files already exist; preserve matching credentials and volume.")
    users = []
    permissions = []
    urls = {}
    for role in ("relay", "worker"):
        password = secrets.token_hex(32)
        salt = secrets.token_bytes(4)
        hashed = base64.b64encode(salt + hashlib.sha256(salt + password.encode()).digest()).decode()
        users.append({"name": "forge_" + role, "password_hash": hashed, "hashing_algorithm": "rabbit_password_hashing_sha256", "tags": []})
        permissions.append({"user": "forge_" + role, "vhost": "forge", "configure": "^$", "write": "^forge\\.payments$" if role == "relay" else "^$", "read": "^forge\\.payments$" if role == "worker" else "^$"})
        urls[role + "_url"] = f"amqp://forge_{role}:{password}@{host}:5672/forge?heartbeat=5"
    definitions = {"users": users, "vhosts": [{"name": "forge"}], "permissions": permissions,
        "exchanges": [{"name": name, "vhost": "forge", "type": "direct", "durable": True, "auto_delete": False, "internal": False, "arguments": {}} for name in ("forge.payments", "forge.payments.dead")],
        "queues": [
            {"name": "forge.payments.dead", "vhost": "forge", "durable": True, "auto_delete": False, "arguments": {"x-queue-type": "quorum", "x-quorum-initial-group-size": 1}},
            {"name": "forge.payments", "vhost": "forge", "durable": True, "auto_delete": False, "arguments": {"x-queue-type": "quorum", "x-quorum-initial-group-size": 1, "x-delivery-limit": 20, "x-dead-letter-exchange": "forge.payments.dead", "x-dead-letter-routing-key": "failed", "x-dead-letter-strategy": "at-least-once", "x-overflow": "reject-publish", "x-max-length-bytes": 16777216}}],
        "bindings": [{"source": name, "vhost": "forge", "destination": name, "destination_type": "queue", "routing_key": key, "arguments": {}} for name, key in (("forge.payments", "requested"), ("forge.payments.dead", "failed"))]}
    values = dict(urls, **{"broker-definitions.json": json.dumps(definitions), "rabbitmq.conf": "listeners.tcp.default = 5672\nvm_memory_high_watermark.absolute = 256MiB\ndisk_free_limit.absolute = 512MiB\ndefinitions.import_backend = local_filesystem\ndefinitions.local.path = /run/secrets/broker-definitions.json\nlog.console = true\nlog.console.level = warning\n"})
    for name, value in values.items():
        path = directory / name
        with open(path, "x", opener=lambda p, flags: os.open(p, flags, 0o400)) as out:
            out.write(value + "\n")
        if root_owned:
            os.chown(path, 10001 if name.endswith("_url") else 100, 10001 if name.endswith("_url") else 101)
        else:
            # Test files are individually mounted; the host parent remains 0700.
            path.chmod(0o444)
