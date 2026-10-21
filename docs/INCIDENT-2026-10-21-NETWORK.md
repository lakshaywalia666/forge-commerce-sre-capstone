# Forge network loss after VMware suspend/resume

## Verified identity and symptoms

On 2026-10-21 the replacement VM was reachable with its pinned SSH key as `lw@mac-svr`, Tailscale `100.64.68.77`. DHCP changed from the prior `.14` to `192.168.1.22`, then `192.168.1.24/24` during further suspend/resume activity. The boot ID remained `9be28b38-2df6-4cb8-a485-43aaf9883331` during these checks; the user confirmed that quitting Fusion had suspended the VM. This evidence must not be described as a new clean reboot test.

All nine containers were running, and all five business container health checks passed, but HTTP through host loopback ports timed out. The three Docker bridges had lost their host IPv4 gateway addresses and connected routes. Container-internal checks therefore did not establish published-port reachability.

## Failure mechanism

The installed `/etc/vmware-tools/scripts/vmware/network` enumerates active Ethernet-type links, including Docker bridges/veths. On suspend it stops networkd, brings those links down and executes `ip addr flush`. On resume it restarts networking and brings the links up; Docker-owned gateway addresses are not recreated by networkd because the bridges are unmanaged there.

The guest logs `/var/log/vmware-network.log` and `.1.log` record the 02:45:50 UTC suspend and 02:46:13 resume, including all three Forge bridges. A bridge repair at 02:41:52 succeeded, and the same address loss recurred after that suspend. Together, the installed code, logs, repeated symptoms and confirmed user suspend establish this mechanism for this incident. The upstream project also tracks [Docker interface handling during suspend/resume](https://github.com/vmware/open-vm-tools/issues/753).

## Applied recovery and mitigation

`infra/hosts/mac-svr/repair-bridge-addresses.py` inspected Docker's existing network metadata, then added only the missing gateway addresses. It accepts the three owned Forge networks and Docker's explicitly identified built-in `docker0` bridge; it refuses unexpected networks, drivers, ownership or existing addresses. No network recreation, application restart or data reset was needed.

| Existing Docker network | Host interface | Restored gateway |
| --- | --- | --- |
| Built-in `bridge` | `docker0` | `172.17.0.1/16` |
| `forge-runtime_frontend` | `br-0b4efdc7bae0` | `172.19.0.1/16` |
| `forge-runtime_backend` | `br-34b4a63746c3` | `172.18.0.1/16` |
| `forge-runtime_telemetry` | `br-d752942a1178` | `172.20.0.1/16` |

`infra/hosts/mac-svr/protect-vmware-network.py` then disabled **both** VMware suspend/resume scripts through the supported `vmware-toolbox-cmd` interface and restarted open-vm-tools. It refuses custom power scripts/hooks, backs up existing `tools.conf` under root-only `/var/backups/forge/vmware-tools/`, and restores configuration if the change fails. Ubuntu networkd continues managing the physical interface with DHCP. The package-owned network script, adapter configuration, Tailscale, time synchronization and application data were not edited.

This is a deliberate workaround for this stationary server. VMware's [tools configuration documentation](https://github.com/vmware/open-vm-tools/blob/master/open-vm-tools/tools.conf) describes the default power scripts. A full hypervisor suspend/resume cycle after applying the workaround has **not** been tested; do not report that acceptance case as passed. Do not suspend the server while using it for workloads; suspended VMs cannot serve requests.

Staged commands, after copying both Python files from the repository to `/srv/forge/workspaces/`:

```sh
python3 /srv/forge/workspaces/repair-bridge-addresses.py  # inspection only
sudo python3 /srv/forge/workspaces/protect-vmware-network.py
sudo python3 /srv/forge/workspaces/repair-bridge-addresses.py --apply
sudo /opt/forge/bin/verify
```

To deliberately restore the original default paired script behavior:

```sh
sudo vmware-toolbox-cmd script suspend enable
sudo vmware-toolbox-cmd script resume enable
sudo systemctl restart open-vm-tools
```

That rollback also restores the address-flushing behavior; inspect the current vendor script before choosing it. Fresh host reconstruction must include the protection step above before normal Fusion suspend/resume use; `rebuild-host.sh` does not yet invoke it automatically.

## Validation and evidence

After the second repair, all nine containers were running and `/opt/forge/bin/verify` passed the business-service checks, isolation, secret-mount boundaries, private database networking, resource budgets, provisioned dashboard and monitoring readiness. Host and Windows-forwarded HTTP checks returned 200 for storefront readiness, Grafana, Prometheus and Tempo, with zero active Prometheus alerts. No failed systemd units remained. The application was not rebuilt and its data volumes were retained. The saved five-attempt failed payment and two-attempt successful payment were readable with the expected outcomes.

A final scoped repair also restored the unused built-in `docker0` gateway for future Docker tooling. A disposable container from the already cached Grafana image, with no mounted credentials or host ports and a read-only root filesystem, fetched `http://example.com` over the default bridge, then was removed. This verifies default-bridge DNS/HTTP egress; it is not a TLS acceptance test.

Artifacts on the guest:

- `/srv/forge/artifacts/bridge-address-repair-20261021T024152Z.json`: first repair, before the later suspend.
- `/srv/forge/artifacts/bridge-address-repair-20261021T024938Z.json`: second repair.
- `/srv/forge/artifacts/bridge-address-repair-20261021T025227Z.json`: built-in bridge restoration; existing Forge addresses unchanged.
- `/srv/forge/artifacts/vmware-network-protection-20261021T024938053966Z.json`: paired-script configuration and protected prior-config backup location.
- `/srv/forge/artifacts/network-recovery-20261021.json`: final endpoint, IP, retained-order and alert observations.

The repair helper's `root_cause_established: false` means its address-restoration operation alone does not diagnose a cause; the later analysis and evidence above establish this incident's mechanism.

Reopen the browser forwards from Gateway with the existing `scripts\mac.cmd tunnel` and `scripts\mac.cmd monitor` commands. Storefront: `http://127.0.0.1:8081/`; Grafana: `http://127.0.0.1:3000/d/forge-runtime`. SSH uses `ssh forge-mac`, independent of LAN DHCP changes.

## Separate console issue

Ubuntu detects the VMware virtual USB keyboard and the console shell/getty are active. Resuming tty output did not resolve the reported keyboard problem. The user explicitly deferred this investigation to prioritize the project. No Fusion keyboard settings, macOS permissions or VM resources were changed. Remote SSH is working; console input remains unresolved.
