# Product review

Historical reference: commercial discovery was deferred by the user on 2026-10-19. The active project is defined in [LEARNING-CAPSTONE.md](LEARNING-CAPSTONE.md). Do not resume product validation or outreach unless requested.

Reviewed: 2026-10-19.

Status: research and proposed direction. No customer interviews, commercial pilots, or competitor feature trials have been performed. Recommendations below are engineering judgments, not established market findings.

## Objectives carried forward

1. Build a difficult, substantial local infrastructure project rather than a collection of disconnected tutorials.
2. Learn to build, secure, operate, diagnose, and recover real systems.
3. Produce something potentially useful to cloud and on-premises organizations.
4. Support a possible commercial product after validating demand.
5. Keep the persistent lab affordable on the existing machines.

## What the research establishes

| Area | Existing approach | Consequence |
| --- | --- | --- |
| Kubernetes cost allocation | OpenCost measures and allocates infrastructure/container costs. | Another cost dashboard alone is insufficient differentiation. |
| Resource recommendations | Goldilocks uses VPA recommendation mode to suggest Kubernetes resource settings. | Basic CPU/memory recommendations are already available. |
| Cloud rightsizing | AWS Compute Optimizer analyzes supported AWS resources and utilization. | Provider-specific rightsizing is an established category. |
| Recovery verification | Veeam SureBackup tests backups using isolated environments. | Backup verification must not be presented as a new category with no existing solutions. |
| Incident/change correlation | Harness AI SRE advertises correlation across deployments, flags, configuration, and telemetry. | Generic AI incident diagnosis already has commercial competitors. |
| Safer configuration rollout | Cloudflare described its 2025 incidents and published a May 2026 account of configuration-health mediation and other completed resilience work. | An incident demonstrates pain, not an absence of solutions or continued vulnerability. |

There is no defensible basis here for claiming that any proposed product has zero competitors worldwide. Internal tools, consulting workflows, and combinations of existing products also count as solutions.

## Product candidates

These are possible directions, not products to build simultaneously.

| Candidate | Buyer/problem hypothesis | First useful workflow | Main uncertainty |
| --- | --- | --- | --- |
| Original Forge deployment platform | Small engineering teams want reliable deployments and recovery on their own servers. | Enroll server -> deploy image -> HTTPS -> restore a database backup. | Crowded category and migration/integration burden. |
| Resource efficiency advisor | Platform teams want better capacity use with acceptable performance risk. | Read metrics -> explain a recommendation -> export a reviewable patch. | Existing recommendations may already be sufficient. |
| Resource-change rehearsal | Teams hesitate to approve resource changes because workload peaks, dependencies, and failures are not represented by a utilization chart. | Compare baseline and candidate under specified scenarios -> publish results -> export a change. | Whether existing performance-testing/optimization tools leave an important affordable, self-hosted workflow gap. |
| Application recovery rehearsal | Teams need evidence that an application, its data, configuration, and identities recover together. | Restore an isolated application -> run business checks -> report RTO/RPO and failures. | Recovery-verification incumbents and customer-specific integrations. |
| Disconnected fleet updates | Operators need authenticated, recoverable updates across sites with limited connectivity. | Import a signed bundle -> staged update -> report state -> recover after interruption. | Existing fleet/update platforms may meet the target buyer's needs. |

## Recommended hypothesis to validate

Working label: **Forge Preflight**, a resource-change rehearsal product.

Proposed promise:

> Before reducing infrastructure allocations, rehearse the candidate change against agreed traffic and failure scenarios, compare performance and correctness with a baseline, and export an auditable result.

This is a proposed focus within the broader Forge project. It is not a claim that competitors lack the capability or that demand has been validated.

### Proposed initial buyer

A platform/SRE team already running Kubernetes with Prometheus and an existing CI/GitOps process. Begin with a few cooperating teams; large-enterprise adoption requires a track record, compatibility, security review, and support capabilities.

### Initial scope

1. Kubernetes resource requests/limits for explicitly selected stateless services.
2. Read-only discovery and existing Prometheus metric ingestion.
3. User-supplied latency, error-rate, throughput, and correctness objectives.
4. Explainable candidate recommendations with headroom and data-quality checks.
5. Baseline and candidate runs in a separate, isolated test namespace or cluster.
6. Repeatable peak, burst, sustained-load, and selected replica-failure scenarios.
7. Report comparison, configuration hashes, software versions, workload definitions, observation windows, and failed checks.
8. Export a Git patch and report; no production write access required for the first usable release.

Do not silently generate production load or clone production secrets/data. The lab uses synthetic traffic and synthetic state. Customer use requires an explicit test-data and credential model.

### Subsequent scope

- CI gate and GitOps integrations.
- Approval-controlled canary application and rollback where technically supported.
- Workload-specific policies and maintenance windows.
- Multi-cluster reports and team cost allocation.
- Docker/Linux adapters after the Kubernetes workflow proves useful.
- Cloud billing connectors; customer-supplied prices for private infrastructure.
- Optional recovery rehearsal as a separately validated extension.

