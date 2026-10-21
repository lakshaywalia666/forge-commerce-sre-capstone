# Runtime observability lab

This slice adds OpenTelemetry Go traces and metrics to the real commerce runtime. Grafana, Prometheus, Tempo and an OpenTelemetry Collector run on the dedicated Mac VM. The platform UI's simulated infrastructure is separate from these live measurements.

```mermaid
flowchart LR
  API[Commerce API] -->|Atomic order + W3C traceparent| DB[(PostgreSQL outbox)]
  DB --> Relay[Outbox relay]
  Relay -->|Traceparent in AMQP headers| Broker[RabbitMQ]
  Broker --> Worker[Payment worker]
  Worker --> Provider[Simulated provider transaction]
  API & Relay & Worker -->|OTLP HTTP, internal network| Collector[OTel Collector]
  Collector -->|Traces| Tempo[Tempo local storage]
  Collector -->|Prometheus endpoint| Prometheus
  Prometheus & Tempo --> Grafana
```

## Open the live dashboard

On Gateway, keep the monitor tunnel terminal open:

```powershell
.\scripts\mac.cmd monitor
# http://127.0.0.1:3000/d/forge-runtime
# http://127.0.0.1:9090/alerts
```

The storefront uses the separate `scripts\mac.cmd tunnel` on 8081. Grafana offers anonymous **Viewer** access over the SSH-forwarded loopback port; sign-up and the login form are disabled. An unrelated random administrator password is generated into a protected mounted file, outside source. Dashboard changes come from versioned provisioning. Collector ingestion has no host port. The monitoring containers cannot access the database network or Docker socket.

Dashboard panels show API request rate, histogram p50/p95 latency, status-specific response rates, 5xx ratio, pending payments, unprocessed/due-unpublished outbox work, oldest pending age, processing/publishing outcomes and telemetry/query freshness. Backlog metrics come from PostgreSQL through the relay's existing restricted role. They are **not** RabbitMQ ready/unacked depth. Health/readiness probes and static assets are excluded from the HTTP request SLI. An absent or failed measurement does not become a fabricated zero backlog. No traffic leaves error ratio/percentiles unknown.

## Follow one checkout

The API returns `X-Trace-ID`. Find it in a checkout response's headers, or inspect the structured `commerce request` log. Click **Trace viewer** on the dashboard, paste that ID in its **Trace ID** field and press Enter. The provisioned trace panel works with Viewer access; Grafana Explore requires broader permissions and is not enabled for this anonymous role. A newly traced checkout joins the API request, SQL reservation, relay publication, worker consumption/settlement and the simulated provider transaction. Retries persist the current W3C parent alongside their next outbox event, so the context does not depend on an in-memory relay/worker map. Older events with no context begin a new trace when published.

Only the fixed W3C `traceparent` is persisted/propagated; baggage and arbitrary request headers are excluded. Trace attributes and metric labels exclude order IDs, prices, request keys, credentials, payloads and raw paths/query strings. HTTP metric labels use bounded method/route/status values. Logs correlate by trace/span IDs and remain in Docker's bounded local log storage; a centralized Loki/log pipeline is a later exercise.

OpenTelemetry is enabled only when `FORGE_TELEMETRY_ENDPOINT` is configured. Export uses bounded asynchronous batches, short timeouts and no application-side export retry loop. Exporter failures are redacted and log-limited. Losing the collector must leave checkout/readiness and job settlement available. Telemetry is best effort and can be lost during outages. New roots sample every trace for this small lab; upstream W3C sampling decisions are respected. Production sampling, access control, TLS and collector persistence need separate decisions.

## Alerts and controlled incidents

Prometheus evaluates versioned rules every five seconds:

- Missing/stale service telemetry after the grace period, including disappeared series.
- A pending payment older than 15 seconds for ten seconds.
- Failed backlog SQL observation or an unavailable collector scrape.
- More than five percent API 5xx responses for 15 seconds over a one-minute window.

These are intentionally short **lab thresholds**, not a production SLO. Missing heartbeats indicate a problem in the process or telemetry path; they do not independently prove process death. A 4xx validation/conflict response is visible but does not count as a 5xx failure. Alerts appear in Prometheus/Grafana queries; Alertmanager routing and external notifications are not configured.

