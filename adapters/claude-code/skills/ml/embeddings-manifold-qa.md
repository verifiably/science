---
name: ml-embeddings-manifold-qa
description: Use when analyzing high-dimensional embeddings, UMAP/t-SNE/PCA projections, HDBSCAN or hierarchical clusters, Mapper graphs, CKA, kNN purity, Moran's I, archetypes, or multi-lens comparisons.
---

# Embeddings and Manifold QA

Use when analyzing high-dimensional embeddings, UMAP/t-SNE/PCA projections,
HDBSCAN or hierarchical clusters, Mapper graphs, CKA, kNN purity, Moran's I,
archetypes, or multi-lens comparisons in scientific datasets.

Embedding analyses are attractive because the pictures look decisive. The QA
goal is to separate robust structure from projection, sampling, leakage, and
covariate artifacts.

## Pre-Flight Checklist

1. **Define the row universe.** Every embedding, label table, and covariate table
   must share the same entity IDs and row order. Hash or assert row alignment
   before computing cross-lens metrics.
2. **Record the representation.** Model name, checkpoint, layer, pooling,
   dimensionality, preprocessing, whitening, residualization, and random seed
   are part of the data.
3. **Separate fit and display.** PCA/UMAP/t-SNE used for visualization should
   not silently become the analysis space for clustering or statistics unless
   that was pre-committed.
4. **Identify nuisance axes.** Length, depth, batch, taxonomy, tissue, study,
   abundance, or missingness often dominate PC1. Quantify them before
   biological interpretation.
5. **Check leakage.** Labels used to build embeddings, tune clusters, choose
   archetypes, or create splits are not independent evaluation labels.

## Minimum Diagnostics

| Diagnostic | Purpose |
|---|---|
| PC/covariate correlations | Find nuisance axes such as length or batch |
| Seed sweep | Distinguish stable structure from projection randomness |
| Hyperparameter sweep | UMAP neighbors/min_dist, HDBSCAN min_cluster_size, Mapper cover |
| Linkage sweep | Average vs Ward linkage for hierarchical clustering; tiny clusters that exist under one linkage only |
| Negative controls | Shuffled sequences, permuted labels, random features, batch labels |
| Holdout split | Test generalization without near-duplicate or taxonomy leakage |
| Local density check | Avoid interpreting density artifacts as clusters |
| Row-alignment assertions | Prevent cross-lens metric corruption |

## Projection Rules

- Treat UMAP and t-SNE as visual summaries unless a separate validation test
  supports the claimed structure.
- Do not compare distances across UMAP plots with different seeds or
  hyperparameters.
- If a claim depends on connected components, branches, or holes, validate it
  with graph/topological diagnostics in the original or pre-committed feature
  space.
- For PCA, report explained variance and top covariate correlations before
  interpreting components biologically.

## Clustering Rules

- HDBSCAN noise points are an output, not a nuisance to drop silently.
- Report cluster stability across seeds, subsamples, and hyperparameters.
- Avoid choosing clustering parameters by maximizing agreement with the
  evaluation label unless the goal is supervised tuning.
- For imbalanced labels, report baseline rates and enrichment, not just purity.
- Cluster in the pre-committed feature space (for example `PC1`–`PCk`), never
  on 2D UMAP or t-SNE coordinates.

## Hierarchical Linkage and Tail Peeling

Average linkage (UPGMA) on Euclidean distances is sensitive to density tails: in
`p = 1,000` features, and still in `PC1`–`PC10`, it tends to peel off one to
five peripheral samples at low `k` instead of partitioning the bulk. Ward's
minimum-variance linkage resists that chaining. When a hierarchical clustering
yields a tiny cluster, test whether it is a group or a peeled tail before
naming it:

1. **Locate it on the components.** Do its members sit on one tail of a single
   PC (all on the positive tail of `PC1`, say)?
2. **Check nearest neighbours in the full clustering space.** For each member,
   find its nearest Euclidean neighbour in the full `PC1`–`PCk` subspace used
   for clustering (not in a 2D projection). If the nearest neighbour of most
   members lies in *another* cluster, the cluster is not a compact island.
3. **Compare distances.** Set the within-cluster pairwise distances against the
   cohort's median nearest-neighbour distance. Members far apart from one
   another but each close to the bulk are a tail, not a group.
4. **Rerun with Ward linkage** on the same space and report the partition sizes
   at each `k`. Average linkage peeling a singleton or a few samples while Ward
   gives balanced partitions is the signature of tail peeling. In one 559-array
   cohort on `PC1`–`PC10`, average linkage gave `[1, 558]` at `k = 2` and Ward
   gave `[150, 409]`.

A peeled tail can still carry biology: the extreme samples may share a subtype
or a technical feature, so cross-tabulate them against annotations. Describe
them as the tail of a component, with that component's loadings, and not as a
discrete cluster.

## Multi-Lens Comparisons

For CKA, Procrustes, nearest-neighbor overlap, or cross-manifold alignment:

- Use the same row universe in the same order.
- Center/scale consistently and state whether raw or residualized modes are
  compared.
- Compare against shuffled-row and matched-null baselines.
- Interpret high agreement cautiously when both lenses share a nuisance axis.
- Interpret low agreement cautiously when lenses encode different but valid
  levels of structure.

## Common Failure Modes

- **Pretty projection, weak claim.** The figure shows separation but no
  heldout, permutation, or covariate-adjusted test supports it.
- **Taxonomy or homology leakage.** Train/test splits contain close relatives,
  homologs, duplicate proteins, or repeated patients.
- **Length dominates everything.** PC1 or neighborhood structure tracks entity
  length, library size, or coverage rather than the intended biology.
- **Seed-dependent clusters.** Cluster identities shift across projection seeds
  but are treated as stable classes.
- **Tail peel read as a subgroup.** Average linkage isolates a few extreme
  samples on one PC and the result is reported as a cluster; see
  *Hierarchical Linkage and Tail Peeling*.
- **Metric mismatch.** Cosine-trained embeddings are analyzed with Euclidean
  distances without checking sensitivity.

## Halt-On Conditions

- Row-universe alignment cannot be asserted across all compared lenses.
- PC1 tracks length, depth, batch, or another nuisance axis and no residualized mode is feasible.
- No homology-disjoint splits are available for benchmark or validation claims.
- A tiny hierarchical cluster is to be named as a group and the linkage and
  nearest-neighbour checks above have not been run.

## Where the QA lives

Run the diagnostics inside the workflow that produces the embedding or
clustering, under `science spec` and `science run`, so the row universe, the
representation manifest, the PC/covariate correlations, the seed,
hyperparameter and linkage sweeps and the negative controls are run outputs a
`science verify` can replay (read them back with `science run-output`). State in
the task or report which structures survived the nuisance-axis,
seed/hyperparameter, linkage and negative-control checks, citing the run.

## Companion Skills

- `./SKILL.md` — the ML QA router.
- `../transcriptomics/cohort-qa.md` — cohort QA to finish before embedding an expression matrix.
