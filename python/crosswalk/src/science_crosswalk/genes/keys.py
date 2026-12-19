"""The gene-tier key classes: which spellings each scheme admits here, narrower than refs' syntax."""
from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

import refs

from science_crosswalk.errors import CrosswalkError

__all__ = [
    "GENE_SCHEMES",
    "TAXON",
    "canonical_hgnc_id",
    "ensembl_gene",
    "is_positive_integer",
    "parses",
    "scheme_records",
]

TAXON = 9606
GENE_SCHEMES = ("ensembl", "hgnc", "hgnc.symbol", "ncbigene")

_SOURCE_HGNC_RE = re.compile(r"HGNC:([1-9][0-9]*)")
_POSITIVE_RE = re.compile(r"[1-9][0-9]*")
_ENSG_RE = re.compile(r"(ENSG[0-9]{11})(?:\.([1-9][0-9]*))?")


def is_positive_integer(local: str) -> bool:
    return _POSITIVE_RE.fullmatch(local) is not None


def parses(registry: refs.Registry, prefix: str, local: str) -> bool:
    """Whether `prefix:local` is a CURIE in its canonical spelling under the registry."""
    text = f"{prefix}:{local}"
    try:
        return str(refs.parse(text, registry)) == text
    except refs.RefsError:
        return False


def canonical_hgnc_id(raw: str, registry: refs.Registry, *, table: str, record: int) -> str:
    """`HGNC:12766` as the source spells it, converted to `hgnc:12766`. Anything else stops the build."""
    matched = _SOURCE_HGNC_RE.fullmatch(raw)
    if matched is None or not parses(registry, "hgnc", matched.group(1)):
        raise CrosswalkError("malformed-id", f"{raw!r} is not an HGNC identifier", table=table, key=raw,
                             positions=[{"role": table, "record": record}])
    return f"hgnc:{matched.group(1)}"


def ensembl_gene(local: str) -> tuple[str, str | None] | None:
    """The stable base and the version of an Ensembl gene id, or None when `local` is not one."""
    matched = _ENSG_RE.fullmatch(local)
    return None if matched is None else (matched.group(1), matched.group(2))


def scheme_records(registry: refs.Registry, schemes: Sequence[str] = GENE_SCHEMES) -> dict[str, dict[str, Any]]:
    """The effective definition of each scheme (the gene schemes unless others are named), as the
    registry fingerprint spells a scheme."""
    records = {}
    for prefix in schemes:
        scheme = registry.scheme(prefix)
        records[prefix] = {
            "name": scheme.name,
            "pattern": scheme.pattern,
            "uri_format": scheme.uri_format,
            "synonyms": list(scheme.synonyms),
            "issued_by": scheme.issued_by,
            "refused": scheme.refused,
            "grammar": None if scheme.grammar is None
            else {"name": scheme.grammar.name, "revision": scheme.grammar.revision},
        }
    return records
