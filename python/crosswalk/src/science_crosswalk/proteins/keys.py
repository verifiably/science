"""The protein-tier key classes: which spellings each scheme admits here, narrower than refs' syntax."""
from __future__ import annotations

import re

import refs

from science_crosswalk.genes.keys import is_positive_integer, parses

__all__ = ["PROTEIN_SCHEMES", "ensembl_protein", "refseq_protein", "source_gene"]

# The schemes a protein crosswalk reads or emits: its keys, its identities and its gene endpoints.
PROTEIN_SCHEMES = ("ensembl", "hgnc", "refseq", "uniprot", "uniprot.isoform")

_ENSP_RE = re.compile(r"(ENSP[0-9]{11})(?:\.([1-9][0-9]*))?")
_NP_RE = re.compile(r"(NP_[0-9]+)(?:\.([1-9][0-9]*))?")


def ensembl_protein(local: str) -> tuple[str, str | None] | None:
    """The stable base and the version of an Ensembl protein id, or None when `local` is not one."""
    matched = _ENSP_RE.fullmatch(local)
    return None if matched is None else (matched.group(1), matched.group(2))


def refseq_protein(local: str) -> tuple[str, str | None] | None:
    """The base and the version of a RefSeq NP_ protein accession, or None when `local` is not one."""
    matched = _NP_RE.fullmatch(local)
    return None if matched is None else (matched.group(1), matched.group(2))


def source_gene(raw: str, registry: refs.Registry) -> str | None:
    """`HGNC:12766` as a source spells it, as `hgnc:12766`; None when it is not an HGNC identifier."""
    local = raw.removeprefix("HGNC:")
    held = raw.startswith("HGNC:") and is_positive_integer(local) and parses(registry, "hgnc", local)
    return f"hgnc:{local}" if held else None
