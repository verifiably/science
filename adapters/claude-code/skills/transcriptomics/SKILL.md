---
name: transcriptomics
description: Use when ingesting, checking or integrating transcriptomic cohorts (bulk RNA-seq, microarray, scRNA-seq or pseudobulk from GEO, ArrayExpress, MMRF, HCA, recount or ARCHS4), especially before batch correction or cross-study meta-analysis.
---

# Transcriptomics

## Scope boundary

Use these guides for expression quality checks and multi-cohort integration.
For model fitting, see `../statistics/SKILL.md`. For structure in a projection
or clustering, see `../ml/SKILL.md`. This skill provides guidance only.
It makes no record or repository changes.

## Leaves

| Guide | Load when |
|---|---|
| `cohort-qa.md` | Checking any newly acquired cohort, its matrix, identifiers, filter controls and modal ties |
| `bulk-rnaseq-qa.md` | Checking bulk RNA-seq libraries, expression units or a suspected pseudobulk deposit |
| `scrna-qa.md` | Checking single-cell or single-nucleus RNA-seq, donor-level pseudobulk or cell fractions |
| beliefs practice pack `microarray-qa` | Checking single-channel microarray processing and probe resolution. The beliefs repository ships `practices/microarray-qa/guide.md` (first shipped at `419d8c57`) |
| `data-integration.md` | Planning cross-study or cross-platform analysis, or deciding how to handle batch effects |

## Compose order

1. **Multiple cohorts or platforms** — start with `data-integration.md`
   before choosing preprocessing for any cohort.
2. **Each cohort** — load `cohort-qa.md` and the applicable guide for bulk
   (`bulk-rnaseq-qa.md`), single cells (`scrna-qa.md`) or microarrays
   (the beliefs practice pack). For pseudobulk, use `scrna-qa.md` before
   the count checks in `bulk-rnaseq-qa.md`.
3. **Batch adjustment within a cohort** — consult `data-integration.md`
   before choosing a remedy.
4. **PCA, clustering or embedding** — add `../ml/embeddings-manifold-qa.md`
   before interpreting structure.

## Sources

`sources.yaml` lists the works cited in the guides' frontmatter.

## Success test

Can a reader find the right modality guide for each cohort and the integration
guide before choosing how to process cohorts together?
