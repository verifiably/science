"""Load a protein crosswalk P: repeat every structural check, then expose an immutable index."""
from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from types import MappingProxyType
from typing import Any

import refs

from science_crosswalk.canonical import dataset_address, decode_lines, digest_of
from science_crosswalk.errors import CrosswalkError
from science_crosswalk.genes.build import RULES_VERSION
from science_crosswalk.genes.index import STATUSES, GeneIndex
from science_crosswalk.genes.keys import TAXON, is_positive_integer, parses, scheme_records
from science_crosswalk.proteins.build import (
    CROSS_REFERENCES,
    EXCLUSIONS_NAME,
    GENE_TYPE,
    LINKS_NAME,
    MANIFEST_NAME,
    PROTEIN_FILES,
    PROTEINS_SCHEMA,
    ROWS_NAME,
)
from science_crosswalk.proteins.keys import PROTEIN_SCHEMES, source_gene

__all__ = ["ProteinIndex", "check_gene_endpoints", "load_proteins"]

KINDS = {"primary": "uniprot", "isoform": "uniprot.isoform", "secondary": "uniprot"}
SCOPES = ("human-index", "outside-human-index")
_MANIFEST_FIELDS = frozenset({
    "schema", "rules", "taxon", "inputs", "source", "genes", "releases", "coverage", "registry", "vocabularies",
    "builder", "counts", "files",
})
# Every value the checks below read, by its place in the manifest.
_MANIFEST_VALUES: tuple[tuple[str, type], ...] = (
    ("inputs.gene_crosswalk", str),
    ("source.files", list),
    ("genes.address", str),
    ("genes.releases", dict),
    ("genes.releases.hgnc", str),
    ("releases.uniprot", str),
    ("releases.uniprot_date", str),
    ("vocabularies", dict),
    ("registry.fingerprint", str),
    ("registry.schemes", dict),
    ("counts.rows", int),
    ("counts.by_kind", dict),
    ("counts.links", int),
    ("counts.exclusions", int),
)
_ROW_FIELDS = frozenset({"taxon", "id", "kind", "name", "parent", "ensembl", "refseq", "targets", "source"})
_LINK_FIELDS = frozenset({"protein", "gene", "status", "symbol", "gene_source", "uniprot", "hgnc"})
_EXCLUSION_FIELDS = {"role": str, "record": int, "owner": str, "field": str, "position": int, "raw": str, "reason": str}
# Each exclusion reason, with the source role and the fields it arises in.
_EXCLUSION_REASONS: dict[str, tuple[str, tuple[str, ...]]] = {
    "cross-reference-outside-grammar": ("idmapping", tuple(CROSS_REFERENCES)),
    "gene-endpoint-outside-grammar": ("idmapping", (GENE_TYPE,)),
    "gene-endpoint-unknown": ("idmapping", (GENE_TYPE,)),
    "protein-endpoint-outside-grammar": ("complete", ("uniprot_ids",)),
    "protein-endpoint-secondary": ("complete", ("uniprot_ids",)),
    "protein-endpoint-unknown": ("complete", ("uniprot_ids",)),
}
_KEY_CLASSES: dict[str, Callable[[str], tuple[str, str | None] | None]] = {
    prefix: classed for prefix, classed in CROSS_REFERENCES.values()}


@dataclass(frozen=True)
class ProteinIndex:
    """A validated protein crosswalk. The resolver reads only this; it holds no path and opens no file.

    `rows` holds every primary, isoform and secondary row by its id. `keys` gives, for each Ensembl
    protein or RefSeq protein key exactly as the source spells it, the entities it names, each with
    the idmapping field and record numbers that say so; `spellings` gives the keys held under each
    unversioned base. `links` gives a protein's gene links.
    """

    address: str
    rules: int
    releases: Mapping[str, str]
    genes: Mapping[str, Any]
    registry: refs.Registry
    registry_fingerprints: tuple[str, str]
    vocabularies: Mapping[str, refs.Vocabulary]
    rows: Mapping[str, Mapping[str, Any]]
    keys: Mapping[str, tuple[tuple[str, str, tuple[int, ...]], ...]]
    spellings: Mapping[str, tuple[str, ...]]
    links: Mapping[str, tuple[Mapping[str, Any], ...]]


