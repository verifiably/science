---
name: ml
description: Use when an embedding, manifold, PCA projection or unsupervised clustering (UMAP, t-SNE, HDBSCAN, hierarchical clustering, Mapper, CKA) needs QA before its structure is interpreted. Routes to the ML QA leaves.
---

# Machine-learning QA router

A router carries no methodology; teaching content belongs in a leaf.

## Routing trigger

Load this router when the object under scrutiny is a learned embedding or an
unsupervised structure, before any leaf.

## Scope boundary

Covers QA of embeddings, manifolds and clusterings whatever their source domain.
It excludes assay-level measurement QA (for expression cohorts,
→ `../transcriptomics/SKILL.md`).

## Leaves

| Leaf | Load when | Do not load when |
|---|---|---|
| `embeddings-manifold-qa.md` | UMAP, HDBSCAN, hierarchical clustering, Mapper or CKA structure claims; cluster stability; a tiny cluster peeling off a PC tail | raw-assay QA |

## Compose order

Single leaf; load it directly.

## Success test

An embedding or clustering claim routes to the leaf with no methodology read from
this router.