The recorded experiment uses only synthetic orders. It stops the worker, checks that backlog grows and the backlog/freshness rules fire, restarts the worker, and checks settlement, stock and alert recovery. It then traces all five exhausted-retry attempts, and stops the collector while proving a new checkout still settles. Cleanup restarts only the services this invocation stopped.

```sh
python3 /srv/forge/workspaces/observability/verify-runtime.py
k6 run --summary-export=/srv/forge/artifacts/observability-k6.json \
  /srv/forge/workspaces/observability/read-load.js
```

The read-only load profile uses ten virtual users for 30 seconds with a 100 ms think time. Its p95 under 500 ms and failure-rate under one percent gates are a scoped household-lab baseline, not maximum capacity. Prometheus histogram percentiles are bucket estimates; k6 measures the client-side HTTP duration distribution.

## Verified run on 2026-10-20

Running tag: `20261020t172157z-684e1b93347c`; ARM64 image: `sha256:3d8bf415d94e73c45941773ce1f8266eee80c4ed1b09273e8d99bb7b1e79b51b`. Application/test builds passed on ARM64 and AMD64. The full real PostgreSQL/RabbitMQ/process-crash suites passed on both before the final exporter-path patch. The patched build passed Go unit/vet checks, native ARM64 race checks, the live incidents below and independent Gateway restore through its real API. All 14 frontend tests and both type checks passed. The final application High/Critical gate passed: `/srv/forge/artifacts/trivy-telemetry-patched-app.json`.

Current evidence under `/srv/forge/artifacts`:

| Artifact | Verified result |
| --- | --- |
| `telemetry-upgrade-verified-20261020T171831Z.json` | Business data matched a separately restored pre-migration backup |
| `image-upgrade-20261020T172423Z.json` | Complete database fingerprint preserved by the exporter patch |
| `observability-acceptance-20261020T172627Z.json` | Two pending payments during worker stop; backlog/freshness alerts fired and cleared; all incident stock restored; checkout and settlement continued with collector stopped |
| `observability-trace-complete.json` | Trace `22c733dabb54b22f220e07fc2957e4cb`: 22 spans across API, relay and worker, including all five publications, consumptions, settlements and provider transactions |
| `observability-k6.json` / `.txt` | 2,890 catalogue requests, 96.17 requests/second, zero failures, 5,780 passing checks, median 2.28 ms and p95 5.98 ms; all gates passed |
| `observability-resources.jsonl` | Monitoring containers used approximately 419 MiB combined in one observation: Grafana 251, Tempo 85, Prometheus 41, collector 42 MiB |

The k6 client ran on Mac loopback; Gateway/Tailscale latency is outside this measurement. Its JSON threshold booleans indicate failure, so `false` means a gate did not fail. Resource figures are point observations, not peak demand or capacity. Root had about 6.2 GiB free; no global pruning or disk resize occurred. Detailed earlier native SQL acceptance remains in Mac `/home/lw/.cache/forge-lab/container-tests/run-hlVrVBho` and Gateway `/home/lw/.cache/forge-lab/telemetry-final-amd64-acceptance.txt`.

Live verification caught a temporary-mount YAML error and an exporter posting to `/` instead of the signal paths. Both were repaired forward while retaining authoritative data. The installer now checks resolved temporary mounts before stopping writers; the exporter regression test decodes actual protobuf trace/metric requests at their signal endpoints. The trace acceptance waits for the last asynchronous batch, not just service presence. The Viewer trace panel uses the frontend-supported TraceQL mode with a raw trace ID.

After the incidents, backup `20261020T172751Z_c60333` was copied to `C:\Users\hello\.cache\forge-lab\backups\mac-svr\20261020T172751Z_c60333` and independently restored with new credentials and a ready API on Gateway. All ten tables matched: seven orders/payments/ledger rows, twelve outbox/inbox rows and three migrations. Dump SHA-256: `581c9868797330cdf06eeadd3d2c309b4c12e1d6ed853a406881f35c30574499`; data fingerprint: `509ec8cd73bfd48c995772424fa7511b9635d7ed8d132abe5baca8cbff2e83d8`. WSL evidence `/home/lw/.cache/forge-lab/offhost-restore/check-Ty2QkbHP/verified.json` is also copied beside the Gateway dump and public acceptance reports.

