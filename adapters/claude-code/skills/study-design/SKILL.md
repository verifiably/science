---
name: study-design
description: Use when a numeric verdict must be certified or arbitrated, or the rigor of an analysis committed before its results are read — replicate / permutation / bootstrap / Monte-Carlo / downsampling count justification (over a round-number default), estimator certification, cost-gate certification, bias-vs-variance decomposition, sensitivity arbitration, or causal identification. Routes to the discipline leaves.
---

# Study design: inference-discipline router

A router carries no methodology; teaching content belongs in a leaf.

## Routing trigger

Load this router when a design commitment, certification or arbitration governs
how a result may be claimed, before interpretation and before loading any leaf.

## Scope boundary

Covers replicate-count justification, estimator and cost-gate certification,
sensitivity arbitration, causal identification and bias/variance reasoning. It
excludes model fitting (→ `../statistics/SKILL.md`), and it carries no guide to
writing or amending a pre-registration or to wording a result under a power
floor.

## Leaves

| Leaf | Load when | Do not load when |
|---|---|---|
| `replicate-count-justification.md` | choosing R/B/m from a pilot rule | count already externally fixed |
| `estimator-certification.md` | certifying a numeric fit against the E ≤ ρ·σ_null budget | no numeric verdict at stake |
| `cost-gate-certification.md` | a schedule / budget / feasibility gate decides affordability | no cost or schedule decision at stake |
| `sensitivity-arbitration.md` | applying a pre-committed sensitivity/veto table | no pre-committed table |
| `causal-identification.md` | certifying an adjustment set / identification | purely descriptive analysis |
| `bias-vs-variance-decomposition.md` | deciding whether more replicates vs bias correction is legitimate | no error-source ambiguity |

## Compose order

Leaves are independent; several may apply to one analysis. Apply the design and
pre-commitment guidance before data are seen, and the certification and
arbitration leaves at verdict time.

## Sources

`sources.yaml` holds the upstream works the leaves cite in their `sources`
frontmatter, with the licence notice of the one adapted under a licence.

## Success test

A rigor commitment or verdict routes to the correct leaf with no methodology
read from this router.
