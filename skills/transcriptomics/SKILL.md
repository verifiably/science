---
name: transcriptomics
description: Use when ingesting or QA-reviewing a transcriptomic dataset (bulk RNA-seq, microarray or scRNA-seq; GEO, ArrayExpress, MMRF, HCA, recount, ARCHS4) before it enters an analysis. Routes to the leaves below.
---

# Transcriptomics: expression-data router

A router carries no methodology; teaching content belongs in a leaf.

## Routing trigger

Load this router when a transcriptomic dataset is being ingested or QA-reviewed,
before loading any leaf.

## Scope boundary

Covers single-cohort expression QA. It excludes the statistical model that
consumes a QA'd cohort, and QA of embeddings or clusterings built from it
(→ `../ml/SKILL.md`).

## Leaves

| Guide | Load when |
|---|---|
| `cohort-qa.md` | QA'ing any newly acquired transcriptomic cohort: the cross-modality checklist, filter positive controls and modal-tie checks |
| beliefs practice pack `microarray-qa` | the cohort is a microarray (Affymetrix, Illumina, Agilent): processing-state diagnostics, probe-to-gene resolution. It lives in the beliefs repository at `practices/microarray-qa/guide.md` (first shipped at beliefs revision `419d8c57`), not in this skill |

## Compose order

- **Single-cohort work** → load `cohort-qa.md`, plus the microarray practice
  pack when the platform is a microarray.
- **PCA, clustering or embedding of the cohort** → additionally load
  `../ml/embeddings-manifold-qa.md` before interpreting any structure.

## Success test

A representative transcriptomic task routes to the correct guide (or the correct
compose order when guides combine) with no methodology read from this router.