The ARM64 application/test archive is `C:\Users\hello\.cache\forge-lab\forge-observability-arm64.tar.gz`, SHA-256 `eb1230f0cc8f7735a6ba23a05ce2ae643a7a0c5960a91e0810a1eb79d65e9096`. It excludes the separate AMD64 variant. Final operations/runbook source is identified by `container-builds/latest.json` in that cache; no live credentials, private keys or telemetry data enter source snapshots.

Browser verification used the actual forwarded services with anonymous Viewer access: the runtime graphs contain measured series and the trace panel displays three services and 22 spans. Gateway screenshots are `.cache/forge-lab/screenshots/forge-runtime-observability.png` and `forge-checkout-trace.png`. Final service/isolation verification passed, backlog was zero and no alerts remained active (`observability-final-verification.txt` and `observability-final-state.json`). The final source secret scan and shell checks passed, and the patched application SBOM is `sbom-telemetry-patched-app.json`.

## Deployment, resources and recovery

The root helper's first `enable-telemetry APP_IMAGE TEST_IMAGE STAGED_SOURCE` action verifies a backup, stops writers, applies additive migration 003, regrants the new insert column, and checks all existing business rows before resuming. Schema history changes and the newly empty trace column are the only intentionally excluded fields in that upgrade comparison. The authoritative database volume is retained. It installs public monitoring configuration plus isolated owned volumes and never mounts operational database credentials into monitoring services.

| Service | Memory ceiling | Storage |
| --- | --- | --- |
| Collector | 192 MiB | In-memory bounded buffering; no retained queue |
| Prometheus | 384 MiB | Named volume; 24-hour / 256 MB TSDB retention |
| Tempo | 512 MiB | Named volume; local WAL/blocks, six-hour block retention |
| Grafana | 768 MiB; Go soft limit 320 MiB | Named volume; provisioned dashboard/datasources |

Grafana receives one CPU; the other monitoring services receive 0.5 CPU each. All retain 128 PIDs, non-root execution, read-only root, dropped capabilities and restart policy. Logical retention is not a filesystem quota: WAL, active blocks, cleanup intervals and image/build caches can use extra disk. This is one VM and one failure domain. Monitor disk space and measure overhead; no HA or production capacity is implied. Business backup/restore remains separate from short-lived telemetry storage.

## Grafana memory incident — 21 October 2026

The kernel recorded a **memory-cgroup OOM kill** of Grafana at `2026-10-21T08:49:36Z`; Docker restarted that container once. Its original 384 MiB cap was too small for the observed process/mapped-file demand. The Mac still had approximately 9 GiB available, so adding VM RAM or disk was not the remedy. `State.OOMKilled` was false on the subsequently running container; the kernel journal and restart history established the earlier cause.

An initial 512 MiB / one-CPU candidate with `GOMEMLIMIT=320MiB` passed 84 real dashboard query results without an OOM/restart, but cgroup usage stayed near 512 MiB. Subsequent inspection showed 2,182 hard-limit charge/reclaim events, roughly 308 MiB anonymous memory and 189 MiB file-backed memory. The final configuration gives Grafana **768 MiB hard memory, one CPU and a 320 MiB Go soft limit**, retaining its existing data volume. Only Grafana is recreated; the other eight container IDs and all ten business-table fingerprints are checked unchanged.

