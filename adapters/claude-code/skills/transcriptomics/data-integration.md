---
name: transcriptomics-data-integration
description: Use when combining transcriptomic cohorts or platforms, planning a meta-analysis, or assessing whether batch effects could explain a biological contrast.
---

# Transcriptomic data integration

Which samples let you compare the biological groups under the same technical
conditions? Answer this before choosing batch correction, designing per-cohort
preprocessing or freezing the analysis. A single series can contain several
submissions or batches.

## Cross-tabulate the contrast first

1. Define the effect, its direction, the eligible population and the independent
   unit. Link samples to donors and visits. Check for reused participants or
   duplicate deposits across studies before treating estimates as independent.
2. **Cross-tabulate the contrast against every available technical axis.**
   Count independent donors at each contrast level by study, submission ID,
   `submission_date`, `platform_id`, `center`, preparation batch, sequencing run
   and capture channel. Show missing values and sample counts separately.
   For paired contrasts also count complete pairs. For continuous predictors
   show the range and overlap within each stratum.
3. Compare library depth and numbers of cells and samples across these groups.
   Show distributions or predefined bins so a later, deeper submission is
   visible. Record which metadata are unavailable and how this limits the check.
4. Inspect joint strata as well as marginal tables. Check the proposed design
   matrix for rank deficiencies. If the contrast is collinear with the
   technical variables, the design cannot estimate a separate biological effect.
   Repeat after exclusions and filtering. A filter can remove the last controls
   that made a comparison possible.

### Example with independent donors

| Design | Submission | Cases | Controls | Within-submission comparison |
|---|---|---:|---:|---|
| Complete confounding | A | 12 | 0 | None |
| Complete confounding | B | 0 | 18 | None |
| Partial overlap | A | 12 | 6 | Cases against six controls |
| Partial overlap | B | 0 | 12 | None |

**Complete confounding.** Halt the biological comparison. Submission predicts
case status perfectly. ComBat, a study term, a random effect or latent factors
cannot distinguish the two effects from these data. Seek overlapping samples
or restrict the report to descriptive differences.

**Partial overlap.** Only A supports a direct contrast. Decide up front whether
to restrict to A or fit a common effect with a study fixed effect, checking
the assumptions and precision. Show the A-only estimate as a sensitivity
check for the pooled fit. B supplies no within-study effect for meta-analysis.
If the remaining donors cannot support the target comparison, stop or narrow
the question explicitly.

A reproducible signature, a plausible gene list or stable overlap in
leave-one-dataset-out analyses can all survive a technical confound. None
replaces the table (design check `fb-2026-07-18-008`).

## Choose the integration strategy

First align the outcome, contrast coding, covariates, feature identifiers and
gene-model releases. Log ambiguous mappings and losses from the common feature
set. Check that the tissue and cell population represent the same target.
A cell-type-specific pseudobulk effect and a whole-tissue effect can differ
because the tissue mixture changed.

| Strategy | When it fits | What to check |
|---|---|---|
| Stratify by study, then meta-analyse within-study contrasts | Platforms or normalisations differ, but studies can estimate the same contrast | Fit each study on its appropriate scale. Combine comparable effects and standard errors, report heterogeneity and show each study's contribution. |
| Pool after common-reference normalisation | A common reference or within-study rank, percentile or standardised score answers the question | Specify the reference population and retain study in the design. Ranks lose absolute magnitude. |
| Fit a hierarchical model | Several studies support the comparison and partial pooling is defensible | Specify study or platform effects and any varying slopes. Check replication, exchangeability and sensitivity to sparse groups. |

For effect pooling, use a common effect scale and compatible adjustments.
Keep each estimate and its standard error together. Dividing the estimate by
its standard error gives a test statistic and loses the original units.
If only tests are comparable, specify a test-combination rule such as
directional Stouffer or Fisher for a common null, check dependence and
report what was tested. Neither method supplies a pooled effect estimate.

## Choose how to handle technical variation

- **Study or batch fixed effect.** Include known groups in the model when
  there is within-group support for the contrast. For count models keep the
  counts and put adjustment terms in the design. Resolve redundant terms,
  such as study and a platform unique to each study.
- **ComBat.** For a compatible continuous expression matrix, require known
  batches and a design that can separate batch from the biology to preserve.
  Specify protected covariates and inspect residual batch structure. Keep
  corrected values out of raw-count tests.
- **RUV or SVA.** Justify negative-control genes or replicate samples for the
  chosen RUV method. For SVA, explain how latent variation can be separated
  from the contrast. If those assumptions fail, abandon that adjustment.
- **Restriction or exclusion.** Identify unsupported strata before fitting.
  Report who remains, the revised target population and the loss of precision.

## Decision and evidence

Record the strategy, adjustment, assumptions, exclusion rules and planned
sensitivity checks before preprocessing. Proceed when the design supports
the contrast. If support is fragile, report which strata identify it and how
the estimate changes under the planned alternatives. If essential metadata
are missing, pause the affected inference until the ambiguity is resolved.
Describe what harmonisation changed and which confounds remain.

Include the cross-tabs, design checks, feature mapping, per-study estimates
and sensitivity results as applicable in the workflow defined by `spec` and
executed by `run`. Use `verify` for replay and `run-output` for declared text
outputs. Cite the run and the decision in the analysis report.

## Companion Skills

- [Cohort QA](./cohort-qa.md), [bulk RNA-seq](./bulk-rnaseq-qa.md) and
  [single-cell RNA-seq](./scrna-qa.md) cover the inputs to this decision.
- The beliefs practice pack `microarray-qa` covers microarray inputs
  (`practices/microarray-qa/guide.md` in beliefs).
- `../statistics/SKILL.md` covers model fitting, including hierarchical models.
- `../study-design/SKILL.md` covers identification and sensitivity arbitration.
