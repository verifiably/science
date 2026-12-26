---
name: study-design
description: Use when writing or amending a pre-registration, sizing a test, interpreting a null result or power floor, guarding against leakage or batch effects, selecting the best of multiple candidates, justifying replicate counts, certifying estimators or costs, arbitrating sensitivities, separating bias from variance or checking causal identification.
---

# Study design: inference-discipline router

A router carries no methodology; teaching content belongs in a leaf.

## Routing trigger

Start here when choosing safeguards for a test or deciding what an
estimate supports. Give advice only. Read no data, write no records or
files and make no commits.

## Scope boundary

Use `../research-protocol/SKILL.md` for program rules and
`../research-handoffs/SKILL.md` for stage entry and permission.
Use `../statistics/SKILL.md` for model fitting.

## Leaves

| Leaf | Load when | Do not load when |
|---|---|---|
| `prereg-defensive-instrumentation.md` | locking inputs, checking batch structure, calibrating selection or guarding against leakage and suspicious results | exploration without a planned test |
| `prereg-amendment-vs-fresh.md` | changing a pre-registration or following up after results | no earlier commitment |
| `power-floor-acknowledgement.md` | sizing a test or interpreting a weak or null result | choosing only the number of computational replicates |
| `replicate-count-justification.md` | choosing R/B/m from a pilot rule | count already externally fixed |
| `estimator-certification.md` | certifying a numeric fit against the E ≤ ρ·σ_null budget | no numeric verdict at stake |
| `cost-gate-certification.md` | a schedule / budget / feasibility gate decides affordability | no cost or schedule decision at stake |
| `sensitivity-arbitration.md` | applying a pre-committed sensitivity/veto table | no pre-committed table |
| `causal-identification.md` | certifying an adjustment set / identification | purely descriptive analysis |
| `bias-vs-variance-decomposition.md` | deciding whether more replicates vs bias correction is legitimate | no error-source ambiguity |

## Compose order

Several guides may apply. Use the Explore basis to design and calibrate
checks before test access. At readout apply the rules fixed for that test.

## Sources

`sources.yaml` holds the upstream works the leaves cite in their `sources`
frontmatter, with the licence notice of the one adapted under a licence.

## Success test

A rigor commitment or verdict routes to the correct leaf with no methodology
read from this router.
