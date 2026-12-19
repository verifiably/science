"""The pure protein-tier lookups: one identifier to a UniProt identity, and one identity to its gene links."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import refs

from science_crosswalk.errors import Refusal
from science_crosswalk.genes.keys import TAXON
from science_crosswalk.proteins.index import ProteinIndex
from science_crosswalk.proteins.keys import ensembl_protein, refseq_protein

__all__ = ["PROTEIN_RULE", "links", "resolve_protein"]

# The rule each protein-tier scheme requires: an Ensembl or RefSeq protein is found at its exact version.
PROTEIN_RULE = {"uniprot": "literal", "uniprot.isoform": "literal", "ensembl": "exact-version",
                "refseq": "exact-version"}
_KEY_CLASSES = {"ensembl": (ensembl_protein, "an Ensembl protein id: ENSP, eleven digits and an optional positive "
                            "version"),
                "refseq": (refseq_protein, "a RefSeq protein accession: NP_, digits and an optional positive version")}


def _reference(index: ProteinIndex, identity: str) -> dict[str, str]:
    return {"id": identity, "release": index.releases["uniprot"]}


def _check_key(index: ProteinIndex, prefix: str, local: str, version_rule: str) -> None:
    text = f"{prefix}:{local}"
    try:
        curie = refs.parse(text, index.registry)
    except refs.RefsError as error:
        code = "unsupported-prefix" if error.kind == "unknown_prefix" else "malformed-id"
        raise Refusal(code, error.detail) from error
    if str(curie) != text:
        raise Refusal("non-canonical-id", f"{text!r} is not in canonical spelling; write {curie}")
    if prefix not in PROTEIN_RULE:
        raise Refusal("unsupported-prefix", f"{prefix} is not a protein-tier key")
    if prefix in _KEY_CLASSES and _KEY_CLASSES[prefix][0](local) is None:
        raise Refusal("wrong-tier", f"{text!r} is not {_KEY_CLASSES[prefix][1]}")
    if version_rule != PROTEIN_RULE[prefix]:
        raise Refusal("version-rule", f"{prefix} keys are looked up under the {PROTEIN_RULE[prefix]} rule, not "
                      f"{version_rule}")


def _entry(index: ProteinIndex, identity: str, match: str, status: str, evidence: list[dict[str, Any]]) -> dict[str, Any]:
    return {"reference": _reference(index, identity), "match": match, "status": status, "evidence": evidence}


def resolve_protein(index: ProteinIndex, prefix: str, local: str, version_rule: str) -> dict[str, Any]:
    """Look one identifier up in a validated protein crosswalk; `resolve` checks the taxon and tier first.

    A `uniprot` key names a primary entry, or a secondary accession with the primaries the secondary
    list gives it. A `uniprot.isoform` key names an isoform the release lists, never its parent. An
    Ensembl or RefSeq protein key names every entry and isoform that carries exactly that spelling,
    version included. A missed bare accession is `not-found` with `deletion-not-consulted`: this
    lookup never reads the deletion lists.
    """
    _check_key(index, prefix, local, version_rule)
    key = f"{prefix}:{local}"
    part: dict[str, Any] = {
        "key": key, "lookup": key, "operation": "literal", "version": None,
        "outcome": None, "match": None, "status": None, "selected": None,
        "evidence": [], "candidates": [], "shadowed": [], "history": [], "replacements": [], "chain": [],
        "available": [], "reasons": [],
    }

    def unresolved(outcome: str, reason: str, candidates: list[dict[str, Any]]) -> dict[str, Any]:
        part.update(outcome=outcome, candidates=candidates, reasons=[reason])
        return part

    def resolved(chosen: dict[str, Any], status: str | None = None) -> dict[str, Any]:
        part.update(outcome="resolved", match=chosen["match"], status=status or chosen["status"],
                    selected=chosen["reference"], evidence=chosen["evidence"])
        return part

    if prefix in _KEY_CLASSES:
        named = index.keys.get(key, ())
        if not named:
            # 1. No hit. Other versions of the same base are reported, never searched.
            part["available"] = list(index.spellings.get(f"{prefix}:{local.partition('.')[0]}", ()))
            return unresolved("not-found", "version-mismatch" if part["available"] else "no-uniprot-link", [])
        entries = [
            _entry(index, identity, "isoform" if index.rows[identity]["kind"] == "isoform" else "exact",
                   index.rows[identity]["kind"],
                   [{"role": "idmapping", "record": record, "row_key": identity, "field": field, "raw": local}
                    for record in records])
            for identity, field, records in named
        ]
        # 5. Several identities, an isoform beside its own parent included; 8. one active identity.
        return unresolved("ambiguous", "multiple-identities", entries) if len(entries) >= 2 else resolved(entries[0])

    row = index.rows.get(key)
    if row is None:
        # 1. No hit. A parent is never substituted for a missed isoform.
        return unresolved("not-found", "deletion-not-consulted" if prefix == "uniprot" else "unknown-isoform", [])
    if row["kind"] != "secondary":
        # 8. One active identity.
        source = row["source"]
        return resolved(_entry(index, key, "isoform" if row["kind"] == "isoform" else "exact", row["kind"],
                               [{"role": source["role"], "record": source["record"], "row_key": key,
                                 "field": "accession"}]))
    targets = [
        _entry(index, target["id"], "secondary",
               "primary" if target["scope"] == "human-index" else "outside-human-index",
               [{"role": "secondary", "record": record, "row_key": key, "field": "primary", "target": target["id"],
                 "scope": target["scope"]} for record in target["records"]])
        for target in row["targets"]
    ]
    # 2. Branching history: several distinct primaries, whichever index holds them.
    if len(targets) >= 2:
        return unresolved("ambiguous", "several-primaries", targets)
    # 6. One secondary, one primary across the whole source group, in the human index.
    return resolved(targets[0], status="secondary")


def links(index: ProteinIndex, taxon: int, protein_reference: Mapping[str, str]) -> dict[str, Any]:
    """The gene links of one active UniProt identity, as either authority states them.

    `protein_reference` is `{"id": …, "release": …}` at the crosswalk's own release, naming a
    primary entry or an isoform. Returns the evidenced protein-gene `pairs` and their `cardinality`:
    `none`, `one` or `ambiguous`. `gene` is the linked gene only for a single link to an approved
    entry; several links leave it empty, and a link is a relation, never a choice of identity. An
    isoform with no link of its own returns `none` with `parent-not-expanded` and its parent as
    metadata: no parent, successor or absence is turned into a link.
    """
    if taxon != TAXON:
        raise Refusal("taxon", f"the crosswalk answers for taxon {TAXON} only, not {taxon!r}")
    if not isinstance(protein_reference, Mapping) or set(protein_reference) != {"id", "release"} or not all(
            isinstance(value, str) for value in protein_reference.values()):
        raise Refusal("malformed-reference", "a protein reference is an id and a release")
    identity, release = protein_reference["id"], protein_reference["release"]
    try:
        canonical = str(refs.check_reference(identity, release, index.registry, index.vocabularies)) == identity
    except refs.RefsError as error:
        raise Refusal("reference-release", error.detail) from error
    if not canonical or release != index.releases["uniprot"]:
        raise Refusal("reference-release", f"{identity} at {release} is not a canonical reference at release "
                      f"{index.releases['uniprot']}")
    row = index.rows.get(identity)
    if row is None or row["kind"] == "secondary":
        raise Refusal("not-active", f"{identity} is not a primary entry or a listed isoform of this crosswalk")
    gene_release = index.genes["releases"]["hgnc"]
    pairs = [
        {
            "gene": {"id": link["gene"], "release": gene_release},
            "status": link["status"],
            "symbol": link["symbol"],
            "sources": [name for name in ("hgnc", "uniprot") if link[name]],
            "evidence": [
                *({"role": "idmapping", "record": record, "row_key": identity, "field": "HGNC"}
                  for record in link["uniprot"]),
                *({"role": link["gene_source"]["role"], "record": cell["record"], "row_key": link["gene"],
                   "field": "uniprot_ids", "position": cell["position"]} for cell in link["hgnc"]),
            ],
        }
        for link in index.links.get(identity, ())
    ]
    result: dict[str, Any] = {"protein": {"id": identity, "release": release}, "cardinality": "none", "gene": None,
                              "pairs": pairs, "parent": None, "reasons": []}
    if not pairs:
        if row["kind"] == "isoform":
            result.update(parent=_reference(index, row["parent"]), reasons=["parent-not-expanded"])
        else:
            result["reasons"] = ["no-direct-link"]
    elif len(pairs) >= 2:
        result.update(cardinality="ambiguous", reasons=["several-genes"])
    elif pairs[0]["status"] != "approved":
        result.update(cardinality="one", reasons=["retired-gene-endpoint"])
    else:
        result.update(cardinality="one", gene=pairs[0]["gene"])
    return result
