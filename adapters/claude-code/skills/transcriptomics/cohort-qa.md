---
name: transcriptomics-cohort-qa
description: Use when ingesting or QA-reviewing a single transcriptomic cohort (bulk RNA-seq, microarray, or scRNA-seq; GEO, ArrayExpress, MMRF, HCA, recount, ARCHS4) before it enters analysis.
---

# Transcriptomic Cohort QA

Answers: is this single expression cohort trustworthy for downstream inference before it enters analysis?

## Sources & ingestion/construction

Public deposits — GEO, ArrayExpress, MMRF CoMMpass, HCA, recount3, ARCHS4 —
each carry idiosyncrasies: undocumented normalisation, mislabelled samples,
silent-failure modes that look plausible until they invalidate inference. The
primary expression matrix arrives either as an AnnData object (inspect `.X`,
and check `.raw` and `.layers["counts"]`) or as a tabular genes×samples deposit
(CSV/TSV, which has no `.X`). Every deposit's README describes what *should* be
there; this leaf is about verifying what *is* there before the cohort enters
analysis.

Download a deposit by `../research-handoffs/downloads.md`, which lists any file
that did not arrive.

## Pre-flight checklist

Answer all of these in writing before running any downstream analysis:

- [ ] **Primary expression matrix — what is it actually?** Raw counts,
      log-normalised, batch-corrected, z-scored, or residualised? **Detect
      matrix orientation first** (which axis is samples vs genes — `obs` rows
      vs `var` rows for AnnData); a surprising fraction of deposits silently
      change the matrix contents between revisions. For AnnData input, inspect
      the matrix directly (a tabular genes×samples deposit has no `.X` — inspect
      the loaded array instead):
      ```python
      from scipy import sparse

      sub = a[:200].X.toarray() if sparse.issparse(a.X) else a.X[:200]
      values = sub[sub != 0]
      if not values.size:
          raise ValueError("No nonzero observations in this slice")
      integer_fraction = (values == values.round()).mean()
      print(f"min={sub.min():.3f}, max={sub.max():.3f}, integer fraction={integer_fraction:.3f}")
      ```
      Large integers suggest counts, small positive floats may be log-normalised,
      and values centred on zero suggest scaling or residualisation. Rounded
      normalised values can look like counts. Check the processing history,
      sample totals and, for AnnData, the contents of `.layers["counts"]` and
      `.raw` where available. Layer names alone cannot establish scale.
- [ ] **Gene-identifier axis.** Symbols (HGNC for human), Ensembl IDs, RefSeq,
      probe IDs, or "gene names" Excel has corrupted (`SEPT1` → `1-Sep`)?
      Resolve to a canonical ID layer at ingest. Symbol churn is real —
      `MARCH1` is now `MARCHF1`.
- [ ] **Sample identifier.** Patient, cell, library, technical replicate, or
      run? Collapse or exclude duplicates. GEO `geo_accession` is
      unique-per-sample; `Sample_title` is not. MMRF samples can have multiple
      time points per patient.
- [ ] **Cohort definition.** Diseased vs healthy, treated vs untreated, primary
      vs metastasis? Confirm the stage / treatment / disease columns are
      populated for every sample you intend to use.
- [ ] **Normalization state recorded.** Record and verify what normalisation the
      depositor applied. Check compatibility with the proposed cross-cohort
      strategy in [`data-integration.md`](./data-integration.md) before preprocessing.
- [ ] **Single-cohort batch PCA.** Quick PCA coloured by batch, run, and
      biological group. Apply `../ml/embeddings-manifold-qa.md` before interpreting
      the PCA. Batch separation warrants investigation. Check overlap with the
      contrast in [`data-integration.md`](./data-integration.md) before choosing a remedy.
- [ ] **Positive control for every sample or feature filter.** Before a filter
      removes or downweights anything, show that it keeps a known small
      biological subgroup (see *Positive controls for filters* below).

## QA metrics

Detect matrix orientation before computing any per-axis metric — never assume
`.X.shape[0]` is samples.

