---
name: transcriptomics-bulk-rnaseq-qa
description: Use when checking bulk RNA-seq cohorts (TCGA, GTEx, recount3, ARCHS4, GEO or MMRF), especially when expression units or sample provenance are unclear.
sources: [deseq2, edger]
---

# Bulk RNA-seq QA

Establish what a column represents and what its values measure before choosing
a test. Use [cohort QA](./cohort-qa.md) for orientation, identifiers and filter
controls. For multiple cohorts, start with [data integration](./data-integration.md)
before choosing preprocessing.

## Check the scale

Inspect a slice for zeros, fractional values, negative values and range.
Calculate the total for each sample over **all** features in the original
matrix. For a genes-by-samples array, the coefficient of variation (CV) is
the standard deviation of those totals divided by their mean.

```python
import numpy as np

def sample_totals(matrix):
    totals = np.asarray(matrix.sum(axis=0)).ravel()
    if totals.size < 2 or not np.isfinite(totals).all() or (totals <= 0).any():
        raise ValueError("Need at least two finite, positive sample totals")
    return np.median(totals), totals.std(ddof=1) / totals.mean()
```

| Candidate scale | Clue | Check before use |
|---|---|---|
| Raw read or fragment counts | Nonnegative integers, totals that vary with library size | Reconcile totals with assigned reads or fragments and the counting method. |
| TPM or CPM | Totals near one million with CV near zero | Check length adjustment and the feature universe. Rounding can produce integers. |
| FPKM or RPKM | Length and depth normalised, usually fractional | Confirm the units in the quantification record. Totals need not be constant. |
| VST, rlog or log expression | Compressed range, often below 20 | Recover the transform, offset and prior normalisation before comparing samples. |

A high CV (for example above 0.3) suggests unequal depth. Equal totals can
also come from downsampling. **Halt count-based testing while scale is
uncertain.** Never pass TPM, FPKM, z-scores or corrected residuals to DESeq2
or edgeR as counts. If only continuous values are available, justify a model
on that scale and state the limitation.

## Verify genes, libraries and samples

- Pin the reference assembly, gene model and annotation release (for example,
  GENCODE v27 or v44). Preserve versioned Ensembl IDs. Audit symbol changes,
  splits, merges and unmatched genes before intersecting cohorts by ID.
- Separate poly(A) selection, ribosomal depletion and 3′-tag protocols. A
  3′ bias can reflect chemistry or degradation. Check gene-level comparability
  and avoid isoform comparisons between tag and full-transcript libraries.
- Join disease status, stage, tissue, treatment, collection date, library prep
  batch and sequencing run. Record missingness by group. Trace runs to libraries,
  specimens, visits and donors. Collapse technical repeats under a documented
  rule and account for repeated specimens from one donor.
- **Check for pseudobulk.** Shallow libraries, few detected genes or unusually
  heterogeneous profiles warrant a provenance check. GSE106218, for example,
  contains both single-cell and bulk samples. Trace each column to the sample
  sheet and methods. A sum over cells requires [single-cell QA](./scrna-qa.md)
  and the contributing donor, cell types and cell counts.

## Inspect per-sample quality

These example flags suit a first review of conventional human bulk libraries.
Calibrate them to the tissue, chemistry, depth and reference. Mark metrics
unavailable from a processed matrix and seek the original QC reports.

| Metric | Example flag | Investigate |
|---|---|---|
| Reads per sample | Below 5 million or above 200 million | Target depth, repeated runs, unusual library size |
| Genome and gene-model alignment | Below 50% genomic or 30% assigned to genes | Reference mismatch, adapters, intronic reads |
| Ribosomal RNA fraction | Above 20% | Selection method, integrity and usable depth |
| Gene-body 3′/5′ coverage ratio | Above 2 or below 0.5 | End bias relative to protocol |
| Median transcript integrity number (TIN) | Below 50 | Degradation and its association with group |
| Detected coding genes | Below 8,000 | Complexity, detection threshold and sample origin |

Run PCA separately for each cohort on an appropriate log or variance-stabilised
scale. Colour by group, sex, tissue, run, extraction protocol and preparation
date. Check [data integration](./data-integration.md) for overlap before
adjusting for batch. A pooled PCA can mostly reflect platform differences.

## Filter and test

- A starting filter for counts is at least 10 counts in at least as many
  samples as the smallest comparison group. Account for library size and
  design. Test the mask on a small positive-control subgroup and compare
  losses by group. A global detection-rate cut can erase restricted expression.
- For verified count input choose a documented method such as DESeq2, edgeR
  or limma-voom. Fix the contrast, reference group, adjustment set and effect
  scale across studies. Specify whether an ordinal stage is a linear trend or
  a factor. Report independent donor counts and the precision they support.
- For meta-analysis record within-study estimates and uncertainty, or justify
  a pooled design under the integration guide. Check the consequences of
  missing covariates before combining differently adjusted estimates.

## When to pause

Resolve uncertain matrix units or sample origin before testing. Pause gene-level
pooling for an unknown gene-model release. If more than 10% of samples exceed
20% rRNA, investigate protocol and group imbalance before proceeding. Pause
an affected contrast when dominant technical structure lacks the metadata
needed to assess it. Record the decision and any exclusions.

## Evidence

Include sample and feature counts after each filter, the mask and its positive
control, per-sample metrics, PCA diagnostics and the exact downstream matrix
or its identity in the workflow defined by `spec` and executed by `run`.
Use `verify` for replay and `run-output` to read declared text summaries.
Cite the run and unresolved limitations in the analysis report.

## Companion Skills

- `../ml/embeddings-manifold-qa.md` for interpreting PCA and clusters.
- `../study-design/bias-vs-variance-decomposition.md` for separating systematic
  preprocessing bias from estimator variance.
