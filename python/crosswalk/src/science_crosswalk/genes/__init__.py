"""The gene crosswalk G: built from a held HGNC release pair, then loaded as a validated index."""
from __future__ import annotations

from science_crosswalk.genes.build import GENE_FILES, RULES_VERSION, build_genes
from science_crosswalk.genes.index import GeneIndex, load_genes

__all__ = ["GENE_FILES", "GeneIndex", "RULES_VERSION", "build_genes", "load_genes"]
