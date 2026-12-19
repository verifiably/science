"""The pure gene-tier resolver: one identifier in, one of four outcomes out, with all its evidence."""
from __future__ import annotations

from typing import Any

import refs

from science_crosswalk.errors import Refusal
from science_crosswalk.genes.index import GeneIndex
from science_crosswalk.genes.keys import TAXON, ensembl_gene, is_positive_integer

__all__ = ["OUTCOMES", "REQUIRED_RULE", "VERSION_RULES", "resolve"]

OUTCOMES = ("resolved", "ambiguous", "withdrawn", "not-found")
VERSION_RULES = ("literal", "gene-stable", "exact-version")
TIERS = ("gene", "protein")
# The rule each gene-tier scheme requires: an Ensembl gene is found by its stable base.
REQUIRED_RULE = {"hgnc": "literal", "ncbigene": "literal", "hgnc.symbol": "literal", "ensembl": "gene-stable"}
_MISS_REASON = {"hgnc": "unknown-hgnc-id", "ncbigene": "no-hgnc-link", "hgnc.symbol": "unknown-symbol",
                "ensembl": "no-hgnc-link"}
# A symbol's strongest matching field on one entry wins; the weaker ones stay in its evidence.
_SYMBOL_MATCH = {"symbol": "exact", "prev_symbol": "previous", "alias_symbol": "alias", "withdrawn_symbol": "retired"}
_STRENGTH = ("exact", "previous", "alias", "retired")


def _parse_key(index: GeneIndex, prefix: str, local: str, version_rule: str) -> tuple[str, str | None]:
    """Check one key against the gene tier and return the local id to search and any collapsed version."""
    text = f"{prefix}:{local}"
    try:
        curie = refs.parse(text, index.registry)
    except refs.RefsError as error:
        code = "unsupported-prefix" if error.kind == "unknown_prefix" else "malformed-id"
        raise Refusal(code, error.detail) from error
    if str(curie) != text:
        raise Refusal("non-canonical-id", f"{text!r} is not in canonical spelling; write {curie}")
    if prefix not in REQUIRED_RULE:
        raise Refusal("unsupported-prefix", f"{prefix} is not a gene-tier key")
    searched, version = local, None
    if prefix in ("hgnc", "ncbigene") and not is_positive_integer(local):
        raise Refusal("malformed-id", f"{text!r} is not a positive integer id")
    if prefix == "ensembl":
        split = ensembl_gene(local)
        if split is None:
            raise Refusal("wrong-tier", f"{text!r} is not an Ensembl gene id: ENSG, eleven digits and an optional "
                          "positive version")
        searched, version = split
    if version_rule != REQUIRED_RULE[prefix]:
        raise Refusal("version-rule", f"{prefix} keys are looked up under the {REQUIRED_RULE[prefix]} rule, not "
                      f"{version_rule}")
    return searched, version


def _reference(index: GeneIndex, gene: str) -> dict[str, str]:
    return {"id": gene, "release": index.releases["hgnc"]}


def _evidence(index: GeneIndex, gene: str, field: str) -> dict[str, Any]:
    source = index.rows[gene]["source"]
    evidence: dict[str, Any] = {"role": source["role"], "record": source["record"], "row_key": gene, "field": field}
    if source["role"] == "withdrawn":
        evidence["date"] = index.releases["withdrawn_date"]
    return evidence


def _direct_hits(index: GeneIndex, prefix: str, searched: str) -> dict[str, list[tuple[str, str]]]:
    """Every entry the key names directly, each with its (match, field) pairs, strongest first."""
    hits: dict[str, list[tuple[str, str]]] = {}
    if prefix == "hgnc":
        if f"hgnc:{searched}" in index.rows:
            hits[f"hgnc:{searched}"] = [("exact", "hgnc_id")]
    elif prefix == "hgnc.symbol":
        for hit in index.symbols.get(searched, ()):
            hits.setdefault(hit.gene, []).append((_SYMBOL_MATCH[hit.field], hit.field))
    else:
        table, field = (index.ensembl, "ensembl_gene_id") if prefix == "ensembl" else (index.ncbigene, "entrez_id")
        for gene in table.get(f"{prefix}:{searched}", ()):
            hits[gene] = [("exact", field)]
    for matches in hits.values():
        matches.sort(key=lambda match: _STRENGTH.index(match[0]))
    return dict(sorted(hits.items()))