def _frozen_row(row: dict[str, Any]) -> Mapping[str, Any]:
    """A row as the index holds it. Its cross-reference facts live in `keys`, by key."""
    return MappingProxyType({
        "id": row["id"], "kind": row["kind"], "name": row["name"], "parent": row["parent"],
        "source": MappingProxyType(row["source"]),
        "targets": tuple(MappingProxyType({**target, "records": tuple(target["records"])})
                         for target in row["targets"]),
    })


def _frozen_link(link: dict[str, Any]) -> Mapping[str, Any]:
    return MappingProxyType({
        **link, "gene_source": MappingProxyType(link["gene_source"]), "uniprot": tuple(link["uniprot"]),
        "hgnc": tuple(MappingProxyType(cell) for cell in link["hgnc"]),
    })


def _read(root: Path, name: str) -> bytes:
    try:
        return (root / name).read_bytes()
    except OSError as error:
        raise CrosswalkError("unreadable", f"{name}: {error.strerror}", table="manifest", key=name) from error


def _strictly_sorted(values: list[Any]) -> bool:
    return all(first < second for first, second in pairwise(values))


def _records(value: object) -> bool:
    """Whether `value` is a non-empty, strictly increasing list of record numbers."""
    return (isinstance(value, list) and bool(value) and all(type(record) is int and record >= 1 for record in value)
            and _strictly_sorted(value))


def _source(value: object, role: str) -> bool:
    return (isinstance(value, dict) and set(value) == {"role", "record"} and value["role"] == role
            and type(value["record"]) is int and value["record"] >= 1)


def _check_manifest(manifest: dict[str, Any], files: Mapping[str, bytes], registry: refs.Registry) -> None:
    def refuse(code: str, detail: str, key: str | None = None) -> CrosswalkError:
        return CrosswalkError(code, detail, table="manifest", key=key)

    if set(manifest) != _MANIFEST_FIELDS or manifest["schema"] != PROTEINS_SCHEMA:
        raise refuse("schema", f"the manifest must follow {PROTEINS_SCHEMA}")
    if manifest["rules"] != RULES_VERSION:
        raise refuse("rules-version", f"this reader applies rules {RULES_VERSION}, not {manifest['rules']!r}")
    if manifest["taxon"] != TAXON:
        raise refuse("taxon", f"the crosswalk must be for taxon {TAXON}")
    for place, kind in _MANIFEST_VALUES:
        value: Any = manifest
        for name in place.split("."):
            value = value.get(name) if isinstance(value, dict) else None
        if type(value) is not kind:
            raise refuse("schema", f"the manifest lacks this value or holds another type than {kind.__name__}", place)
    for position, entry in enumerate(manifest["source"]["files"]):
        if not isinstance(entry, dict) or not all(isinstance(entry.get(name), str) for name in ("role", "release")):
            raise refuse("schema", "a source file entry names its role and its release", f"source.files[{position}]")
    listed = manifest["files"]
    names = [EXCLUSIONS_NAME, LINKS_NAME, ROWS_NAME]
    if not isinstance(listed, list) or [entry.get("name") if isinstance(entry, dict) else None
                                        for entry in listed] != names:
        raise refuse("schema", "the manifest lists its three sibling data files by name", "files")
    for entry in listed:
        data = files[entry["name"]]
        observed = {"name": entry["name"], "bytes": len(data), "sha256": digest_of(data),
                    "records": data.count(b"\n")}
        if entry != observed:
            raise refuse("file-digest", "a data file does not match its manifest entry", entry["name"])
    release = manifest["releases"]["uniprot"]
    declared = {"hgnc": {"issuer": "external", "release": manifest["genes"]["releases"]["hgnc"]},
                "uniprot": {"issuer": "external", "release": release},
                "uniprot.isoform": {"issuer": "external", "release": release}}
    agreed = (
        set(manifest["releases"]) == {"uniprot", "uniprot_date"}
        and manifest["vocabularies"] == declared
        and {entry["release"] for entry in manifest["source"]["files"]} == {release}
        and manifest["inputs"]["gene_crosswalk"] == manifest["genes"]["address"]
    )
    if not agreed:
        raise refuse("release-disagreement", "the releases, vocabulary declarations, source releases and gene "
                     "crosswalk pins do not agree")
    if manifest["registry"]["schemes"] != scheme_records(registry, PROTEIN_SCHEMES):
        raise refuse("registry-mismatch", "the pinned registry defines a protein scheme differently from the one "
                     "this crosswalk was built under; rebuild it under the pinned registry")


