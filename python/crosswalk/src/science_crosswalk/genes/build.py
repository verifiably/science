"""Build the gene crosswalk G from a held HGNC pair: check the two files agree, then write the rows."""
from __future__ import annotations

from collections.abc import Sequence
from importlib import metadata
from pathlib import Path
from typing import Any

import refs

from science_crosswalk.canonical import digest_of, encode_line
from science_crosswalk.errors import CrosswalkError
from science_crosswalk.genes.keys import (
    TAXON,
    canonical_hgnc_id,
    ensembl_gene,
    is_positive_integer,
    parses,
    scheme_records,
)
from science_crosswalk.hgnc_source import (
    COMPLETE_REQUIRED,
    ApprovedRecord,
    RetiredRecord,
    parse_complete,
    parse_withdrawn,
    read_source,
)

__all__ = ["EXCLUSIONS_NAME", "GENES_SCHEMA", "GENE_FILES", "MANIFEST_NAME", "ROWS_NAME", "RULES_VERSION", "build_genes"]

GENES_SCHEMA = "science-crosswalk/genes/1"
RULES_VERSION = 2
MANIFEST_NAME = "genes/manifest.json"
ROWS_NAME = "genes/rows.jsonl"
EXCLUSIONS_NAME = "genes/exclusions.jsonl"
# The three resources of G, as a job declares its targets.
GENE_FILES = (MANIFEST_NAME, ROWS_NAME, EXCLUSIONS_NAME)
DISTRIBUTION = "verifiably-science-crosswalk"
DEPENDENCIES = ("verifiably-nodes", "verifiably-refs")

_SOURCE_STATUS = {"Approved": "approved", "Entry Withdrawn": "withdrawn", "Merged/Split": "merged-or-split"}


def _position(role: str, record: int, field: str | None = None) -> dict[str, Any]:
    position: dict[str, Any] = {"role": role, "record": record}
    if field is not None:
        position["field"] = field
    return position


class _Tally:
    """Counts of one source field: every parsed value is indexed, excluded or a repeat."""

    def __init__(self) -> None:
        self.parsed = self.indexed = self.excluded = self.duplicate = 0

    def record(self) -> dict[str, int]:
        return {"parsed": self.parsed, "indexed": self.indexed, "excluded": self.excluded,
                "duplicate": self.duplicate}


def _labels(
    values: Sequence[str],
    *,
    registry: refs.Registry,
    role: str,
    record: int,
    owner: str,
    field: str,
    tally: _Tally,
    exclusions: list[dict[str, Any]],
) -> list[str]:
    """The values that parse as symbols, sorted and unique; the rest become exclusions."""
    kept: set[str] = set()
    for position, value in enumerate(values):
        tally.parsed += 1
        if not parses(registry, "hgnc.symbol", value):
            tally.excluded += 1
            exclusions.append({"role": role, "record": record, "owner": owner, "field": field,
                               "position": position, "raw": value, "reason": "label-outside-grammar"})
        elif value in kept:
            tally.duplicate += 1
        else:
            tally.indexed += 1
            kept.add(value)
    return sorted(kept)


