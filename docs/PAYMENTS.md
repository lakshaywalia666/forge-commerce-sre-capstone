# Durable fake-payment workflow

The current server is the [fresh rebuilt VM](RECOVERY-2026-10-20.md) at `100.64.68.77`, running this workflow with a new synthetic database. Its backup has also been restored and served by the real API on Gateway using newly generated credentials.

This slice adds asynchronous payment processing to **new** synthetic orders. No cards, customer details or real money are involved. Old reservations remain unchanged and return `payment: null`. The simulator is a separate database transaction in the worker, not an external payment gateway or an independently hosted payment service.

## What happens

```mermaid
flowchart LR
  Storefront -->|Checkout + stable retry key| API[Commerce API]
  API -->|One PostgreSQL transaction| Reservation[Order + stock reservation + payment + outbox]
  Reservation --> Relay[Outbox relay]
  Relay -->|Persistent message / mandatory route / publisher confirm| Queue[RabbitMQ quorum queue]
  Queue -->|Manual acknowledgement / prefetch 1| Worker[Payment worker]
  Worker -->|Stable payment ID / separate transaction| Ledger[Fake provider ledger]
  Worker -->|Atomic inbox + state + stock adjustment| DB[(PostgreSQL)]
  DB -->|Order + payment status queries| Storefront
```

Checkout never needs RabbitMQ to be available. It commits the order, request key, inventory deduction, payment row and first outbox event together. A failed cart rolls all of them back. The relay locks due events with `FOR UPDATE SKIP LOCKED`, publishes a persistent message and checks both routing returns and publisher confirmation before recording publication. Each retry generation has its own immutable event ID.

The worker validates the message against trusted database rows; the message cannot supply prices, quantities, outcomes or a different payment/order association. The fake provider uses the payment ID as its durable idempotency key. A separate settlement transaction locks the payment, records the consumed event in an inbox, updates payment/order state, and either schedules the next outbox event or releases failed stock in sorted product order. Only then is the broker delivery acknowledged.

| Practice choice | Result |
| --- | --- |
| Approve | Payment `succeeded`; order `confirmed`; stock stays reserved |
| Decline | Payment `declined`; order `payment_failed`; stock returned once |
| Temporary failure, then approve | One durable retry; second attempt succeeds |
| Fail until retries are exhausted | Five committed attempts; payment `failed`; stock returned once |

Retries use database scheduling with 1, 2, 4 and 8 second delays. The five-attempt bound counts committed processing outcomes. A process crash before recording an outcome can cause another provider invocation; the provider's stable key is what protects its successful effect. The ledger's `requests` count records simulated provider executions, not TCP deliveries or every duplicate lookup.

New input field `fake_payment` accepts `approve`, `decline`, `retry_once` or `always_fail`. Omitted and explicit `approve` normalize to the same request fingerprint, preserving existing retry identities. Changing the scenario under a successful checkout key returns conflict. The storefront saves the selected scenario with the exact retry key/cart, locks it during uncertainty and restores it after reload.

`POST /api/v1/orders` returns/replays the original **reservation receipt** with `status: reserved`. That immutable response remains valid after settlement. `GET /api/v1/orders/{id}` returns the current order state. `GET /api/v1/orders/{id}/payment` returns the current payment or null for an older reservation, plus `simulated: true`. Clients should use GET for current state. The storefront polls pending payments and clearly labels the simulation.

## Failure windows and guarantees

| Failure | Durable evidence and recovery |
| --- | --- |
| Broker unavailable at checkout | Order and outbox commit; relay reconnects and publishes later |
| Relay exits after confirmation, before recording publication | Same event may be published again; inbox prevents a second settlement |
| Worker exits after fake-provider commit, before settlement | Redelivery reuses the ledger's payment key; no second successful charge |
| Worker exits after settlement, before acknowledgement | Redelivery finds the committed inbox entry and acknowledges without changing stock/state |
| Worker stopped / broker restarted | Durable queue retains its backlog; worker reconnects and catches up |
| Temporary provider failure | Current inbox outcome and scheduled retry commit together; no in-memory timer is required for durability |
| Invalid/forged message | Rejected to a durable dead-letter queue; never used to calculate a charge |
| Broker loses queued data | Relay sweeps pending, unprocessed events whose last publication is over 30 seconds old |

Delivery is **at least once**. Idempotent database transitions and the fake provider's unique key produce one effective successful charge/release in the tested cases; this is not an exactly-once network guarantee. A real external provider would need equivalent idempotency/query/reconciliation semantics before this design could protect real money.

RabbitMQ 4.4.0 is pinned by a multi-platform digest. The single-node quorum queue has one replica: it is durable across the tested process restart, not highly available or independent of the Mac disk. Main-queue messages are capped at 16 MiB with `reject-publish`; publication failure leaves the outbox pending. Delivery limit is 20 with at-least-once dead-letter transfer. Valid tasks that reach that limit are still eligible for database republishing while pending; quarantined copies remain for diagnosis. The dead-letter queue has no automatic purge/retention yet, so inspect its growth. Do not blindly replay unknown bodies.

## Credentials, network and resource use

The API receives only `forge_app` database access. It can insert the allowed reservation/payment/event columns, read current payment state, and cannot settle a payment or mark publication. Relay and worker use the separate `forge_jobs` database role, without schema, product-price, migration-metadata or cluster administration permissions. They currently share that database role; the broker gives them separate users with publish-only and consume-only permissions respectively. Neither receives owner credentials or Docker's socket.