| Metric | Passing range | Meaning of failure |
|---|---|---|
| `n_unique(sample_id)` vs length of the detected sample/cell axis | equal | non-unique sample IDs → hidden replicates/duplicates that bias per-sample statistics |
| Integer-like fraction among nonzero entries (200-row sample) | Near 1 for unmodified read or UMI counts | Check fractional estimates, rounding and transforms against the processing history before selecting a count model |
| Per-group fraction of samples dropped by a QC filter | comparable across stratification groups | a group over-represented in the dropped fraction → filter is confounded with the question |
| Per-feature `frac_modal` (fraction of samples sharing the feature's most frequent exact value) on a continuous matrix | a few ties per feature, e.g. ≤ 0.10 for n ≥ 30 | floor clamping, detection-limit censoring or zero inflation; the feature is not continuous where it matters |
| Synthetic positive-control subgroup retained by each filter | no member dropped or halted; any flagged members recognised as one cohesive group | the filter removes biology along with artifacts |

## Positive controls for filters

Global sample filters assume most of the transcriptome is unaffected by biology.
RLE does so explicitly (Gandolfo & Speed 2018, *Assumption A*: most genes are
unaffected by the factors of interest). `mean ± 3 SD`, global RLE thresholds and
inter-sample connectivity cut-offs (Oldham et al. 2012, standardized
connectivity `Z.K < -2.5` or `-3`) all flag a sample for being unlike the bulk
of the cohort. A genuine rare subgroup is also unlike the bulk: rare cytogenetic
or clinical subtypes, and samples carrying a coordinated multi-gene program,
look like outliers to these rules.

- **Run the filter on a positive control first.** Spike a synthetic subgroup
  into a copy of the matrix: for example `n_sub = 10` of `N = 200` (5%)
  samples carrying a coordinated 50-gene program shifted by `+3 log2` units.
  The filter must not drop or halt any member. A member it flags must be
  recognisable as part of a cohesive group by the next check, not read as a
  bad array. A filter that drops or halts members of this control is not used
  as a hard filter on the real cohort.
- **Tell a subgroup from an artifact.** Flagged samples that correlate strongly
  with *one another* (for example nearest-neighbour correlation among the
  flagged set above ~0.85) and keep normal RLE spread form a cohesive
  subgroup. Isolated singletons with inflated RLE IQR and a warped MA plot are
  artifact candidates. Arrays flagged by several complementary metrics
  (distance, quantile summaries, RLE, MA dependence) are stronger candidates
  than those flagged by one (Kauffmann et al. 2009, `arrayQualityMetrics`).
- **Cross-tabulate flagged samples against clinical annotation** before
  excluding any. A subtype defined by an absent transcript family (for
  example non-secretory myeloma, which lacks intact heavy-chain immunoglobulin
  transcripts) sits at an expression extreme for biological reasons.
- **Never drop flagged samples silently.** Report each flag, and report a
  leave-flagged-out sensitivity of the downstream statistic instead of
  removing the samples by default.

## Modal ties: floor clipping and censoring

On a continuous expression matrix almost every value in a feature is distinct.
For each feature compute `frac_modal`, the fraction of samples sharing the
feature's most frequent exact value.

- **Expected:** ties of a few samples, which come from rounding in the deposit
  (a GEO Series Matrix written to four decimals). In one 559-array Affymetrix
  cohort (54,675 probe sets) the largest `frac_modal` was 4/559 (0.007), all
  from text rounding.
- **Suspicious:** a large modal mass at the minimum value (floor clamping,
  detection-limit censoring, a pipeline that replaced negatives or missing
  values with a constant) or at zero (zero inflation in count data).
- **Gate:** before a feature enters a variable-feature ranking, a correlation
  universe or a PCA, require `frac_modal ≤ 0.10` for `n ≥ 30`, and record the
  features excluded. A genuine rare subgroup on continuous values creates no
  exact ties, so this gate does not remove it; check that with the positive
  control above.
- On count data, zero inflation is expected; report it per feature instead of
  gating on it, and handle it in the count model.

## Common failure modes

- **README says vs matrix is.** Documentation describes "what should be there,"
  not "what is there." Treat it as a hypothesis: if the README says counts are
  integer, sample 200 rows and check; if it says samples are unique, check
  `n_unique` against the detected sample axis; if it says cells are QC-filtered,
  check the per-cell metric distributions yourself.
- **Unlogged preprocessing decisions.** Filter thresholds, transformation
  choices, batch handling, and sample exclusions left unrecorded cannot be
  reconstructed or audited later.
- **Filters that don't commute with the question.** Detection-rate-per-gene
  filters drop genes low in some groups but high in others (removing biology,
  e.g. immune markers in a non-immune-enriched cohort); `mean ± 3 SD` sample QC
  drops more samples from groups whose mean is shifted (treatment-confounded
  filtering); doublet calling on aggregated batches masks batch-specific rates.
  When in doubt, filter once on the full cohort, log the mask, and check that no
  group is over-represented in the dropped fraction.
- **Rare subtype read as bad arrays.** A small subgroup with a shifted program
  fails global outlier rules; see *Positive controls for filters*.

## Halt-On Conditions

- The contents of the primary expression matrix (or the applicable AnnData
  layer) cannot be determined from the data plus metadata.
- Sample identifiers are non-unique and no collapse/exclusion rule is defined.
- A QC filter drops a stratification group asymmetrically and no filter mask was
  logged.
- A filter fails its positive control (drops or halts members of the synthetic
  subgroup) and is still proposed as a hard filter.

## Where the QA lives

QA that decides what enters an analysis is part of that analysis. Write the
checks into the workflow the analysis runs under the `spec` and `run`
commands, so the sample and feature counts after each filter, the masks,
the excluded features and the positive-control result are run outputs
`verify` can replay (read them back with `run-output`). Write
the verdict, the Halt-On Conditions evaluated and any judgement calls in the
task or report the analysis belongs to, citing the run.

## Success test

Can a reader find, for this cohort, which Halt-On Conditions were evaluated and
their verdict, the counts after each filter, and each filter's positive-control
result?

## Companion Skills

- `./SKILL.md` — the transcriptomics router, which also names the microarray practice pack.
- `../ml/embeddings-manifold-qa.md` — QA of the PCA, clustering or embedding built from the cohort.