def _check_row(row: dict[str, Any], line: int, release: str, registry: refs.Registry,
               vocabularies: Mapping[str, refs.Vocabulary]) -> None:
    def refuse(code: str, detail: str) -> CrosswalkError:
        source = row.get("source")
        positions = [source if isinstance(source, dict) else {"line": line}]
        return CrosswalkError(code, detail, table="rows", key=str(row.get("id", f"line {line}")),
                              positions=positions)

    if set(row) != _ROW_FIELDS:
        raise refuse("row-fields", f"a row holds exactly {sorted(_ROW_FIELDS)}")
    kind, identity = row["kind"], row["id"]
    if not isinstance(kind, str) or kind not in KINDS:
        raise refuse("unknown-status", f"unknown row kind {kind!r}")
    role = "secondary" if kind == "secondary" else "idmapping"
    shaped = (
        isinstance(identity, str) and _source(row["source"], role)
        and all(isinstance(row[name], list) for name in ("ensembl", "refseq", "targets"))
        and all(isinstance(fact, dict) and set(fact) == {"key", "records"} and isinstance(fact["key"], str)
                and _records(fact["records"]) for name in ("ensembl", "refseq") for fact in row[name])
        and all(isinstance(target, dict) and set(target) == {"id", "scope", "records"}
                and isinstance(target["id"], str) and _records(target["records"]) for target in row["targets"])
    )
    if not shaped:
        raise refuse("row-fields", "a row field has the wrong shape")
    if row["taxon"] != TAXON:
        raise refuse("taxon", f"every row is scoped to taxon {TAXON}")
    prefix, _, local = identity.partition(":")
    try:
        canonical = prefix == KINDS[kind] and str(refs.check_reference(identity, release, registry,
                                                                        vocabularies)) == identity
    except refs.RefsError as error:
        raise refuse("malformed-id", f"{identity!r} is not a reference at release {release}: {error.detail}") from error
    if not canonical:
        raise refuse("malformed-id", f"{identity!r} is not a canonical {KINDS[kind]} identifier")
    name, parent = row["name"], row["parent"]
    state = {
        "primary": isinstance(name, str) and name != "" and parent is None and not row["targets"],
        "isoform": name is None and parent == f"uniprot:{local.partition('-')[0]}" and not row["targets"],
        "secondary": name is None and parent is None and bool(row["targets"]) and not row["ensembl"]
        and not row["refseq"],
    }[kind]
    if not state:
        raise refuse("conflicting-state", f"a {kind} row cannot carry these facts")
    for prefix, classed in _KEY_CLASSES.items():
        keys = [fact["key"] for fact in row[prefix]]
        if not _strictly_sorted(keys):
            raise refuse("unsorted", f"{prefix} keys must be sorted and unique")
        for key in keys:
            local = key.removeprefix(f"{prefix}:")
            if not key.startswith(f"{prefix}:") or classed(local) is None or not parses(registry, prefix, local):
                raise refuse("non-canonical-key", f"{key!r} is not a canonical {prefix} protein key")
    targets = [target["id"] for target in row["targets"]]
    if not _strictly_sorted(targets):
        raise refuse("unsorted", "targets must be sorted and unique")
    for target in row["targets"]:
        accession = target["id"].removeprefix("uniprot:")
        if not target["id"].startswith("uniprot:") or not parses(registry, "uniprot", accession):
            raise refuse("malformed-id", f"the primary {target['id']!r} is not a canonical uniprot identifier")
        if target["scope"] not in SCOPES or target["id"] == identity:
            raise refuse("conflicting-state", "a target is scoped to the human index or outside it, and is never "
                         "the secondary itself")


