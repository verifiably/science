---
name: transcriptomics-scrna-qa
description: Use when checking single-cell or single-nucleus RNA-seq cohorts, especially before pseudobulk expression tests, cross-platform meta-analysis or cell-type composition claims.
sources: [scanpy, tirosh-2016]
---

# Single-cell RNA-seq QA

Which donors, samples and cells support the comparison? Start with
[cohort QA](./cohort-qa.md). For multiple cohorts, decide on
[data integration](./data-integration.md) before preprocessing.

## Reconstruct the input

- Identify whole cells versus nuclei and record chemistry and capture channel.
  Expect different complexity for 10x Chromium, MARS-seq and Smart-seq2.
  Check whether the values count molecules via unique molecular identifiers
  (UMIs) or count reads, as in Smart-seq2. Calibrate complexity thresholds
  separately for each technology and tissue.
- Verify whether `.X`, `.raw` or `.layers["counts"]` contains unnormalised
  counts. Trace ambient correction, filtering, transformation and integration
  through the deposit's processing history. Integer values alone cannot
  establish that a layer is uncorrected.
- Identify cells by capture and barcode together. Match cell-type labels to
  these keys. Join donor, visit, disease stage, treatment and batch metadata
  to `.obs` by specimen, checking that each cell maps to one specimen and
  the row count stays fixed. Resolve missing or conflicting assignments
  before grouping.
- Reconstruct the depositor's filter chain, thresholds and losses. Empty
  droplet, depth and doublet filters change cell recovery. Selection for a
  lineage or disease state changes the population. If the original universe
  cannot be recovered, stop claims about its composition and describe the
  selected subset explicitly.

## Check cells within each capture

Plot distributions before and after each filter, split by capture, tissue
and biological group. These flags illustrate a first pass on 10x cells.
A common cutoff across tissues, nuclei and whole cells can remove a genuine
subgroup. Use the positive controls in [cohort QA](./cohort-qa.md).

| Per-cell measure | Example flag | What to check |
|---|---|---|
| Total UMIs (`n_counts`) | Many below 500 | Empty droplets, depth, recovery of low-RNA cell types |
| Detected genes (`n_genes`) | Many below 200 or above 8,000 | Low complexity or possible multiplets |
| Mitochondrial fraction (`pct_mito`) | Sustained above 20% | Damaged cells, tissue baseline, cell versus nucleus |
| Ribosomal fraction (`pct_ribo`) | Shift between channels | Technical variation or different recovered cell types |

Record the denominator and gene sets used for both percentages. Compare
median depth and cell-type recovery across batches and donors. Investigate
a greater than twofold shift in median UMIs. If batch labels are unavailable
and the shift could explain the contrast, pause inference. Colour PCA or
UMAP by donor, batch and condition. Check the contrast against the technical
metadata before choosing a correction such as Harmony or scVI for the
embedding. Preserve the original counts for expression tests.

### Doublets and ambient RNA

1. Recover doublet scores, calls, tool, expected rate and threshold. If
   absent, run Scrublet on verified raw counts **separately for each capture
   channel**. Use the loading information for that channel. Pooling unrelated
   channels simulates combinations that could never have shared a droplet.
   Join scores back by the original cell keys and check the number returned.
2. Keep flags before removing cells. Inspect score distributions, mixed
   lineage markers and loss rates per donor. Pause doublet-sensitive analyses
   if calls are missing or unverifiable and cannot be reconstructed.
3. Look for ambient transcripts, such as haemoglobin across non-erythroid
   cells or B-cell markers scattered through T cells. Check the background
   profile and whether the deposit used SoupX, CellBender or DecontX. Retain
   the original layer and compare marker calls and cell fractions before and
   after correction where possible. Pause low-expression marker claims when
   contamination or prior correction remains unresolved.

### Cell state and annotation

- Verify broad labels with markers. For fine subtypes, document the reference
  panel, classifier or reclustering and inspect ambiguous cells. Keep an
  unassigned category and state whether it enters each denominator.
- For proliferation-related questions, map the Tirosh et al. (2016) S and
  G2/M lists to the measured genes. Record coverage. Score cells on suitable
  normalised expression with `scanpy.tl.score_genes_cell_cycle` or Seurat's
  `CellCycleScoring`. Compare phase composition by donor, group and cell type.
  Prespecify adjustment or stratification if phase is a confounder. Regressing
  it out when proliferation is the target can erase the signal.
- Check stage labels against the study, including their order. Reconcile
  per-stage donor and cell totals at the same filtering step. Investigate
  discrepancies such as a difference above 5% in cell counts. Verify donor
  pairing, visit order and elapsed time for longitudinal samples. A donor
  can legitimately have different stages at different visits.

## Pseudobulk expression and cell fractions

For a bulk-style expression test, **sum raw gene counts** across retained
cells within each donor × specimen × cell type, keeping conditions and visits
distinct. Normalise after aggregation. Use a sparse group-by for large
matrices. Check that gene totals reconcile to the contributing cells.
Keep technical replicates traceable and account for donor pairing in the
model. Never treat cells or technical replicates as independent donors.

For example, consider one donor's two visits. The denominator here includes
all retained cells from each specimen.

| Visit | Retained cells | B cells | Raw counts for one gene in B cells | B-cell pseudobulk count | B-cell fraction |
|---|---:|---:|---|---:|---:|
| Before | 100 | 3 | 2, 0, 4 | 6 | 3% |
| After | 80 | 0 | No B cells observed | Missing | 0% |

The second specimen contributes a fraction but has no B-cell expression
profile. This tiny example illustrates the arithmetic only. Set minimum
cell and depth criteria per profile before testing and report lost pairs.
If the denominator itself is zero, the fraction is undefined.

Use [bulk RNA-seq QA](./bulk-rnaseq-qa.md) for count checks and bulk methods
such as DESeq2 or limma-voom on eligible profiles. Report independent donor
counts per contrast and the precision they support. Avoid pooling cell-level
p-values with bulk tests. For composition, retain cell counts and denominators
per specimen and model or resample donors, preserving pairs.

## Evidence

Record filter masks, per-cell metrics and flags, per-donor counts and
exclusion reasons, batch plots, phase summaries, annotation provenance and
aggregation keys. Halt the affected comparison if group and batch cannot be
separated or the donor links cannot be verified. Include these checks and
their outputs in the workflow defined by `spec` and executed by `run`.
Use `verify` for replay and `run-output` for declared text summaries.
Cite the run and state any residual limitations in the report.

## Companion Skills

- `../statistics/compositional-data.md` for cell fractions and denominator choices.
- `../statistics/survival-and-hierarchical-models.md` for grouped observations.
- `../ml/embeddings-manifold-qa.md` for PCA, clustering and embedding checks.
