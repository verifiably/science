"""Project the approved vocabulary V from a gene crosswalk: one canonical HGNC id per line."""
from __future__ import annotations

from pathlib import Path

import refs

from science_crosswalk.genes.index import load_genes

__all__ = ["APPROVED_NAME", "project_approved"]

APPROVED_NAME = "hgnc-approved.txt"


def project_approved(inputs: Path, out: Path, *, gene_crosswalk: str, registry: refs.Registry | None = None) -> int:
    """Write every approved id of the crosswalk staged under `inputs` to the file `out`, once each,
    in code point order, with no header. `gene_crosswalk` is G's pinned dataset address. Returns the
    number of ids written. The file is a single-resource vocabulary: it identifies the set, not the
    release, so keep G and its producing run for provenance."""
    index = load_genes(inputs, expected=gene_crosswalk, registry=registry)
    approved = [gene for gene, row in index.rows.items() if row["status"] == "approved"]
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes("".join(gene + "\n" for gene in approved).encode("utf-8"))
    return len(approved)