def _check_relations(rows: Mapping[str, dict[str, Any]]) -> None:
    """The checks that need every row: an isoform's parent is a primary row, and a secondary's targets
    are scoped by whether they are primary rows, at least one of them being so."""
    for identity, row in rows.items():
        refusal = None
        if row["kind"] == "isoform" and rows.get(row["parent"], {}).get("kind") != "primary":
            refusal = ("missing-parent", f"the parent {row['parent']} is not a primary row")
        elif row["kind"] == "secondary":
            scopes = []
            for target in row["targets"]:
                held = rows.get(target["id"])
                if held is not None and held["kind"] != "primary":
                    refusal = ("conflicting-state", f"the target {target['id']} is not a primary entry")
                elif (held is not None) != (target["scope"] == "human-index"):
                    refusal = ("conflicting-state", f"the scope of {target['id']} disagrees with the rows")
                scopes.append(target["scope"])
            if refusal is None and "human-index" not in scopes:
                refusal = ("conflicting-state", "a kept secondary has a primary in the human index")
        if refusal is not None:
            raise CrosswalkError(*refusal, table="rows", key=identity, positions=[row["source"]])


def _check_link(link: dict[str, Any], line: int, rows: Mapping[str, dict[str, Any]], gene_release: str,
                registry: refs.Registry, vocabularies: Mapping[str, refs.Vocabulary]) -> None:
    def refuse(code: str, detail: str) -> CrosswalkError:
        return CrosswalkError(code, detail, table="links", key=f"line {line}", positions=[{"line": line}])

    if set(link) != _LINK_FIELDS:
        raise refuse("link-fields", f"a link holds exactly {sorted(_LINK_FIELDS)}")
    shaped = (
        isinstance(link["protein"], str) and isinstance(link["gene"], str)
        and isinstance(link["symbol"], str) and link["symbol"] != ""
        and isinstance(link["gene_source"], dict) and set(link["gene_source"]) == {"role", "record"}
        and isinstance(link["gene_source"]["role"], str) and type(link["gene_source"]["record"]) is int
        and (link["uniprot"] == [] or _records(link["uniprot"]))
        and isinstance(link["hgnc"], list)
        and all(isinstance(cell, dict) and set(cell) == {"record", "position"} and type(cell["record"]) is int
                and type(cell["position"]) is int and cell["record"] >= 1 and cell["position"] >= 0
                for cell in link["hgnc"])
        and _strictly_sorted([(cell["record"], cell["position"]) for cell in link["hgnc"]])
        and bool(link["uniprot"] or link["hgnc"])
    )
    if not shaped:
        raise refuse("link-fields", "a link field has the wrong shape, or neither authority states the link")
    if rows.get(link["protein"], {}).get("kind") not in ("primary", "isoform"):
        raise refuse("link-endpoint", f"the protein {link['protein']!r} is not a primary or isoform row")
    gene = link["gene"]
    local = gene.removeprefix("hgnc:")
    try:
        canonical = gene.startswith("hgnc:") and is_positive_integer(local) and str(
            refs.check_reference(gene, gene_release, registry, vocabularies)) == gene
    except refs.RefsError as error:
        raise refuse("link-endpoint", f"{gene!r} is not a reference at release {gene_release}: {error.detail}") from error
    if not canonical:
        raise refuse("link-endpoint", f"the gene {gene!r} is not a canonical hgnc identifier")
    if link["status"] not in STATUSES:
        raise refuse("unknown-status", f"unknown lifecycle status {link['status']!r}")