Grafana's [installation guidance](https://grafana.com/docs/grafana/latest/setup-grafana/installation/) recommends at least 512 MB and one CPU; actual needs depend on workload. Go's [memory limit](https://go.dev/doc/gc-guide) is best effort and covers runtime-managed memory rather than every byte charged to a container. Leave measured headroom for other memory and do not treat a soft limit as an OOM guarantee.

The repeatable read-only smoke test is `experiments/observability/check-grafana-budget.py`. Run its staged copy on the Mac as the authorized Docker operator. It queries every provisioned PromQL target in six bounded batches over 30 minutes of history, verifies actual Go/cgroup limits, samples anonymous/file/peak memory and hard-limit/OOM counters, checks restart identity, and verifies the business API remains ready. Missing series can be valid; query errors are not accepted. It records a timestamped receipt under `/srv/forge/artifacts`. This is a short workload check, not a long-running soak or a certification of peak capacity.

Final 768 MiB candidate acceptance: **84 query results passed**, peak cgroup charge **678.7 MiB**, current charge about 677.4 MiB at the final sample, **zero hard-limit events, zero OOM kills and zero restarts** during this check. The live Go metric reported the selected 320 MiB soft limit. All other eight container IDs, the Grafana data volume and database fingerprint `509ec8cd73bfd48c995772424fa7511b9635d7ed8d132abe5baca8cbff2e83d8` were preserved. These measurements define this bounded lab result; they do not guarantee headroom for larger workloads.

Configuration receipt: `/srv/forge/artifacts/grafana-memory-20261021T092305Z.json`. Query/cgroup receipt: `/srv/forge/artifacts/grafana-memory-query-check-20261021T092545Z.json`. The initial 512 MiB comparison remains in `grafana-memory-query-check-20261021.json`. Copies are under Gateway `C:\Users\hello\.cache\forge-lab\host-automation`. Previous root-owned Compose files remain under `/var/backups/forge/observability/<rollout-id>`. No application image, database, mounted credential or public listener was changed.

Public configuration rollout uses the existing `/run/lock/forge-container-stack.lock`. Validate the combined base/monitoring Compose model before installation, preserve the prior root-owned file, and require the only resolved changes to be Grafana's reviewed budget fields. After selecting the root-owned public file, `docker compose ... up -d --no-deps --pull never --wait grafana` recreates that service alone. Do not use `container-stack up` for this targeted adjustment, change mounted credentials, reset a volume or restore an older database. Roll back the configuration/service selection if readiness fails.

## Image scan findings

The first application build exposed CVE-2026-78669 through the SDK's transitive `golang.org/x/net` 0.59.0. Explicitly upgraded to 0.60.0 and rebuilt; the final application passed the High/Critical gate. Go 1.27.3 is the pinned compiler. See the [upstream Go advisory discussion](https://github.com/golang/go/issues/81742) for the HTTP/2 issue.

The pinned upstream monitoring releases were also scanned. The collector had no High/Critical findings; Prometheus had eight High findings across its two binaries, Tempo four High findings, and Grafana 61 High findings across its packaged components. No Critical findings were reported in these four scans. These are scanner detections, with duplicate advisory/package entries across binaries possible; a reachability audit was not performed. Reports are `/srv/forge/artifacts/trivy-telemetry-{collector,prometheus,tempo,grafana}.json`. Upstream releases are not described as clean simply because they are current. Vendor updates or verified patched rebuilds remain a DevSecOps follow-up. This lab keeps them off public interfaces, without business credentials/Docker access; that containment does not remove their vulnerable code. Do not promote this profile to production without resolving or formally assessing those findings.

```sh
/opt/forge/bin/container-stack status
sudo /opt/forge/bin/verify
docker stats --no-stream
docker logs --tail 30 forge-runtime-collector-1
docker logs --tail 30 forge-runtime-tempo-1
```

The normal `up`, backup and resume paths retain the observability configuration. Rebuild configuration from `deploy/observability`, regenerate the dashboard with `scripts/build-observability-dashboard.py`, and keep synthetic database exports on Gateway. Do not reset database or telemetry volumes to resolve a configuration error. If collection fails, inspect collector logs, Prometheus targets and the actual business readiness separately.

Primary references: [OpenTelemetry Go exporters](https://opentelemetry.io/docs/languages/go/exporters/), [Collector configuration](https://opentelemetry.io/docs/collector/configuration/), [Tempo deployment modes](https://grafana.com/docs/tempo/latest/reference-tempo-architecture/deployment-modes/). Package and image versions are pinned in Go modules and Compose; image indexes support ARM64 and AMD64.

## Runtime verifier consistency

The evening HTTPS rollout found that the controller still asserted Grafana's former 384 MiB limit. Its independent predicate now requires exact current memory and CPU budgets for all four monitoring services. CI resolves Compose separately and rejects stale, oversized and wrong-CPU fixtures. Live verification passed without changing any container or data, followed by a fresh successful app promotion. [Private-access acceptance](PRIVATE-ACCESS.md#corrections-verified-during-rollout) records the initial check failure, app-only image rollback, repair and retry. Browser HTTPS is now private/local-CA; internal telemetry transport and the vendor-image findings above remain separate concerns.
