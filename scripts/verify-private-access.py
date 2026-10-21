#!/usr/bin/env python3
"""Verify private DNS, normal TLS trust, HTTPS origins and blocked raw ports.

Run on Gateway Windows or WSL, outside the workload host. No CA overrides,
credentials, checkout writes or certificate/private-key exports are used.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import socket
import ssl
import urllib.error
import urllib.request

CA_FILE = None

DOMAIN = "mac-svr.tail4b0f9e.ts.net"
IP = "100.64.68.77"
EXPECTED_IPS = {IP, "fd7a:115c:a1e0::6849:444e"}


def require(value, message):
    if not value:
        raise RuntimeError(message)


def request(port, path, origin=None, body=None):
    url = "https://" + DOMAIN + ("" if port == 443 else ":" + str(port)) + path
    headers = {} if origin is None else {"Origin": origin, "Content-Type": "application/json"}
    req = urllib.request.Request(url, headers=headers, data=None if origin is None else json.dumps(body or {}).encode())
    # Private ingress must work directly, independently of corporate HTTP proxies.
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=ssl.create_default_context(cafile=CA_FILE)))
    try:
        with opener.open(req, timeout=30) as response:
            return response.status, response.read(2 * 1024 * 1024), dict(response.headers)
    except urllib.error.HTTPError as error:
        return error.code, error.read(16384), dict(error.headers)


def certificate(port):
    context = ssl.create_default_context(cafile=CA_FILE)
    with socket.create_connection((DOMAIN, port), timeout=30) as connection:
        with context.wrap_socket(connection, server_hostname=DOMAIN) as tls:
            cert = tls.getpeercert()
            expiry = datetime.fromtimestamp(ssl.cert_time_to_seconds(cert["notAfter"]), timezone.utc)
            seconds_left = (expiry - datetime.now(timezone.utc)).total_seconds()
            require(seconds_left > 3600, "Local leaf certificate expires in less than one hour")
            require(tls.version() in {"TLSv1.2", "TLSv1.3"}, "TLS 1.2 or newer required")
            return {"sha256": hashlib.sha256(tls.getpeercert(binary_form=True)).hexdigest(),
                    "dns_names": [name for kind, name in cert["subjectAltName"] if kind == "DNS"],
                    "issuer": cert["issuer"], "not_before": cert["notBefore"], "not_after": cert["notAfter"],
                    "days_left": round(seconds_left / 86400, 2), "tls": tls.version(), "cipher": tls.cipher()[0]}


def negative_tls():
    # An empty trust store must reject the real certificate chain.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    try:
        with socket.create_connection((IP, 443), timeout=15) as connection:
            with context.wrap_socket(connection, server_hostname=DOMAIN):
                raise RuntimeError("The certificate was accepted with no trusted CA")
    except ssl.SSLCertVerificationError:
        pass
    # Correct destination, deliberately wrong server name: fail closed. The
    # server may reject unknown SNI before it can send a certificate.
    try:
        with socket.create_connection((IP, 443), timeout=15) as connection:
            with ssl.create_default_context(cafile=CA_FILE).wrap_socket(connection, server_hostname="wrong.forge.invalid"):
                raise RuntimeError("An unrelated TLS server name was accepted")
    except ssl.SSLError as error:
        wrong_name_result = str(error)
    return {"untrusted_chain_rejected": True, "wrong_server_name_rejected": True,
            "wrong_server_name_error": wrong_name_result}


def closed(port):
    try:
        with socket.create_connection((IP, port), timeout=4):
            raise RuntimeError(f"Raw backend/HTTP port {port} is reachable through Tailscale")
    except (ConnectionRefusedError, TimeoutError):
        return port


def main():
    global CA_FILE
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="Write a credential-free verification receipt outside source")
    parser.add_argument("--ca-file", type=Path, help="Trust the SSH-pinned public lab root without changing the OS trust store")
    args = parser.parse_args()
    CA_FILE = str(args.ca_file.resolve(strict=True)) if args.ca_file else None
    ips = {item[4][0] for item in socket.getaddrinfo(DOMAIN, 443, type=socket.SOCK_STREAM)}
    require(IP in ips and ips <= EXPECTED_IPS, "MagicDNS did not resolve the enrolled Mac identity")
    result = {"format": "forge-private-access-check-v1", "created_at": datetime.now(timezone.utc).isoformat(),
              "client": socket.gethostname(), "dns": sorted(ips), "certificates": {str(p): certificate(p) for p in (443, 8443)}}
    require(result["certificates"]["443"]["dns_names"] == [DOMAIN], "Unexpected certificate SAN")
    status, body, _ = request(443, "/readyz")
    ready = json.loads(body)
    require(status == 200 and ready.get("status") == "ready", "Business API not ready through HTTPS")
    result["instance_id"] = ready["instance_id"]
    status, body, _ = request(443, "/")
    require(status == 200 and b"<!doctype html>" in body.lower(), "Storefront HTML unavailable")
    status, body, _ = request(443, "/api/v1/products")
    require(status == 200 and len(json.loads(body)["products"]) == 3, "Expected synthetic catalogue unavailable")
    expected = [("https://" + DOMAIN, 400, "invalid_key"),
                ("https://untrusted.example", 403, "origin_rejected"),
                ("https://" + DOMAIN + ".evil.example", 403, "origin_rejected"),
                ("http://" + DOMAIN, 403, "origin_rejected"),
                ("https://" + DOMAIN + ":8443", 403, "origin_rejected")]
    for origin, code, error in expected:
        status, body, _ = request(443, "/api/v1/orders", origin)
        require(status == code and json.loads(body)["error"]["code"] == error, "Incorrect browser origin boundary: " + origin)
    status, body, _ = request(8443, "/api/health")
    require(status == 200 and json.loads(body)["database"] == "ok", "Grafana database unavailable through HTTPS")
    status, body, _ = request(8443, "/d/forge-runtime")
    require(status == 200 and b"grafana" in body.lower(), "Grafana dashboard unavailable")
    status, body, _ = request(8443, "/api/ds/query", "https://" + DOMAIN + ":8443", {
        "from": "now-5m", "to": "now", "queries": [{"refId": "A", "datasource": {"type": "prometheus", "uid": "forge-prometheus"},
        "expr": "up", "instant": True, "intervalMs": 1000, "maxDataPoints": 10}]})
    query = json.loads(body).get("results", {}).get("A", {})
    require(status == 200 and query.get("status") == 200 and query.get("frames") and not query.get("error"),
            "Grafana read-only datasource query failed through HTTPS/origin checks")
    result["tls_negative_controls"] = negative_tls()
    with ThreadPoolExecutor(max_workers=4) as pool:
        result["blocked_raw_ports"] = sorted(pool.map(closed, (80, 3000, 3200, 5432, 8081, 9090)))
    result.update(status="passed", browser_origin_checks=5, grafana_datasource_query_passed=True, business_writes=0)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
