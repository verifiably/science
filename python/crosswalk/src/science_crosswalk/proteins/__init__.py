"""The protein crosswalk P: built from a held UniProt release and a gene crosswalk, then loaded as a validated index."""
from __future__ import annotations

from science_crosswalk.proteins.build import PROTEIN_FILES, build_proteins
from science_crosswalk.proteins.index import ProteinIndex, check_gene_endpoints, load_proteins
from science_crosswalk.proteins.lookup import links

__all__ = ["PROTEIN_FILES", "ProteinIndex", "build_proteins", "check_gene_endpoints", "links", "load_proteins"]