def _excluded_as_stated(exclusion: dict[str, Any], rows: Mapping[str, dict[str, Any]], endpoints: Mapping[str, Any],
                        registry: refs.Registry) -> bool:
    """Whether the excluded value is still excluded, for the reason given, under the pinned registry
    and beside the rows and links of this crosswalk."""
    reason, raw = exclusion["reason"], exclusion["raw"]
    if reason == "cross-reference-outside-grammar":
        return not parses(registry, CROSS_REFERENCES[exclusion["field"]][0], raw)
    if reason.startswith("gene-endpoint-"):
        gene = source_gene(raw, registry)
        return gene is None if reason == "gene-endpoint-outside-grammar" else gene is not None and gene not in endpoints
    if not parses(registry, "uniprot", raw):
        return reason == "protein-endpoint-outside-grammar"
    held = rows.get(f"uniprot:{raw}", {}).get("kind")
    return {"protein-endpoint-secondary": held == "secondary", "protein-endpoint-unknown": held is None}.get(
        reason, False)


def _check_exclusions(exclusions: list[dict[str, Any]], rows: Mapping[str, dict[str, Any]],
                      endpoints: Mapping[str, Any], registry: refs.Registry) -> None:
    def refuse(code: str, detail: str, number: int) -> CrosswalkError:
        return CrosswalkError(code, detail, table="exclusions", key=f"line {number}", positions=[{"line": number}])

    order = []
    for number, exclusion in enumerate(exclusions, start=1):
        shaped = set(exclusion) == set(_EXCLUSION_FIELDS) and all(
            type(exclusion[name]) is kind for name, kind in _EXCLUSION_FIELDS.items())
        if not shaped or exclusion["reason"] not in _EXCLUSION_REASONS:
            raise refuse("exclusion-fields", f"an exclusion holds exactly {sorted(_EXCLUSION_FIELDS)}", number)
        role, fields = _EXCLUSION_REASONS[exclusion["reason"]]
        if exclusion["role"] != role or exclusion["field"] not in fields:
            raise refuse("exclusion-fields", f"the reason {exclusion['reason']} belongs to {role} {list(fields)}",
                         number)
        owner = exclusion["owner"]
        owned = (rows.get(owner, {}).get("kind") in ("primary", "isoform") if role == "idmapping"
                 else owner.startswith("hgnc:") and source_gene("HGNC:" + owner[5:], registry) == owner)
        if not owned:
            raise refuse("exclusion-owner", "an exclusion names the entry its source record belongs to", number)
        if not _excluded_as_stated(exclusion, rows, endpoints, registry):
            raise refuse("exclusion-parses", f"{exclusion['raw']!r} is not excluded for the reason given under the "
                         "pinned registry", number)
        order.append((role, exclusion["record"], exclusion["field"], exclusion["position"]))
    if not _strictly_sorted(order):
        raise CrosswalkError("unsorted", "exclusions must be sorted by source and position", table="exclusions")


