# Guest reboot: private monitoring endpoint drift

On 22 October the Mac-hosted Ubuntu VM moved to the office and was rebooted over
Tailscale at the user's request. SSH returned with a new guest boot ID. All nine
primary containers returned and both synthetic databases retained their canonical
ten-table fingerprints. Kubernetes recovered its workloads, but Grafana's
Kubernetes data source returned HTTP 502.

The LAN lease changed from `192.168.1.27` to `192.168.1.106`. Access continued over
Tailscale `100.64.68.77`; the office LAN address was never a connection target.

## Cause and evidence

Docker reassigned addresses on the existing internal `forge-runtime_telemetry`
bridge. The bridge identity was unchanged, but the stored endpoints were stale:

| Peer | Stored before reboot | Observed after first reboot |
| --- | --- | --- |
| Grafana | 172.20.0.6 | 172.20.0.4 |
| Tempo | 172.20.0.8 | 172.20.0.7 |
| K3d monitoring endpoint | 172.20.0.9 | 172.20.0.3 |

Grafana still queried the old node address. The monitoring chart's exact `/32`
rules still named the old Grafana and Tempo addresses, and the collector still
exported to the old Tempo endpoint. Kubernetes pod readiness alone could not
prove this cross-runtime path worked. The earlier node-only restart exercise had
not restarted Docker's other network peers and therefore did not cover this case.

Private evidence is in `~/.cache/forge-lab/kubernetes/office-reboot-before.json`
and `office-reboot-first-observation.json`. Initial recovery used the existing
reviewed monitoring reconciler and published local Git commit
`e1e67204fc3420206fa5340e3e61dc5bf0c60a16`. No application image was promoted.

## Automatic recovery

`deploy/kubernetes/monitoring/recover.py` discovers the verified containers on
the existing owned internal bridge. It rejects foreign peers, an unexpected node,
or a replacement network identity. Under the cluster's existing exclusive lock,
it changes only `grafanaIP`, `tempoIP` and `apiNodeIP` in the already published
monitoring values. It preserves image pins, templates, workload revision,
telemetry enablement and credentials. Dirty GitOps worktrees require operator
review. The read-only Git server receives objects before refs; both Argo
applications must converge to the published commit.

The script updates only the owned, nondefault Grafana Kubernetes data source's
URL, retaining its other settings. It then requires three fresh scrape targets
and all three service heartbeat groups before saving the topology checkpoint.
A failed run leaves the old checkpoint for a retry; the system journal retains
the failure. It does not treat missing telemetry as a healthy system.

The root installer copies a content-hashed source inventory into
`/opt/forge/kubernetes-topology/<sha256>` and selects it with an atomic `current`
link. The service runs as `lw`, with Docker access, a read-only system/home,
write access to the dedicated Kubernetes cache, a private temporary directory,
512 MiB memory ceiling and one CPU quota. Docker access remains root-equivalent;
this is the trusted lab operator, not a separate security principal.

`forge-kubernetes-topology.timer` runs after boot and repeats 60 seconds after
completion, with a small scheduling delay. It skips a busy profile lock. Missing
prerequisites fail visibly and are retried by the timer. It does not install new
images, bootstrap a cluster, select a release, scan new software or migrate data.
The existing profile and pinned utility images must already be available.

## Reproduce and inspect

From the prepared server source tree:

```sh
python3 deploy/kubernetes/profile.py check
sudo.ws python3 deploy/kubernetes/monitoring/install-recovery.py
systemctl is-enabled forge-kubernetes-topology.timer
systemctl list-timers forge-kubernetes-topology.timer
journalctl -u forge-kubernetes-topology.service -b --no-pager
```

For a separately authorized planned reboot, save a fresh checkpoint, perform the
reboot, reconnect through `forge-mac`, and verify:

```sh
python3 experiments/kubernetes/reboot-monitoring.py prepare
sudo.ws reboot
# After reconnecting and the recovery service completing:
python3 experiments/kubernetes/reboot-monitoring.py verify
```

Verification checks a changed guest boot ID, the same primary container IDs,
unchanged fingerprints for both databases, all four PVC identities, 15 Ready
pods, Healthy/Synced GitOps, fresh scrapes, four pod-specific telemetry instances
and working primary/Kubernetes HTTP endpoints. Restart counts may change during
boot without invalidating container identity. A planned reboot on the same
disk does not prove host-loss recovery, sudden-power-loss behavior or HA.

To pause automatic topology writes for a reviewed maintenance operation:

```sh
sudo.ws systemctl stop forge-kubernetes-topology.timer
sudo.ws systemctl start forge-kubernetes-topology.timer
```

The install is a versioned infrastructure change, separate from application
promotion. Future recovery-code changes require rerunning the installer; changing
the operator's source checkout does not silently replace installed code.

## Verified result

The second guest reboot changed Grafana from `172.20.0.4` to `172.20.0.6` and
the node endpoint from `172.20.0.3` to `172.20.0.4`. The timer automatically
published `b445e63bfa49f790b631ce04819690776db88bdc`, whose only file change was
the monitoring address value. The service completed at `06:08:46 UTC`, with
20.309 seconds observed execution and about 195.3 MiB peak memory. This measures
one service run after startup, not total reboot downtime or an RTO guarantee.

Post-reboot acceptance passed with all 15 pods, four PVC identities, both
database fingerprints and all nine primary container identities preserved.
The scoped reader still cannot access secrets, execute commands, write objects
or read unrelated namespace pods; a non-Grafana Docker peer remained unable to
query Kubernetes Prometheus. Gateway's trusted HTTPS requests to the storefront
readiness endpoint and Grafana health both returned 200.

[Recorded evidence](evidence/guest-reboot-2026-10-22.json) identifies the tested
installed source version and final follow-up version. The latter retains the
last-change receipt and sets timer accuracy explicitly; its installation and
service rerun passed. The accepted application remains `62fd489` in both
profiles. Signed-image admission and progressive delivery remain separate work.

Implementation `b91e1bcaa1203061cbbc4788a6259e8708128c87` passed full CI run
`20261022T061146Z-c054985d`: 35 recorded checks, both native architectures,
topology publication/dirty-worktree/foreign-owner rejection controls, image and
dependency scans, SBOMs, signatures and artifact-rejection acceptance. All 47
installed source files were compared byte-for-byte with that Git commit's blobs.
The CI candidate was not promoted over either running application profile.

## References

[Docker service discovery and dynamic container addresses](https://docs.docker.com/compose/how-tos/networking/),
[systemd monotonic timers and scheduling accuracy](https://www.freedesktop.org/software/systemd/man/latest/systemd.timer.html).
