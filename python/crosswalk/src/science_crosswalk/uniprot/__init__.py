"""The held UniProt packages U and D: their manifests, their release evidence and the source formats."""
from __future__ import annotations

from science_crosswalk.uniprot.package import (
    DeletionSource,
    UniprotEntry,
    UniprotSource,
    read_deletions,
    read_uniprot,
    write_uniprot_manifest,
)

__all__ = [
    "DeletionSource",
    "UniprotEntry",
    "UniprotSource",
    "read_deletions",
    "read_uniprot",
    "write_uniprot_manifest",
]