def resolve(index: GeneIndex, taxon: int, tier: str, prefix: str, local: str, version_rule: str) -> dict[str, Any]:
    """Look one identifier up in a validated gene crosswalk.

    Returns a record with one of four outcomes: `resolved` (the only one with a `selected`
    reference), `ambiguous`, `withdrawn` or `not-found`. The evidence is the same under every
    policy; `decide` says separately whether a workflow may use the result. Raises `Refusal` for a
    request outside the contract: a taxon other than 9606, a tier this index does not hold, an
    unknown version rule, a malformed or non-canonical id, or a key class the tier does not accept.
    """
    if taxon != TAXON:
        raise Refusal("taxon", f"the crosswalk answers for taxon {TAXON} only, not {taxon!r}")
    if tier not in TIERS:
        raise Refusal("tier", f"the tier must be one of {list(TIERS)}, not {tier!r}")
    if tier != "gene":
        raise Refusal("tier-unavailable", "this index holds the gene crosswalk only")
    if version_rule not in VERSION_RULES:
        raise Refusal("unknown-rule", f"unknown version rule {version_rule!r}")
    searched, version = _parse_key(index, prefix, local, version_rule)
    hits = _direct_hits(index, prefix, searched)

    def entry(gene: str, match: str | None = None) -> dict[str, Any]:
        matches = hits.get(gene, [])
        return {
            "reference": _reference(index, gene),
            "match": match or matches[0][0],
            "status": index.rows[gene]["status"],
            "evidence": [_evidence(index, gene, field) for _, field in matches],
        }

    part: dict[str, Any] = {
        "key": f"{prefix}:{local}",
        "lookup": f"{prefix}:{searched}",
        "operation": "literal" if version is None else "gene-stable",
        "version": version,
        "outcome": None, "match": None, "status": None, "selected": None,
        "evidence": [], "candidates": [], "shadowed": [], "history": [], "replacements": [], "chain": [],
        "reasons": [],
    }

    def unresolved(outcome: str, reason: str, candidates: list[dict[str, Any]]) -> dict[str, Any]:
        part.update(outcome=outcome, candidates=candidates, reasons=[reason])
        return part

    def resolved(gene: str) -> dict[str, Any]:
        chosen = entry(gene)
        part.update(outcome="resolved", match=chosen["match"], status=chosen["status"],
                    selected=chosen["reference"], evidence=chosen["evidence"])
        return part

    approved = [gene for gene in hits if index.rows[gene]["status"] == "approved"]
    retired = [gene for gene in hits if index.rows[gene]["status"] != "approved"]

    # 1. No hit.
    if not hits:
        return unresolved("not-found", _MISS_REASON[prefix], [])
    # 2. Branching history: a directly hit split is ambiguous, with every hit and every successor.
    splits = [gene for gene in retired if index.rows[gene]["status"] == "split"]
    if splits:
        candidates = {gene: entry(gene) for gene in hits}
        replacements: dict[str, dict[str, Any]] = {}
        for gene in splits:
            for replacement in index.rows[gene]["replacements"]:
                candidates.setdefault(replacement["id"], entry(replacement["id"], "successor"))
            replacements.update((found["reference"]["id"], found) for found in _replacements(index, gene))
        part["replacements"] = [replacements[gene] for gene in sorted(replacements)]
        return unresolved("ambiguous", "split-history", [candidates[gene] for gene in sorted(candidates)])
    # 3. HGNC history that agrees: every retired hit merged, by single merges, into the one approved hit.
    if len(approved) == 1 and retired:
        if all(index.merges[gene].terminal == approved[0] for gene in retired):
            part["history"] = [
                {**entry(gene), "edges": [{"from": start, "to": end} for start, end in index.merges[gene].edges]}
                for gene in retired
            ]
            return resolved(approved[0])
        return unresolved("ambiguous", "conflicting-history", [entry(gene) for gene in hits])
    # 4. A current symbol with historical uses: one entry holds it now, the others only held it before.
    if len(approved) >= 2 and not retired:
        current = [gene for gene in approved if hits[gene][0][0] == "exact"]
        if prefix == "hgnc.symbol" and len(current) == 1:
            part["shadowed"] = [entry(gene) for gene in approved if gene != current[0]]
            return resolved(current[0])
    # 5. Other multiple identities.
    if len(hits) >= 2:
        return unresolved("ambiguous", "multiple-identities", [entry(gene) for gene in hits])
    # 7. One retired entry: its own lifecycle and direct replacement, never a substituted referent.
    if retired:
        gene = retired[0]
        chosen = entry(gene)
        part.update(outcome="withdrawn", status=chosen["status"], evidence=chosen["evidence"],
                    replacements=_replacements(index, gene), reasons=["retired-entry"],
                    chain=[{"from": start, "to": end, "status": index.rows[end]["status"]}
                           for start, end in index.merges[gene].edges])
        return part
    # 8. One active identity.
    return resolved(approved[0])


def _replacements(index: GeneIndex, gene: str) -> list[dict[str, Any]]:
    return [
        {"reference": _reference(index, replacement["id"]), "symbol": replacement["symbol"],
         "status": replacement["status"]}
        for replacement in index.rows[gene]["replacements"]
    ]
