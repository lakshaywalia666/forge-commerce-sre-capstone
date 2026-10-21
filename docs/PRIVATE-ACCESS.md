# Private DNS, HTTPS and local PKI

Forge uses **Caddy's private CA on the Mac**. Certificates, private keys, signing and renewal stay on that machine. The existing Tailscale connection and MagicDNS connect Gateway at home to the Mac at the office. No Tailscale HTTPS setting, public ACME request, certificate-transparency publication, purchased domain or additional cloud account is required. This does not make the existing Tailscale network independent of its control plane.

| Address | Backend | Scope |
| --- | --- | --- |
| `https://mac-svr.tail4b0f9e.ts.net/` | Mac `127.0.0.1:8081` | Real Forge Supply storefront and commerce API |
| `https://mac-svr.tail4b0f9e.ts.net:8443/d/forge-runtime` | Mac `127.0.0.1:3000` | Existing Grafana Viewer |
| `ssh forge-mac` | Tailscale `100.64.68.77:22` | Existing pinned SSH keys |

These addresses are live for configured lab clients; Tailscale and the pinned public lab root are required. The full hostname must match the certificate; a bare name, SSH alias, localhost or IP is not a replacement HTTPS name.

```mermaid
flowchart LR
  Browser["Gateway: pinned public lab root"] --> DNS["Existing private MagicDNS"]
  DNS --> TS["Existing encrypted Tailscale connection"]
  TS --> TLS["Mac Caddy: private HTTPS 443 / 8443"]
  CA["Mac private CA: root + intermediate"] -->|Local issuance / renewal| TLS
  TLS -->|443 to loopback 8081| API["Storefront + Go API"]
  TLS -->|8443 to loopback 3000| Grafana["Grafana Viewer"]
  API --> DB["Private PostgreSQL / jobs network"]
```

## Trust and boundaries

The [explicit JSON profile](../deploy/private-access/caddy.json) selects the internal issuer for one named subject and explicitly automates that certificate. HTTP automatic certificate-policy generation and HTTP/3 are disabled. The installer rejects implicit subjects, a public issuer or re-enabled HTTP automatic policy generation. HTTPS binds only the Mac's Tailscale IPv4. Backend listeners remain private. No Tailscale Serve/Funnel, router forwarding, hosts-file or static-IP change is used.

