"""Load a gene crosswalk G: repeat every structural check, then expose an immutable index."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType
from typing import Any

import refs

from science_crosswalk.canonical import dataset_address, decode_lines, digest_of
from science_crosswalk.errors import CrosswalkError
from science_crosswalk.genes.build import EXCLUSIONS_NAME, GENES_SCHEMA, MANIFEST_NAME, ROWS_NAME, RULES_VERSION
from science_crosswalk.genes.keys import TAXON, ensembl_gene, is_positive_integer, parses, scheme_records
from science_crosswalk.genes.replacements import refuse_cycles

__all__ = ["GeneIndex", "MergePath", "SymbolHit", "load_genes"]

STATUSES = ("approved", "withdrawn", "merged", "split")
_MANIFEST_FIELDS = frozenset({
    "schema", "rules", "taxon", "inputs", "source", "releases", "coverage", "registry", "vocabularies", "builder",
    "checks", "counts", "files",
})
# Every value the checks below read, by its place in the manifest.
_MANIFEST_VALUES: tuple[tuple[str, type], ...] = (
    ("source.files", list),
    ("releases.hgnc", str),
    ("releases.withdrawn_date", str),
    ("coverage.retirements_through", str),
    ("vocabularies.hgnc", dict),
    ("registry.fingerprint", str),
    ("registry.schemes", dict),
    ("counts.rows", int),
    ("counts.exclusions", int),
    ("counts.complete.records", int),
    ("counts.withdrawn.by_status", dict),
)
_ROW_FIELDS = frozenset({
    "taxon", "id", "status", "symbol", "previous", "aliases", "ensembl", "ncbigene", "collapsed", "uniprot_raw",
    "replacements", "source",
})
_EXCLUSION_FIELDS = {"role": str, "record": int, "owner": str, "field": str, "position": int, "raw": str, "reason": str}
_EXCLUSION_REASONS = ("label-outside-grammar", "cross-reference-outside-tier")
_SOURCE_ROLE = {"approved": "complete", "withdrawn": "withdrawn", "merged": "withdrawn", "split": "withdrawn"}


@dataclass(frozen=True)
class SymbolHit:
    """One entry a symbol string names, and the field that names it: `symbol`, `prev_symbol` or
    `alias_symbol` on an approved entry, `withdrawn_symbol` on a retired one."""

    gene: str
    field: str


@dataclass(frozen=True)
class MergePath:
    """Where a retired entry's single merges lead. `terminal` is the approved entry the path ends
    at, or None when it reaches a withdrawn entry or a split."""

    edges: tuple[tuple[str, str], ...]
    terminal: str | None


@dataclass(frozen=True)
class GeneIndex:
    """A validated gene crosswalk. The resolver reads only this; it holds no path and opens no file."""

    address: str
    rules: int
    releases: Mapping[str, str]
    registry: refs.Registry
    registry_fingerprints: tuple[str, str]
    vocabularies: Mapping[str, refs.Vocabulary]
    rows: Mapping[str, Mapping[str, Any]]
    symbols: Mapping[str, tuple[SymbolHit, ...]]
    ensembl: Mapping[str, tuple[str, ...]]
    ncbigene: Mapping[str, tuple[str, ...]]
    merges: Mapping[str, MergePath]


def _freeze(value: Any) -> Any:
    if isinstance(value, dict):
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, list):
        return tuple(_freeze(item) for item in value)
    return value


def _read(root: Path, name: str) -> bytes:
    try:
        return (root / name).read_bytes()
    except OSError as error:
        raise CrosswalkError("unreadable", f"{name}: {error.strerror}", table="manifest", key=name) from error


def _strictly_sorted(values: list[Any]) -> bool:
    return all(first < second for first, second in zip(values, values[1:]))


def _check_manifest_values(manifest: dict[str, Any]) -> None:
    """Refuse a manifest that lacks a value the checks read, or holds it as another type."""
    def refuse(key: str, detail: str) -> CrosswalkError:
        return CrosswalkError("schema", detail, table="manifest", key=key)

    for place, kind in _MANIFEST_VALUES:
        value: Any = manifest
        for name in place.split("."):
            value = value.get(name) if isinstance(value, dict) else None
        if type(value) is not kind:
            raise refuse(place, f"the manifest lacks this value or holds another type than {kind.__name__}")
    for position, entry in enumerate(manifest["source"]["files"]):
        if not isinstance(entry, dict) or not all(isinstance(entry.get(name), str) for name in ("role", "date")):
            raise refuse(f"source.files[{position}]", "a source file entry names its role and its date")


def _check_manifest(manifest: dict[str, Any], files: Mapping[str, bytes], registry: refs.Registry) -> None:
    def refuse(code: str, detail: str, key: str | None = None) -> CrosswalkError:
        return CrosswalkError(code, detail, table="manifest", key=key)

    if set(manifest) != _MANIFEST_FIELDS or manifest["schema"] != GENES_SCHEMA:
        raise refuse("schema", f"the manifest must follow {GENES_SCHEMA}")
    if manifest["rules"] != RULES_VERSION:
        raise refuse("rules-version", f"this reader applies rules {RULES_VERSION}, not {manifest['rules']!r}")
    if manifest["taxon"] != TAXON:
        raise refuse("taxon", f"the crosswalk must be for taxon {TAXON}")
    _check_manifest_values(manifest)
    listed = manifest["files"]
    if not isinstance(listed, list) or [entry.get("name") if isinstance(entry, dict) else None for entry in listed] != [
            EXCLUSIONS_NAME, ROWS_NAME]:
        raise refuse("schema", "the manifest lists its two sibling data files by name", "files")
    for entry in listed:
        data = files[entry["name"]]
        observed = {"name": entry["name"], "bytes": len(data), "sha256": digest_of(data),
                    "records": data.count(b"\n")}
        if entry != observed:
            raise refuse("file-digest", "a data file does not match its manifest entry", entry["name"])
    releases = manifest["releases"]
    dates = {entry["role"]: entry["date"] for entry in manifest["source"]["files"]}
    agreed = (
        set(releases) == {"hgnc", "withdrawn_date"}
        and manifest["vocabularies"] == {"hgnc": {"issuer": "external", "release": releases["hgnc"]}}
        and dates == {"complete": releases["hgnc"], "withdrawn": releases["withdrawn_date"]}
        and manifest["coverage"]["retirements_through"] == releases["withdrawn_date"]
        and releases["withdrawn_date"] <= releases["hgnc"]
    )
    if not agreed:
        raise refuse("release-disagreement", "the releases, vocabulary declaration, source dates and coverage "
                     "do not agree")
    if manifest["registry"]["schemes"] != scheme_records(registry):
        raise refuse("registry-mismatch", "the pinned registry defines a gene scheme differently from the one "
                     "this crosswalk was built under; rebuild it under the pinned registry")


def _holds_text(item: object, fields: set[str]) -> bool:
    return isinstance(item, dict) and set(item) == fields and all(isinstance(value, str) for value in item.values())


def _check_row(row: dict[str, Any], line: int, release: str, registry: refs.Registry,
               vocabularies: Mapping[str, refs.Vocabulary]) -> None:
    def refuse(code: str, detail: str) -> CrosswalkError:
        source = row.get("source")
        positions = [source if isinstance(source, dict) else {"line": line}]
        return CrosswalkError(code, detail, table="rows", key=str(row.get("id", f"line {line}")),
                              positions=positions)

    if set(row) != _ROW_FIELDS:
        raise refuse("row-fields", f"a row holds exactly {sorted(_ROW_FIELDS)}")
    source = row["source"]
    lists = ("previous", "aliases", "ensembl", "ncbigene", "collapsed", "replacements")
    shaped = (
        isinstance(source, dict) and set(source) == {"role", "record"}
        and type(source["record"]) is int and source["record"] >= 1
        and all(isinstance(row[name], list) for name in lists)
        and isinstance(row["symbol"], str) and row["symbol"] != ""
        and (row["uniprot_raw"] is None or (isinstance(row["uniprot_raw"], str) and row["uniprot_raw"] != ""))
        and all(isinstance(item, str) for name in lists[:4] for item in row[name])
        and all(_holds_text(item, {"field", "raw", "version"}) for item in row["collapsed"])
        and all(_holds_text(item, {"id", "symbol", "status"}) for item in row["replacements"])
    )
    if not shaped:
        raise refuse("row-fields", "a row field has the wrong shape")
    if row["taxon"] != TAXON:
        raise refuse("taxon", f"every row is scoped to taxon {TAXON}")
    gene = row["id"]
    prefix, _, local = gene.partition(":") if isinstance(gene, str) else ("", "", "")
    if prefix != "hgnc" or not is_positive_integer(local) or not parses(registry, "hgnc", local):
        raise refuse("malformed-id", f"{gene!r} is not a canonical hgnc identifier")
    try:
        refs.check_reference(gene, release, registry, vocabularies)
    except refs.RefsError as error:
        raise refuse("malformed-id", f"{gene!r} is not a reference at release {release}: {error.detail}") from error
    status = row["status"]
    if status not in STATUSES:
        raise refuse("unknown-status", f"unknown lifecycle status {status!r}")
    count = len(row["replacements"])
    if (status in ("approved", "withdrawn") and count) or (status == "merged" and count != 1) or (
            status == "split" and count < 2):
        raise refuse("cardinality", f"a {status} entry cannot have {count} replacements")
    retired_facts = any(row[name] for name in lists[:5]) or row["uniprot_raw"] is not None
    if source["role"] != _SOURCE_ROLE[status] or (status != "approved" and retired_facts):
        raise refuse("conflicting-state", f"a {status} entry cannot carry these facts from {source['role']!r}")
    for name in ("previous", "aliases", "ensembl", "ncbigene"):
        if not _strictly_sorted(row[name]):
            raise refuse("unsorted", f"{name} must be sorted and unique")
    if not _strictly_sorted([replacement["id"] for replacement in row["replacements"]]):
        raise refuse("unsorted", "replacements must be sorted and unique")
    for label in (*row["previous"], *row["aliases"]):
        if not parses(registry, "hgnc.symbol", label):
            raise refuse("non-canonical-key", f"the label {label!r} is not a canonical symbol")
    for key in row["ensembl"]:
        split = ensembl_gene(key.removeprefix("ensembl:"))
        if not key.startswith("ensembl:") or split is None or split[1] is not None or not parses(
                registry, "ensembl", split[0]):
            raise refuse("non-canonical-key", f"{key!r} is not an unversioned Ensembl gene key")
    for key in row["ncbigene"]:
        local = key.removeprefix("ncbigene:")
        if not key.startswith("ncbigene:") or not is_positive_integer(local) or not parses(
                registry, "ncbigene", local):
            raise refuse("non-canonical-key", f"{key!r} is not a canonical NCBI Gene key")


def _check_replacements(rows: Mapping[str, dict[str, Any]]) -> None:
    for gene, row in rows.items():
        for replacement in row["replacements"]:
            target = rows.get(replacement["id"])
            code = None
            if target is None:
                code = "dangling-replacement"
            elif replacement["status"] != target["status"]:
                code = "replacement-status-mismatch"
            elif replacement["symbol"] != target["symbol"]:
                code = "replacement-symbol-mismatch"
            if code is not None:
                raise CrosswalkError(code, f"the replacement {replacement['id']} does not agree with its row",
                                     table="rows", key=gene, positions=[row["source"]])


def _merge_paths(rows: Mapping[str, dict[str, Any]]) -> dict[str, MergePath]:
    """Follow single merges from each retired entry, refusing a path that returns to itself."""
    refuse_cycles(rows)
    paths: dict[str, MergePath] = {}
    for gene, row in rows.items():
        if row["status"] == "approved":
            continue
        edges: list[tuple[str, str]] = []
        node = row
        while node["status"] == "merged":
            target = node["replacements"][0]["id"]
            edges.append((node["id"], target))
            node = rows[target]
        paths[gene] = MergePath(tuple(edges), node["id"] if node["status"] == "approved" else None)
    return paths


def _check_exclusions(exclusions: list[dict[str, Any]], rows: Mapping[str, dict[str, Any]],
                      registry: refs.Registry) -> set[tuple[str, str]]:
    """Check each exclusion and return the (owner, raw) pairs that exclude an entry's own symbol."""
    def refuse(code: str, detail: str, number: int) -> CrosswalkError:
        return CrosswalkError(code, detail, table="exclusions", key=f"line {number}", positions=[{"line": number}])

    own_symbols: set[tuple[str, str]] = set()
    order = []
    for number, exclusion in enumerate(exclusions, start=1):
        shaped = set(exclusion) == set(_EXCLUSION_FIELDS) and all(
            type(exclusion[name]) is kind for name, kind in _EXCLUSION_FIELDS.items())
        if not shaped or exclusion["reason"] not in _EXCLUSION_REASONS:
            raise refuse("exclusion-fields", f"an exclusion holds exactly {sorted(_EXCLUSION_FIELDS)}", number)
        owner = rows.get(exclusion["owner"])
        if owner is None or owner["source"] != {"role": exclusion["role"], "record": exclusion["record"]}:
            raise refuse("exclusion-owner", "an exclusion names the row and source record it was read from", number)
        raw, field = exclusion["raw"], exclusion["field"]
        if exclusion["reason"] == "label-outside-grammar":
            still_excluded = not parses(registry, "hgnc.symbol", raw)
        elif field == "ensembl_gene_id":
            still_excluded = ensembl_gene(raw) is None or not parses(registry, "ensembl", raw)
        else:
            still_excluded = not (is_positive_integer(raw) and parses(registry, "ncbigene", raw))
        if not still_excluded:
            raise refuse("exclusion-parses", f"{raw!r} parses under the pinned registry, so it cannot be excluded",
                         number)
        if field == "symbol":
            own_symbols.add((exclusion["owner"], raw))
        order.append((exclusion["role"], exclusion["record"], field, exclusion["position"]))
    if not _strictly_sorted(order):
        raise CrosswalkError("unsorted", "exclusions must be sorted by source and position", table="exclusions")
    return own_symbols