def load_proteins(root: Path, *, expected: str, registry: refs.Registry | None = None) -> ProteinIndex:
    """Load the protein crosswalk staged under `root` and return its index.

    `expected` is the dataset address the job pinned. The identity, manifest, digests, counts, sort
    order, canonical spelling, release agreement, row kinds, isoform parents, secondary targets and
    link endpoints are all checked before anything is returned; a failure names the table, key and
    source positions. The gene endpoints are checked as P records them: `check_gene_endpoints`
    compares them with a loaded G.
    """
    registry = registry or refs.Registry.default()
    files = {name: _read(root, name) for name in sorted(PROTEIN_FILES)}
    address = dataset_address(digest_of(data) for data in files.values())
    if address != expected:
        raise CrosswalkError("identity", f"the staged crosswalk is {address}, not the pinned {expected}",
                             table="manifest")
    documents = decode_lines(files[MANIFEST_NAME], table="manifest")
    if len(documents) != 1:
        raise CrosswalkError("schema", "the manifest is one record", table="manifest")
    manifest = documents[0]
    _check_manifest(manifest, files, registry)
    release, gene_release = manifest["releases"]["uniprot"], manifest["genes"]["releases"]["hgnc"]
    try:
        vocabularies = refs.parse_vocabularies(manifest["vocabularies"], registry)
    except refs.RefsError as error:
        raise CrosswalkError("release-disagreement", error.detail, table="manifest") from error

    rows: dict[str, dict[str, Any]] = {}
    previous = ""
    for line, row in enumerate(decode_lines(files[ROWS_NAME], table="rows"), start=1):
        _check_row(row, line, release, registry, vocabularies)
        identity = row["id"]
        if identity in rows or identity < previous:
            raise CrosswalkError("duplicate-key" if identity in rows else "unsorted",
                                 "rows are sorted by canonical id, each once", table="rows", key=identity,
                                 positions=[row["source"]])
        rows[identity] = row
        previous = identity
    _check_relations(rows)

    links: dict[str, list[dict[str, Any]]] = {}
    endpoints: dict[str, tuple[Any, ...]] = {}
    edges = []
    link_rows = decode_lines(files[LINKS_NAME], table="links")
    for line, link in enumerate(link_rows, start=1):
        _check_link(link, line, rows, gene_release, registry, vocabularies)
        record = (link["status"], link["symbol"], link["gene_source"]["role"], link["gene_source"]["record"])
        if endpoints.setdefault(link["gene"], record) != record:
            raise CrosswalkError("conflicting-state", "two links record one gene endpoint differently",
                                 table="links", key=link["gene"], positions=[{"line": line}])
        edges.append((link["protein"], link["gene"]))
        links.setdefault(link["protein"], []).append(link)
    if not _strictly_sorted(edges):
        raise CrosswalkError("unsorted", "links are sorted by their endpoints, each pair once", table="links")
    exclusions = decode_lines(files[EXCLUSIONS_NAME], table="exclusions")
    _check_exclusions(exclusions, rows, endpoints, registry)

    kinds = [row["kind"] for row in rows.values()]
    counts = manifest["counts"]
    counted = (
        counts["rows"] == len(rows)
        and counts["by_kind"] == {kind: kinds.count(kind) for kind in ("isoform", "primary", "secondary")}
        and counts["links"] == len(link_rows)
        and counts["exclusions"] == len(exclusions)
    )
    if not counted:
        raise CrosswalkError("count-mismatch", "the manifest counts do not match the rows, links and exclusions",
                             table="manifest")

    keys: dict[str, list[tuple[str, str, tuple[int, ...]]]] = {}
    spellings: dict[str, list[str]] = {}
    for identity, row in rows.items():
        for prefix, field in (("ensembl", "Ensembl_PRO"), ("refseq", "RefSeq")):
            for fact in row[prefix]:
                if fact["key"] not in keys:
                    spellings.setdefault(fact["key"].partition(".")[0], []).append(fact["key"])
                keys.setdefault(fact["key"], []).append((identity, field, tuple(fact["records"])))
    return ProteinIndex(
        address=address,
        rules=manifest["rules"],
        releases=MappingProxyType(dict(manifest["releases"])),
        genes=MappingProxyType({**manifest["genes"], "releases": MappingProxyType(dict(manifest["genes"]["releases"]))}),
        registry=registry,
        registry_fingerprints=(manifest["registry"]["fingerprint"], registry.fingerprint),
        vocabularies=MappingProxyType(vocabularies),
        rows=MappingProxyType({identity: _frozen_row(row) for identity, row in rows.items()}),
        keys=MappingProxyType({key: tuple(named) for key, named in keys.items()}),
        spellings=MappingProxyType({base: tuple(sorted(held)) for base, held in spellings.items()}),
        links=MappingProxyType({protein: tuple(_frozen_link(link) for link in held)
                                for protein, held in links.items()}),
    )


def check_gene_endpoints(proteins: ProteinIndex, genes: GeneIndex) -> None:
    """Refuse a job that joins P with any gene crosswalk but the one P was built against, or whose
    links record a gene endpoint differently from that crosswalk's own row."""
    if genes.address != proteins.genes["address"]:
        raise CrosswalkError("gene-crosswalk-mismatch", f"the protein crosswalk was built against "
                             f"{proteins.genes['address']}, not the pinned {genes.address}", table="manifest")
    for protein, held in proteins.links.items():
        for link in held:
            row = genes.rows.get(link["gene"])
            if row is None or (row["status"], row["symbol"], dict(row["source"])) != (
                    link["status"], link["symbol"], dict(link["gene_source"])):
                raise CrosswalkError("link-endpoint", f"the link to {link['gene']} does not agree with the gene "
                                     "crosswalk's row", table="links", key=protein)