Caddy's root is trusted only where its public certificate is explicitly installed or selected. Windows installation targets **CurrentUser/Root**, after checking DER SHA256 against the pinned-SSH receipt. This authorizes certificates issued by that CA in the user's trust store. Protect its private keys and remove that matching root when retiring the lab. WSL checks select an explicit CA file without changing system trust. Private keys never enter source/OneDrive or leave the Mac. See [Caddy local HTTPS](https://caddyserver.com/docs/automatic-https#local-https) and [internal issuer settings](https://caddyserver.com/docs/caddyfile/options#local-certs).

This is a synthetic, single-operator lab. Tailscale network admission is the access boundary; the commerce API has no application login and an admitted client can make synthetic purchases. Origin checks reject unrelated browser writes but do not authenticate clients. CLI requests without Origin remain allowed. Review account grants, sharing and identities before adding people. The script checks node identity and local configuration, not the full account policy.

## Configure the server

First build, scan, sign and promote the app through [the existing release gate](DELIVERY.md). Optional `COMMERCE_PUBLIC_ORIGIN` adds exactly one canonical HTTPS DNS origin to the existing development allowlist. Invalid configuration fails startup; Host/Forwarded/X-Forwarded headers cannot grant write access. Unit and real PostgreSQL/TLS tests cover rejection, checkout and retry inventory preservation.

From a reviewed source tree on the Mac, preserving `deploy/private-access` and `deploy/containers` layout:

```sh
sudo python3 <reviewed-source>/deploy/private-access/configure.py
# As lw, without sudo, into a new nonsynced directory:
python3 <reviewed-source>/deploy/private-access/build-proxy.py <new-build-directory>
sudo python3 <reviewed-source>/deploy/private-access/configure.py --apply --binary <new-build-directory>/caddy
```

This is root operator administration, not an independent release verifier. Plan checks the dedicated ARM64 Mac, exact Tailscale DNS/IP identity, healthy nine-container primary and absence of Serve/Funnel. Apply takes the deployment maintenance lock, backs up protected prior files and compares rendered Compose, allowing only the API origin field. The controller may differ only by the optional-origin addition. Only API is recreated; eight other container identities and the canonical ten-table fingerprint must remain unchanged. A failure restores app configuration without restoring a database over newer writes.

The selected proxy is **Caddy 2.11.7-forge.1**, rebuilt from the [official 2.11.7 source](https://github.com/caddyserver/caddy/releases/tag/v2.11.7). The upstream module/checksum-database identities, patched dependency graph, minimal entrypoint, Go 1.27.3 toolchain selection and final ARM64 executable SHA256 are pinned. `golang.org/x/net` is upgraded to v0.60.0; only the modules needed for this proxy/PKI profile are registered. The installer accepts only that reviewed binary digest and builds nothing as root. This is a local build, not an upstream-published binary or a claimed hermetic build.

The upstream prebuilt executable's binary scan reported 14 advisories, including outdated Go 1.26.8 and x/net v0.59.0. It was never installed as the service. The rebuilt binary removes those 13 fixed reports but still reports [GO-2026-5932](https://pkg.go.dev/vuln/GO-2026-5932), an unmaintained OpenPGP dependency with no fixed version. The binary scan exits 3; it is not a clean scan and no advisory is suppressed. This configuration issues local ECDSA certificates and does not offer OpenPGP functionality; that scope does not prove the dependency is universally unreachable. Removal/replacement of the legacy parser remains remediation work. Native proxy findings are separate from application-image CI gates, just as existing monitoring-vendor findings are. Do not present this lab profile as production security acceptance.

The dedicated `forge-ingress` account has no login, Docker membership or access to the protected `/etc/forge` parent. Its public configuration is in separate `/etc/forge-ingress`. Private state/admin socket directories are mode 0700. The systemd service has only `CAP_NET_BIND_SERVICE`, a read-only system, restricted address families, 192 MiB hard memory, 64 MiB Go soft limit, half a CPU and 64 tasks. Its cgroup IP filter permits loopback and Tailscale IPv4 only, denying public egress. This adds a native service and retains nine Docker services.

Validation uses the service account and persistent CA state. Repeat application retains CA identity and avoids replacing converged API/service processes. The proxy installer saves/restores its previous unit/config on startup failure; it does not downgrade the pinned binary as a workload rollback. Inspect unfamiliar existing configuration/accounts before adopting them.

## Pin and trust the public root

Through pinned SSH, copy only `/srv/forge/artifacts/forge-local-root.crt` and `/srv/forge/artifacts/local-ca.json` to Gateway's nonsynced `%USERPROFILE%\.cache\forge-lab\private-access`. Independently read the receipt through `ssh forge-mac` and compare `root_der_sha256` and `root_pem_sha256`. No private file under `/var/lib/forge-ingress` is exported.

In PowerShell, with the actual SSH-verified fingerprint:

```powershell
.\deploy\private-access\trust-windows.ps1 `
  -CertificatePath "$env:USERPROFILE\.cache\forge-lab\private-access\forge-local-root.crt" `
  -ExpectedDerSha256 <SSH-verified-root-DER-SHA256>
```

Then open the full HTTPS URL. Do not click through a certificate warning as acceptance. A new client needs the same pinned public root. Some browsers maintain separate trust stores; inspect the actual browser result.

## Verify and diagnose

On Gateway Windows or WSL:

```sh
python3 scripts/verify-private-access.py --ca-file <pinned-public-root.crt> \
  --output <nonsynced-cache>/private-access-check.json
```

The check uses real DNS and normal TLS chain/name validation against the selected root. It checks both services, TLS/SAN/lifetime, storefront, catalogue, readiness, five origin cases and a read-only Grafana datasource POST through its HTTPS origin checks. It creates no order. An empty trust store and a wrong TLS name must fail. Raw HTTP, Grafana, database, Prometheus, Tempo and API ports must be unreachable on Tailscale IPv4. This is a scoped route test, not an internet penetration test or tailnet ACL audit.

1. **DNS:** Linux `getent ahosts mac-svr.tail4b0f9e.ts.net` or PowerShell `Resolve-DnsName`. Expected IPv4: `100.64.68.77`; office Wi-Fi is not a cross-site fallback.
2. **Network:** `tailscale ping mac-svr`; check peer/VM status. Keep backend listeners private.
3. **TLS:** inspect full hostname, pinned root, issuer, expiry and clock. WSL: `openssl s_client -connect mac-svr.tail4b0f9e.ts.net:443 -servername mac-svr.tail4b0f9e.ts.net -CAfile <root.crt> -verify_return_error -verify_hostname mac-svr.tail4b0f9e.ts.net`.
4. **Proxy:** `systemctl status forge-ingress`; `journalctl -u forge-ingress`; `ss -lnt`. Admin uses a private Unix socket, not a TCP port.
5. **Backend:** `curl -fsS http://127.0.0.1:8081/readyz`; `curl -fsS http://127.0.0.1:3000/api/health`; `sudo /opt/forge/bin/container-stack status`.
6. **Writes:** compare the exact browser scheme/host/port with protected `public_origin`. Do not reflect Origin or trust client-supplied forwarding headers.

Empty-trust-store and wrong-name controls are safe certificate failure drills that leave CA, DNS and services intact.

## Renewal and recovery

Caddy renews local leaf/intermediate certificates using its persistent CA. Default leaf lifetime is short; the client check fails below **one hour** remaining. This is on demand; no scheduler or automatic notification is claimed. Automatic renewal behavior is separate from an actually measured renewal test. Never delete state to renew a certificate. Public CA connectivity is unnecessary for issuance; the existing Tailscale network still has its normal connectivity requirements.

The enabled systemd service starts after boot and retries if its Tailscale bind address is not ready. Startup configuration alone does not prove reboot recovery. Preserve `/var/lib/forge-ingress` and matching client trust. Full CA disaster recovery, offline root custody and revocation distribution remain later exercises; an online lab root is not an enterprise CA design.

To stop HTTPS while retaining app/SSH/data:

```sh
sudo python3 <reviewed-source>/deploy/private-access/configure.py --disable
```

Reapply reviewed configuration to restore it. Remove Windows trust using the same script/file/fingerprint with `-Remove`; never delete other roots. After host loss, review the node identity and either securely recover the CA or explicitly enroll a new fingerprint on clients. Silently replacing trusted roots is not recovery.

## Corrections verified during rollout

The first Caddyfile adapted to an internal catch-all policy, but Caddy's HTTP automation added a special `.ts.net` manager policy at runtime. That path attempted public ACME: an account was registered, but both domain challenges failed with NXDOMAIN and no public certificate was issued. The proxy was stopped and its unit rolled back. An adapted-config check alone was insufficient. The final JSON disables that HTTP automation and declares the exact internally issued subject/certificate explicitly. A separate cgroup test first connected to the public target without restrictions, then proved the same TCP target was blocked under the service's IP policy while loopback remained reachable. The final served chain verifies against the Mac-generated root. The earlier accidental request remains part of the incident record; it is not described as a successful all-local issuance.

The first unprivileged validation also exposed restrictive-umask directory modes and the existing protected `/etc/forge` parent. Public binary/config directory modes are now explicit, and the proxy uses separate `/etc/forge-ingress`; the application credential directory permissions were not widened.

A signed application promotion then encountered the old 384 MiB Grafana assertion left in the maintenance controller after its measured 768 MiB adjustment. It selected the previous application images without restoring the database; rollback verification hit the same stale assertion. The corrected predicate requires exact current memory **and CPU** budgets. A new CI consistency check resolves Compose independently and rejects the stale 384 MiB, oversized and wrong-CPU fixtures. The previous failed plan remains audit evidence; retry requires a fresh plan after validating the repaired controller.

## Acceptance

Accepted on **21 October 2026**. Windows uses the current user's pinned root; WSL selects that public root explicitly. Both passed TLS 1.3 chain/name validation, ready API, three-product catalogue, storefront HTML, five browser-origin cases, Grafana health/dashboard/data query, empty-trust-store rejection, wrong-name rejection and blocked raw ports **80, 3000, 3200, 5432, 8081, 9090**. Checks created zero orders; a separate 32-request catalogue-read sample exercised the dashboard without business writes.

| Check | Recorded result |
| --- | --- |
| Requested server reboot | Boot `1fb0c704-dff4-4c0d-9294-8d6b7545f342` changed to `58b6d069-6270-470f-93bc-a0c336814c16`; nine containers recovered; all ten tables retained |
| Host identity | Tailscale `100.64.68.77`, home DHCP `192.168.1.27`; transfers stay on pinned Tailscale SSH |
| Full app CI | Commit `62fd489384f90933cea5276e47343192df942c09`, run `20261021T165841Z-ee6db4ef`; native AMD64/ARM64, race/vet/frontend, security/release controls, six ingress controls and monitoring-budget consistency passed |
| Verified promotion | Plan `20261021T170431Z-ceb0e1bf` promoted; source `7cedefbeeac1f98357df5daba94aa6656d8330a18dd76b999b311137addad25f`, release `6d33cc13c3bef54d76e0e1e515647dfc837fac9318606f419a53ad65336159a5` |
| Native proxy build | Windows ARM64 cross-build and real Mac ARM64 rebuild produced identical SHA256 `66730522decb84fda3bfd7eeac98d48be2ff4d017b47fd0073a03456716ec8ed` |
| Root DER SHA256 | `dd3d00c6dd06f4eee151ce64855a6bfef18fdf21cfe13d5c888633327dae787f`; only the public certificate was transferred |
| Local leaf | Correct hostname, Forge private intermediate; initial validity `2026-10-21T16:51:48Z` to `2026-10-22T04:51:48Z` (12 hours) |
| First ingress apply | `private-access-20261021T170614Z.json`: only API configuration/container changed; eight other container identities retained |
| Repeat apply | `private-access-20261021T170856Z.json`: `changed: false`; nine container identities and CA/leaf retained |
| Proxy restart | `experiments/private-access/check-service-restart.py` changed only its native PID; root/leaf, nine container IDs/restart counts and API instance retained |
| Egress control | Public TCP baseline connected; identical target blocked under service IP policy while loopback succeeded; `private-ingress-egress-check.json` |
| Host baseline | Final live ARM64 Ansible check: `ok=34 changed=0 unreachable=0 failed=0` |
| Data invariant | Ten-table fingerprint `509ec8cd73bfd48c995772424fa7511b9635d7ed8d132abe5baca8cbff2e83d8` throughout reboot, deployment, verifier repair and ingress configuration |

Promotion replaced API/relay/worker; the later origin configuration replaced API alone. No operation restored a dump over the primary. The fresh pre-promotion dump was restore-checked in a separate temporary database. Final API instance is `8ca74023-02ec-454f-aa34-bb1af151e0e5`. A final point observation showed approximately 8 MiB Caddy memory and 31 GiB free root storage; these are not capacity guarantees.

Credential-free receipts, both client checks, scans and controller/reboot/restart evidence were copied to Gateway `C:\Users\hello\.cache\forge-lab\private-access\evidence` and WSL `~/.cache/forge-lab/private-access/evidence`. Root keys, operational passwords and signing keys were excluded. Full CA/host recovery and an observed leaf-renewal cycle remain untested; the proxy service restart does not claim a complete post-install VM reboot. The OpenPGP advisory and monitoring-vendor findings remain open.

Recorded browser view: [Grafana through the private HTTPS origin](assets/readme/runtime-private-https.jpg). The request chart includes catalogue reads and rejected order-validation requests; it is not a claim of completed purchases or live availability.