Broker users, vhost, exchanges, queues and bindings are imported from a private definitions file. Passwords are generated locally, definitions contain salted password hashes, and AMQP URLs are mounted separately into the appropriate process. Bootstrap creates no guest user. Definitions/URLs are operational secrets outside source; hashes also need protection. There is no management web interface or broker host port.

| Service | Memory ceiling / CPU budget |
| --- | --- |
| API | 256 MiB / 1.5 CPUs |
| PostgreSQL | 512 MiB / 1 CPU |
| RabbitMQ | 768 MiB / 1 CPU; two Erlang schedulers, 256 MiB memory watermark |
| Relay | 128 MiB / 0.5 CPU |
| Worker | 128 MiB / 0.5 CPU |

These are initial limits, not load-tested capacity. All application processes run non-root, read-only with dropped capabilities. RabbitMQ retains only capabilities required for its initialization and has explicit writable volume/tmpfs paths. API is the only published service, on Mac loopback. Broker, database and job processes use the internal backend. Internal AMQP/PostgreSQL traffic is currently unencrypted on this dedicated host network; mTLS/workload identity remain later exercises.

Job container health checks test database/schema and broker connectivity, not processing progress. API readiness depends on PostgreSQL only, allowing reservations during a broker outage. An unhealthy Docker status alone does not restart a process. Current [observability](OBSERVABILITY.md) adds durable backlog age, processing-outcome counters and freshness alerts. Those process counters reset on restart; durable lifetime business totals are a separate query/reporting concern.

## Run and inspect

Use the Mac-hosted storefront through the existing SSH tunnel:

```powershell
.\scripts\mac.cmd tunnel
# http://127.0.0.1:8081
```

Select a practice outcome in the cart, reserve a kit and watch the payment panel. A decline/failure leaves the reservation receipt available and returns the stock; a new practice order needs a new key.

On the Mac:

```sh
/opt/forge/bin/container-stack status
sudo /opt/forge/bin/verify
docker logs --tail 40 forge-runtime-relay-1
docker logs --tail 40 forge-runtime-worker-1
docker exec forge-runtime-broker-1 rabbitmqctl -q list_queues -p forge name type messages_ready messages_unacknowledged consumers
docker stats --no-stream
sudo /opt/forge/bin/backup-restore
```

The backup helper now pauses API, relay and worker together, dumps PostgreSQL, resumes processing, restores a temporary database and compares all ten business/migration/job tables. It includes the provider ledger, inbox and scheduled outbox. PostgreSQL can republish pending work after a broker rebuild. This does not archive quarantined unknown message bodies or prove host/credential recovery. Same-host backup, unscheduled retention and independent-backup limitations still apply.

Gateway's older native development launcher starts API/database only. New orders there will stay pending unless a job runtime is started; it is not the complete asynchronous profile. The Mac Compose profile is the current complete runtime. Gateway's private acceptance workflow below runs all components without relying on Docker Desktop host-port forwarding.

## Repeat the isolated acceptance

After loading the matching multi-platform application and test images on a Docker host:

```sh
bash scripts/test-container-native.sh forge-commerce:<source-tag> forge-commerce-tests:<source-tag>
```

Every invocation creates unique private containers, network and disposable database/broker volumes. The database suite creates its own uniquely named database inside that fresh cluster. It runs the existing stock/retry/migration cases plus payment atomicity, role boundaries, concurrent duplicate handling, decline/refund, retry scheduling/exhaustion and message validation.

The compiled test executable launches real child processes that exit at the three failure windows above. It tests mandatory unroutable publication and retains one rejected poison message in the DLQ. Dead-letter transfer is asynchronous; the harness waits for the queue result instead of treating a successful reject call as proof of completed transfer.

The runtime portion starts the actual API, relay and worker binaries, stops the broker while submitting an order, recovers it, stops the worker while the relay publishes, restarts the broker with that backlog, resumes the worker and runs timed retry outcomes. It verifies current order/payment states and final inventory. Public evidence stays under `~/.cache/forge-lab/container-tests/run-*/`; only newly generated resources/credentials are removed. No faults are injected into the primary profile by this acceptance command.

## Upgrade and remaining work

The first payment upgrade uses the root helper's `enable-payments APP_IMAGE TEST_IMAGE STAGED_COMPOSE` action after the isolated tests and scan gates pass. Install the matching root-owned `broker_config.py` beside the helper first. It verifies a pre-upgrade restore, pauses the API, creates paired credentials/owned broker volume, selects immutable local image IDs, applies migration 002, compares all pre-existing business rows and starts the new services. No old reservation is backfilled. Migration is forward-only; failures require repair of the current authoritative container database rather than a fallback to stale native data. The action refuses a second initialization or an orphaned broker volume.

Live traces, metrics, dashboards, lab alerts and a measured read-only load profile are documented in [OBSERVABILITY.md](OBSERVABILITY.md). This payment slice still does not provide refunds from a real gateway, cancellation/stock expiry, independent provider hosting, a multi-broker cluster, CI publication/signatures, authentication or Kubernetes. The independent synthetic database restore is recorded in the recovery runbook; full host/PITR recovery remains separate.

Primary references: [RabbitMQ confirms and acknowledgements](https://www.rabbitmq.com/docs/confirms), [quorum queues and dead lettering](https://www.rabbitmq.com/docs/quorum-queues), [private definition import](https://www.rabbitmq.com/docs/definitions), [RabbitMQ Go client](https://pkg.go.dev/github.com/rabbitmq/amqp091-go).