def _approved_row(
    source: ApprovedRecord,
    gene: str,
    registry: refs.Registry,
    tallies: dict[str, _Tally],
    exclusions: list[dict[str, Any]],
) -> dict[str, Any]:
    labelled = {"registry": registry, "role": "complete", "record": source.record, "owner": gene,
                "exclusions": exclusions}
    _labels([source.symbol], field="symbol", tally=tallies["symbol"], **labelled)
    ensembl: list[str] = []
    ncbigene: list[str] = []
    collapsed: list[dict[str, str]] = []
    if source.ensembl_gene_id:
        tallies["ensembl_gene_id"].parsed += 1
        split = ensembl_gene(source.ensembl_gene_id)
        if split is None or not parses(registry, "ensembl", source.ensembl_gene_id):
            tallies["ensembl_gene_id"].excluded += 1
            exclusions.append({"role": "complete", "record": source.record, "owner": gene,
                               "field": "ensembl_gene_id", "position": 0, "raw": source.ensembl_gene_id,
                               "reason": "cross-reference-outside-tier"})
        else:
            base, version = split
            tallies["ensembl_gene_id"].indexed += 1
            ensembl.append(f"ensembl:{base}")
            if version is not None:
                collapsed.append({"field": "ensembl_gene_id", "raw": source.ensembl_gene_id, "version": version})
    if source.entrez_id:
        tallies["entrez_id"].parsed += 1
        if is_positive_integer(source.entrez_id) and parses(registry, "ncbigene", source.entrez_id):
            tallies["entrez_id"].indexed += 1
            ncbigene.append(f"ncbigene:{source.entrez_id}")
        else:
            tallies["entrez_id"].excluded += 1
            exclusions.append({"role": "complete", "record": source.record, "owner": gene, "field": "entrez_id",
                               "position": 0, "raw": source.entrez_id, "reason": "cross-reference-outside-tier"})
    return {
        "taxon": TAXON,
        "id": gene,
        "status": "approved",
        "symbol": source.symbol,
        "previous": _labels(source.prev_symbols, field="prev_symbol", tally=tallies["prev_symbol"], **labelled),
        "aliases": _labels(source.alias_symbols, field="alias_symbol", tally=tallies["alias_symbol"], **labelled),
        "ensembl": ensembl,
        "ncbigene": ncbigene,
        "collapsed": collapsed,
        "uniprot_raw": source.uniprot_ids or None,
        "replacements": [],
        "source": {"role": "complete", "record": source.record},
    }


def _retired_status(source: RetiredRecord, gene: str) -> str:
    position = [_position("withdrawn", source.record)]
    if source.status == "Entry Withdrawn":
        if source.successors:
            raise CrosswalkError("successor-count", "a withdrawn entry names no successor", table="withdrawn",
                                 key=gene, positions=position)
        return "withdrawn"
    if source.status == "Merged/Split":
        if not source.successors:
            raise CrosswalkError("successor-count", "a merged or split entry names one or more successors",
                                 table="withdrawn", key=gene, positions=position)
        return "merged" if len(set(source.successors)) == 1 else "split"
    raise CrosswalkError("unknown-status", f"unknown withdrawn status {source.status!r}", table="withdrawn",
                         key=gene, positions=position)


def _check_cycles(rows: dict[str, dict[str, Any]]) -> None:
    """Refuse a replacement path that returns to an entry already on it."""
    settled: set[str] = set()
    for start in sorted(rows):
        on_path = {start}
        stack = [(start, iter([r["id"] for r in rows[start]["replacements"]]))]
        while stack:
            node, successors = stack[-1]
            following = next(successors, None)
            if following is None:
                stack.pop()
                on_path.discard(node)
                settled.add(node)
            elif following in on_path:
                raise CrosswalkError("replacement-cycle", f"the replacements return to {following}", table="rows",
                                     key=start, positions=[rows[start]["source"]])
            elif following not in settled:
                stack.append((following, iter([r["id"] for r in rows[following]["replacements"]])))
                on_path.add(following)


def _versions() -> dict[str, Any]:
    return {
        "name": DISTRIBUTION,
        "version": metadata.version(DISTRIBUTION),
        "dependencies": {name: metadata.version(name) for name in DEPENDENCIES},
    }