## Measures that must remain distinct

- **Resource reservation released:** lower requested CPU or memory available to the scheduler.
- **Actual consumption reduced:** measured work uses fewer resources under comparable load.
- **Capacity gained:** additional workload can run while meeting objectives and retaining failure headroom.
- **Potential cost avoidance:** a documented estimate under an explicit pricing/capacity model.
- **Realized bill reduction:** billing evidence that expenditure actually decreased, adjusted for workload and other changes.

Reducing a Kubernetes request does not necessarily reduce consumption or a bill. Improving use of an existing laptop does not prove electricity savings. ARM and x86 CPU allocations are not interchangeable units of application performance.

## Hard engineering questions

- How much history and peak coverage are enough to produce a recommendation?
- What happens when metrics are stale, sparse, or missing?
- How do CPU throttling, memory pressure, garbage collection, and queues affect tail latency?
- How do test topology and dependencies differ from production?
- How are cache warmup, repeated runs, and noisy neighbors controlled?
- How are incomplete experiments classified without reporting false success?
- How are duplicate jobs, worker crashes, and stale controllers handled?
- Which controller owns resource settings when GitOps, HPA, VPA, and our product coexist?
- How are analysis and load-generation overhead measured?
- When does an old report become invalid after a code/configuration/dependency change?

Historical tests cannot guarantee behavior under all future loads or faults. Reports must state the tested envelope and known omissions.

## Cloud and disconnected requirements

Cloud, on-premises, and air-gapped environments are different deployment conditions; the first prototype need not claim certification for all three.

- Core analysis runs inside the customer's network.
- No mandatory public SaaS connection or external AI API.
- Customer-controlled retention and optional telemetry only.
- Configurable private registries, proxies, and private certificate authorities.
- Signed installation/update bundles with manifests and checksums for a later air-gapped edition.
- Documented offline verification and vulnerability-feed freshness.
- Local identity integration, scoped access, audit export, and backup/restore of the product itself.
- Optional cloud pricing adapters rather than cloud credentials as a core dependency.

## Discovery gates before a commercial claim

1. Talk to 5-10 platform/SRE teams, including cloud and on-premises operators; seek concrete recent resource changes that were deferred or caused trouble.
2. Identify the owner, frequency, existing tools, engineer-hours, impact, and budget for that workflow.
3. Ask for a sanitized example and reproduce the workflow using existing tools.
4. Test the candidate against Goldilocks/VPA, OpenCost, and relevant commercial evaluation environments or documentation. Missing public documentation does not establish a missing feature.
5. Build one prototype that yields a trustworthy result, including an honest inconclusive outcome when data is insufficient.
6. Seek a cooperating pilot with explicit success criteria and willingness to pay for the proposed benefit.
7. Narrow or replace the hypothesis if existing tools solve the problem adequately or nobody owns a budget for it.

Do not send outreach messages or access customer environments without direct user authorization. These are discovery steps, not outreach already performed.

## First local experiment if this direction is chosen

Deploy a synthetic stateless API on K3s. Capture a baseline at several declared request rates. Test CPU/memory candidates with repeated k6 runs, then introduce a controlled replica failure where the topology supports it. Verify output correctness and measure latency, errors, throughput, throttling, restarts, and resource use. Produce a comparison report and export a configuration patch.

Acceptance is a reproducible pass, fail, or inconclusive result with evidence. No particular savings percentage is promised. Multi-host failure claims wait until the physical layout is verified.

## Sources reviewed

- [OpenCost overview](https://opencost.io/docs/)
- [Goldilocks documentation](https://goldilocks.docs.fairwinds.com/)
- [AWS Compute Optimizer overview](https://docs.aws.amazon.com/compute-optimizer/latest/ug/what-is-compute-optimizer.html)
- [AWS rightsizing preferences](https://docs.aws.amazon.com/compute-optimizer/latest/ug/rightsizing-preferences.html)
- [Kubernetes vertical pod autoscaling](https://kubernetes.io/docs/concepts/workloads/autoscaling/vertical-pod-autoscale/)
- [Veeam SureBackup](https://helpcenter.veeam.com/docs/vbr/userguide/surebackup_recovery_verification.html?ver=13)
- [Harness AI SRE product description](https://www.harness.io/products/ai-sre)
- [Cloudflare November 18, 2025 incident](https://blog.cloudflare.com/18-november-2025-outage/)
- [Cloudflare May 1, 2026 resilience follow-up](https://blog.cloudflare.com/code-orange-fail-small-complete/)
- [CNCF annual survey, published January 20, 2026](https://www.cncf.io/reports/the-cncf-annual-cloud-native-survey/)

Vendor documentation establishes advertised capabilities, not independently verified effectiveness. Broad industry surveys do not establish demand for our particular product.