def load_genes(root: Path, *, expected: str, registry: refs.Registry | None = None) -> GeneIndex:
    """Load the gene crosswalk staged under `root` and return its index.

    `expected` is the dataset address the job pinned. The identity, manifest, digests, counts, sort
    order, canonical spelling, release agreement, lifecycle states and replacement paths are all
    checked before anything is returned; a failure names the table, key and source positions.
    """
    registry = registry or refs.Registry.default()
    files = {name: _read(root, name) for name in (EXCLUSIONS_NAME, MANIFEST_NAME, ROWS_NAME)}
    address = dataset_address(digest_of(data) for data in files.values())
    if address != expected:
        raise CrosswalkError("identity", f"the staged crosswalk is {address}, not the pinned {expected}",
                             table="manifest")
    documents = decode_lines(files[MANIFEST_NAME], table="manifest")
    if len(documents) != 1:
        raise CrosswalkError("schema", "the manifest is one record", table="manifest")
    manifest = documents[0]
    _check_manifest(manifest, files, registry)
    release = manifest["releases"]["hgnc"]
    try:
        vocabularies = refs.parse_vocabularies(manifest["vocabularies"], registry)
    except refs.RefsError as error:
        raise CrosswalkError("release-disagreement", error.detail, table="manifest") from error

    rows: dict[str, dict[str, Any]] = {}
    previous_id = ""
    for line, row in enumerate(decode_lines(files[ROWS_NAME], table="rows"), start=1):
        _check_row(row, line, release, registry, vocabularies)
        gene = row["id"]
        if gene in rows or gene < previous_id:
            raise CrosswalkError("duplicate-key" if gene in rows else "unsorted",
                                 "rows are sorted by canonical id, each once", table="rows", key=gene,
                                 positions=[row["source"]])
        rows[gene] = row
        previous_id = gene
    _check_replacements(rows)
    merges = _merge_paths(rows)
    exclusions = decode_lines(files[EXCLUSIONS_NAME], table="exclusions")
    excluded_symbols = _check_exclusions(exclusions, rows, registry)
    statuses = [row["status"] for row in rows.values()]
    counts = manifest["counts"]
    counted = (
        counts["rows"] == len(rows)
        and counts["exclusions"] == len(exclusions)
        and counts["complete"]["records"] == statuses.count("approved")
        and counts["withdrawn"]["by_status"] == {name: statuses.count(name) for name in ("merged", "split",
                                                                                         "withdrawn")}
    )
    if not counted:
        raise CrosswalkError("count-mismatch", "the manifest counts do not match the rows and exclusions",
                             table="manifest")

    symbols: dict[str, list[SymbolHit]] = {}
    ensembl: dict[str, list[str]] = {}
    ncbigene: dict[str, list[str]] = {}
    for gene, row in rows.items():
        if parses(registry, "hgnc.symbol", row["symbol"]):
            field = "symbol" if row["status"] == "approved" else "withdrawn_symbol"
            symbols.setdefault(row["symbol"], []).append(SymbolHit(gene, field))
        elif (gene, row["symbol"]) not in excluded_symbols:
            raise CrosswalkError("unexcluded-label", f"the label {row['symbol']!r} is outside the grammar and "
                                 "has no exclusion", table="rows", key=gene, positions=[row["source"]])
        for field, name in (("prev_symbol", "previous"), ("alias_symbol", "aliases")):
            for label in row[name]:
                symbols.setdefault(label, []).append(SymbolHit(gene, field))
        for key in row["ensembl"]:
            ensembl.setdefault(key, []).append(gene)
        for key in row["ncbigene"]:
            ncbigene.setdefault(key, []).append(gene)
    return GeneIndex(
        address=address,
        rules=manifest["rules"],
        releases=MappingProxyType(dict(manifest["releases"])),
        registry=registry,
        registry_fingerprints=(manifest["registry"]["fingerprint"], registry.fingerprint),
        vocabularies=MappingProxyType(vocabularies),
        rows=MappingProxyType({gene: _freeze(row) for gene, row in rows.items()}),
        symbols=MappingProxyType({label: tuple(hits) for label, hits in symbols.items()}),
        ensembl=MappingProxyType({key: tuple(genes) for key, genes in ensembl.items()}),
        ncbigene=MappingProxyType({key: tuple(genes) for key, genes in ncbigene.items()}),
        merges=MappingProxyType(merges),
    )