def build_genes(
    inputs: Path,
    out: Path,
    *,
    hgnc_dataset: str,
    hgnc_release: str,
    withdrawn_date: str,
    registry: refs.Registry | None = None,
) -> dict[str, Any]:
    """Build G from the H package staged under `inputs` and write it under `out/genes/`.

    The three pins are explicit: `hgnc_dataset` is H's dataset address, `hgnc_release` the date of
    the complete set and `withdrawn_date` the date of the withdrawn file, the same or earlier.
    Every check runs before the first byte is written. Returns the manifest.
    """
    registry = registry or refs.Registry.default()
    source = read_source(inputs)
    if source.address != hgnc_dataset:
        raise CrosswalkError("input-identity", f"the staged package is {source.address}, not the pinned "
                             f"{hgnc_dataset}", table="source")
    if source.dates != {"complete": hgnc_release, "withdrawn": withdrawn_date}:
        raise CrosswalkError("release-mismatch", f"the staged package holds {source.dates}, not complete "
                             f"{hgnc_release} with withdrawn {withdrawn_date}", table="source")
    if withdrawn_date > hgnc_release:
        raise CrosswalkError("withdrawn-after-release", "the withdrawn file must be the release date or earlier",
                             table="source")
    columns, approved = parse_complete(source.complete)
    retired = parse_withdrawn(source.withdrawn)

    tallies = {role: {field: _Tally() for field in fields} for role, fields in (
        ("complete", ("symbol", "prev_symbol", "alias_symbol", "ensembl_gene_id", "entrez_id")),
        ("withdrawn", ("symbol",)),
    )}
    exclusions: list[dict[str, Any]] = []
    rows: dict[str, dict[str, Any]] = {}

    def claim(gene: str, role: str, record: int) -> None:
        if gene in rows:
            code = "duplicate-id" if rows[gene]["source"]["role"] == role else "lifecycle-overlap"
            raise CrosswalkError(code, "an identifier appears once, as approved or as retired", table=role,
                                 key=gene, positions=[rows[gene]["source"], _position(role, record)])

    for record in approved:
        gene = canonical_hgnc_id(record.hgnc_id, registry, table="complete", record=record.record)
        if record.status != "Approved":
            raise CrosswalkError("unknown-status", f"the complete set holds approved entries, not "
                                 f"{record.status!r}", table="complete", key=gene,
                                 positions=[_position("complete", record.record)])
        claim(gene, "complete", record.record)
        rows[gene] = _approved_row(record, gene, registry, tallies["complete"], exclusions)

    reported: dict[str, list[tuple[str, str, str]]] = {}
    by_status = {"merged": 0, "split": 0, "withdrawn": 0}
    repeated = 0
    for record in retired:
        gene = canonical_hgnc_id(record.hgnc_id, registry, table="withdrawn", record=record.record)
        claim(gene, "withdrawn", record.record)
        status = _retired_status(record, gene)
        by_status[status] += 1
        _labels([record.symbol], registry=registry, role="withdrawn", record=record.record, owner=gene,
                field="symbol", tally=tallies["withdrawn"]["symbol"], exclusions=exclusions)
        # An exact repeat of one triple is one successor; the manifest counts the repeats.
        distinct = list(dict.fromkeys(record.successors))
        repeated += len(record.successors) - len(distinct)
        reported[gene] = [
            (canonical_hgnc_id(target, registry, table="withdrawn", record=record.record), symbol, target_status)
            for target, symbol, target_status in distinct
        ]
        rows[gene] = {
            "taxon": TAXON, "id": gene, "status": status, "symbol": record.symbol, "previous": [], "aliases": [],
            "ensembl": [], "ncbigene": [], "collapsed": [], "uniprot_raw": None, "replacements": [],
            "source": {"role": "withdrawn", "record": record.record},
        }

    targets = {"approved": 0, "retired": 0}
    for gene, successors in reported.items():
        position = [rows[gene]["source"]]
        if len({target for target, _, _ in successors}) != len(successors):
            raise CrosswalkError("successor-count", "one successor is reported in two different ways",
                                 table="withdrawn", key=gene, positions=position)
        for target, symbol, target_status in successors:
            if target not in rows:
                raise CrosswalkError("dangling-replacement", f"the replacement {target} is in neither file",
                                     table="withdrawn", key=gene, positions=position)
            found = rows[target]
            agreed = "merged-or-split" if found["status"] in ("merged", "split") else found["status"]
            if _SOURCE_STATUS.get(target_status) != agreed:
                raise CrosswalkError("replacement-status-mismatch", f"{target} is reported {target_status!r} but "
                                     f"is {found['status']}", table="withdrawn", key=gene,
                                     positions=[*position, found["source"]])
            if found["symbol"] != symbol:
                raise CrosswalkError("replacement-symbol-mismatch", f"{target} is reported as {symbol!r} but is "
                                     f"{found['symbol']!r}", table="withdrawn", key=gene,
                                     positions=[*position, found["source"]])
            targets["approved" if found["status"] == "approved" else "retired"] += 1
            rows[gene]["replacements"].append({"id": target, "symbol": symbol, "status": found["status"]})
        rows[gene]["replacements"].sort(key=lambda replacement: replacement["id"])
    _check_cycles(rows)

    for role_tallies in tallies.values():
        for field, tally in role_tallies.items():
            if tally.parsed != tally.indexed + tally.excluded + tally.duplicate:
                raise CrosswalkError("unexplained-loss", f"{field} values are unaccounted for", table="counts")

    exclusions.sort(key=lambda e: (e["role"], e["record"], e["field"], e["position"]))
    row_bytes = b"".join(encode_line(rows[gene]) for gene in sorted(rows))
    exclusion_bytes = b"".join(encode_line(exclusion) for exclusion in exclusions)
    protein_strings = sum(1 for record in approved if record.uniprot_ids)
    gap = None if withdrawn_date == hgnc_release else {"after": withdrawn_date, "through": hgnc_release}
    manifest = {
        "schema": GENES_SCHEMA,
        "rules": RULES_VERSION,
        "taxon": TAXON,
        "inputs": {"hgnc_dataset": hgnc_dataset},
        "source": {"manifest_sha256": source.manifest_sha256, "files": list(source.files)},
        "releases": {"hgnc": hgnc_release, "withdrawn_date": withdrawn_date},
        "coverage": {"retirements_through": withdrawn_date, "gap": gap},
        "registry": {"version": registry.version, "fingerprint": registry.fingerprint,
                     "schemes": scheme_records(registry)},
        "vocabularies": {"hgnc": {"issuer": "external", "release": hgnc_release}},
        "builder": _versions(),
        "checks": {
            "approved_ids": len(approved), "retired_ids": len(retired),
            "replacement_targets": targets["approved"] + targets["retired"] + repeated,
            "distinct_replacements": targets["approved"] + targets["retired"],
            "approved_targets": targets["approved"], "retired_targets": targets["retired"],
            "repeated_replacements": repeated,
        },
        "counts": {
            "complete": {
                "records": len(approved),
                **{field: tally.record() for field, tally in tallies["complete"].items()},
                "uniprot_ids": {"parsed": protein_strings, "retained": protein_strings},
                "unindexed_columns": sorted(set(columns) - set(COMPLETE_REQUIRED)),
            },
            "withdrawn": {"records": len(retired), "symbol": tallies["withdrawn"]["symbol"].record(),
                          "by_status": by_status},
            "rows": len(rows),
            "exclusions": len(exclusions),
        },
        "files": [
            {"name": name, "bytes": len(data), "sha256": digest_of(data), "records": data.count(b"\n")}
            for name, data in ((EXCLUSIONS_NAME, exclusion_bytes), (ROWS_NAME, row_bytes))
        ],
    }
    refs.parse_vocabularies(manifest["vocabularies"], registry)
    (out / "genes").mkdir(parents=True, exist_ok=True)
    (out / ROWS_NAME).write_bytes(row_bytes)
    (out / EXCLUSIONS_NAME).write_bytes(exclusion_bytes)
    (out / MANIFEST_NAME).write_bytes(encode_line(manifest))
    return manifest
