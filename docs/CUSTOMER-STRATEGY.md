# Customer targeting and commercial validation

Historical reference: selling and customer discovery were deferred by the user on 2026-10-19. Follow [LEARNING-CAPSTONE.md](LEARNING-CAPSTONE.md) for current work; the steps below are inactive.

Date: 2026-10-19.

Status: proposed strategy. The user has no customer contacts yet. No outreach, interviews, customer access, pricing validation, or sales have taken place.

## Recommendation

Choose one customer group and one recurring operational decision. Keep Forge Preflight as the current hypothesis: evidence for a proposed resource change under defined performance and failure scenarios. Do not treat the hypothesis as a validated business or expand into several independent products yet.

The first buyer hypothesis is a small or midsize SaaS engineering organization that already runs Kubernetes and Prometheus, has an engineer responsible for reliability/capacity, and can run a separate test environment. The buyer should have a recent concrete resource-change problem and enough infrastructure or engineering cost for solving it to matter. Employee count alone is not a qualification.

## Segment comparison

The judgments below are hypotheses about fit, not results of customer research.

| Segment | Problem to investigate | Adoption requirement | Recommendation |
| --- | --- | --- | --- |
| SaaS teams already operating Kubernetes | Resource changes are delayed, manually tested, or cause performance regressions. | Existing metrics, reproducible workload, isolated testing, an owner for the decision. | First segment to investigate for Preflight. |
| IT service providers / MSPs | Repeated capacity or recovery checks across customer environments take substantial effort. | Customer authorization, environment separation, reports and repeatable integrations. | A potential second segment if interviews reveal the same repeatable workflow. |
| Large enterprises | Change evidence, governance, private operation, support and audit requirements. | Security evaluation, identity integration, compatibility, support, references, and procurement. | Design for compatibility; establish value with smaller pilots before positioning as enterprise-ready. |
| Disconnected on-premises operators | Changes must be evaluated without exporting telemetry or requiring public services. | Local installation, private CA/registry support, offline updates and internal identity. | A possible specialization after confirming demand and finding cooperating operators. |
| Nontechnical local businesses | Business-specific operational problems, often unrelated to Kubernetes. | Direct discovery of their actual workflow and a different product hypothesis. | Do not assume an infrastructure product is a fit. A warm opportunity here could justify a separate comparison. |

## Buyer, user, and value

- Daily user: platform engineer, SRE, or DevOps engineer.
- Budget-owner hypothesis: head of engineering, platform lead, or CTO, depending on the organization.
- Trigger: a planned capacity reduction, repeated performance regressions, a scaling event, or substantial manual testing work.
- Proposed deliverable: a configuration patch and a baseline-versus-candidate evidence report with tested conditions, limitations, and a pass/fail/inconclusive result.
- Value measures: engineer time spent, changes safely approved, regressions detected before rollout, usable capacity gained, and realized cost changes where independently measurable.

Avoid claims of guaranteed savings, perfect reliability, or zero competitors. A smaller resource request is not automatically an infrastructure bill reduction.

## Evaluation experience for someone who does not know us

1. Run a public, synthetic example with reproducible instructions and declared hardware requirements.
2. Inspect the report and compare it with the underlying measurements.
3. Run the software inside their own test environment using narrowly scoped, read-only discovery/metrics access.
4. Supply explicit test credentials only for the isolated rehearsal environment.
5. Export results without giving us production-control privileges or uploading raw application data to a public service.

Read-only access still needs tenant authorization and a documented data-handling model. Load generation and experiment execution require separate permission and resource scopes.

## Discovery without existing contacts

Prepare a short demo, an example report, a public problem statement, and a concise interview guide. Find relevant public engineering discussions and participate in communities under their rules. Ask about recent work rather than asking whether someone likes the idea. Do not contact people or post messages automatically; direct user authorization is required for sending.

Questions for a prospective user:

1. What was your last resource reduction or capacity-planning change?
2. What evidence did you require before applying it, and who approved it?
3. How long did that take? What went wrong or remained uncertain?
4. Which existing tools and scripts did you use, and why were they insufficient?
5. Could the workflow be reproduced with synthetic or sanitized inputs in a separate environment?
6. Who owns a budget for improving this process, and what result would justify a paid pilot?

## Proposed decision gates

These are working evaluation criteria, not proof of market demand:

- Conduct approximately 10 substantive conversations with qualified teams.
- Look for at least 3 independent teams describing substantially the same recent, recurring problem with an identifiable owner.
- Compare existing tools against that exact workflow; assess adoption effort as well as feature lists.
- Seek 2 cooperating pilot teams with explicit success criteria.
- Seek a paid pilot or concrete procurement step before investing in extensive billing, enterprise customization, or an autonomous production controller.
- If evidence is weak, change the problem/customer hypothesis using what was learned. Do not keep adding features to compensate for a missing buyer.

## Commercial sequence

First hypothesis: a narrowly scoped paid assessment or pilot for a declared set of services. If the workflow repeats, package it into self-hosted software with support and an appropriate subscription/license model. Determine a pricing unit only after understanding customer value, deployment footprint, support costs, and willingness to pay.

Major-company adoption is a later goal, not an initial claim. Preserve auditability, scoped identity, data residency, API compatibility, backups, and upgrade integrity in the design so later expansion is feasible.

## Research context

- The [State of FinOps 2026](https://data.finops.org/) reports that workload optimization remains important while practitioners also face governance, forecasting, scope expansion, and diminishing returns from easy optimizations. This supports researching the area, not our exact product or demand.
- [Coolify](https://coolify.io/pricing) offers a free self-hosted deployment platform. This is an existing alternative relevant to the original broad Forge proposition; its existence does not establish that a focused product cannot succeed.
- [Veeam's 2026 resilience report](https://www.veeam.com/data-trust-resilience-report.html) discusses a gap between recovery confidence and outcomes. It is vendor-sponsored research and does not establish unmet demand for our proposed recovery extension.
