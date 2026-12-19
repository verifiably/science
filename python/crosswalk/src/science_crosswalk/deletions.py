"""Explain missed UniProt accessions from the held deletion lists: a second job over a mapping record."""
from __future__ import annotations

from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any

import refs

from science_crosswalk.canonical import dataset_address, digest_of_file, read_lines
from science_crosswalk.errors import CrosswalkError
from science_crosswalk.mapping import write_mapping
from science_crosswalk.staged import refuse_unlisted
from science_crosswalk.table import MAPPING_NAME
from science_crosswalk.uniprot.accession_lists import scan_deleted
from science_crosswalk.uniprot.package import read_deletions

__all__ = ["EXPLAINED_NAME", "eligible_misses", "explain", "explain_misses"]

EXPLAINED_NAME = "explained/mapping.jsonl"
NOT_CONSULTED = "deletion-not-consulted"
DELETED = "deleted-accession"
ABSENT = "absent-from-human-index-and-deletion-lists"
_PARAMETERS = ("mapping_dataset", "deletions_dataset", "uniprot_release")


def _is_miss(line: Mapping[str, Any], part: Mapping[str, Any]) -> bool:
    """Whether a part is a valid bare UniProt accession the protein crosswalk did not hold. Isoforms,
    Ensembl and RefSeq keys, genes, ambiguous hits and policy rejections are never checked."""
    return (line.get("tier") == "protein" and line.get("prefix") == "uniprot"
            and part.get("outcome") == "not-found" and part.get("reasons") == [NOT_CONSULTED])


def eligible_misses(lines: Iterable[Mapping[str, Any]]) -> list[str]:
    """The distinct accessions of a mapping that the deletion lists can explain, in the order they
    first occur. An empty answer means the explanation job is not needed and must not be submitted."""
    misses: dict[str, None] = {}
    for line in lines:
        for part in line["parts"]:
            if _is_miss(line, part):
                misses.setdefault(part["key"].removeprefix("uniprot:"))
    return list(misses)


def explain(miss: Mapping[str, Any], checked_evidence: Mapping[str, Any]) -> dict[str, Any]:
    """One missed accession, explained from deletion lists that were read to their end.

    `miss` is a mapping part with outcome `not-found` and reason `deletion-not-consulted`.
    `checked_evidence` gives the `release` of the lists, the `lists` that were read (their roles)
    and the `hits` for this accession, each a role and a record number. A hit makes the part
    `withdrawn`, status `deleted`, reason `deleted-accession`: a deletion is global, its historical
    taxon is unknown and it has no replacement. With no hit the part stays `not-found`, now for the
    reason `absent-from-human-index-and-deletion-lists`. Either way the part keeps what it said
    before under `deletion.prior`, and stays rejected.
    """
    if miss.get("outcome") != "not-found" or miss.get("reasons") != [NOT_CONSULTED]:
        raise CrosswalkError("not-a-miss", "only a part the lookup left as deletion-not-consulted is explained",
                             table="mapping", key=str(miss.get("key")))
    hits = [dict(hit) for hit in checked_evidence["hits"]]
    explained = dict(miss)
    explained["deletion"] = {
        "release": checked_evidence["release"], "lists": list(checked_evidence["lists"]), "scope": "global",
        "taxon": None, "prior": {"outcome": miss["outcome"], "reasons": list(miss["reasons"])},
    }
    if hits:
        explained.update(outcome="withdrawn", status="deleted", reasons=[DELETED], evidence=[
            {"role": hit["role"], "record": hit["record"], "row_key": miss["key"], "field": "accession"}
            for hit in hits])
    else:
        explained["reasons"] = [ABSENT]
    return explained


def explain_misses(inputs: Path, out: Path, parameters: Mapping[str, str], *,
                   registry: refs.Registry | None = None) -> dict[str, Any]:
    """Explain the missed accessions of the mapping staged under `inputs` and write
    `explained/mapping.jsonl` under `out`.

    `inputs` holds `mapping.jsonl` (the mapping record M) and the deletion package D, and nothing
    else. `parameters` are the job's string bindings: `mapping_dataset` and `deletions_dataset`
    (the two pinned addresses) and `uniprot_release`, which must be the release of D and of the
    protein crosswalk every protein line of M was read from.

    Each deletion list is read once and both are finished before any line is written; a list that
    is missing, damaged or of another release aborts the job. Every line of M is written again in
    order with the two addresses and the checked release under `explained`. Only the missed
    accessions change. M itself is never edited. A mapping with nothing to explain is refused:
    such a job is not needed. Returns the counts, byte length and digest of the new record.
    """
    unknown = sorted(set(parameters) - set(_PARAMETERS))
    missing = [name for name in _PARAMETERS if name not in parameters]
    if unknown or missing:
        raise CrosswalkError("parameters", f"unknown parameters {unknown}; missing parameters {missing}",
                             table="deletions")
    release = parameters["uniprot_release"]
    registry = registry or refs.Registry.default()
    mapping = inputs / MAPPING_NAME
    if dataset_address([digest_of_file(mapping, table="mapping")]) != parameters["mapping_dataset"]:
        raise CrosswalkError("input-identity", f"the staged {MAPPING_NAME} is not the pinned "
                             f"{parameters['mapping_dataset']}", table="mapping")
    source = read_deletions(inputs)
    if source.address != parameters["deletions_dataset"]:
        raise CrosswalkError("input-identity", f"the staged deletion package is {source.address}, not the pinned "
                             f"{parameters['deletions_dataset']}", table="source")
    refuse_unlisted(inputs, [MAPPING_NAME, *source.resources])
    if source.release != release:
        raise CrosswalkError("release-mismatch", f"the deletion lists are release {source.release}, not {release}",
                             table="source")

    lines = read_lines(mapping, table="mapping")
    for number, line in enumerate(lines):
        parts = line.get("parts")
        if not isinstance(parts, list) or not all(isinstance(part, dict) for part in parts):
            raise CrosswalkError("mapping-input", "a mapping line holds a list of parts", table="mapping",
                                 positions=(number,))
        if line.get("tier") == "protein" and (line.get("releases") or {}).get("uniprot") != release:
            raise CrosswalkError("release-mismatch", f"the mapping was read from another UniProt release than "
                                 f"{release}", table="mapping", positions=(number,))
    wanted = eligible_misses(lines)
    if not wanted:
        raise CrosswalkError("no-eligible-miss", "the mapping has no missed bare UniProt accession to explain; "
                             "this job is not needed", table="mapping")

    compression = {entry["role"]: entry["compression"] for entry in source.files}
    scans = {role: scan_deleted(path, role, compressed=compression[role] == "gzip", release=release,
                                pattern=registry.scheme("uniprot").pattern, wanted=frozenset(wanted))
             for role, path in source.lists}
    provenance = {"mapping": parameters["mapping_dataset"], "deletions": source.address, "release": release}
    tallies = {"misses": 0, "deleted": 0, "absent": 0}

    def explained(line: dict[str, Any]) -> dict[str, Any]:
        parts = []
        for part in line["parts"]:
            if _is_miss(line, part):
                accession = part["key"].removeprefix("uniprot:")
                part = explain(part, {
                    "release": release, "lists": list(scans),
                    "hits": [{"role": role, "record": record} for role, scan in scans.items()
                             for record in scan.hits.get(accession, ())]})
                tallies["misses"] += 1
                tallies["deleted" if part["outcome"] == "withdrawn" else "absent"] += 1
            parts.append(part)
        changed = {**line, "parts": parts, "explained": provenance}
        if parts != line["parts"]:
            # A protein line has one part, and inherits its result and its reason.
            changed["outcome"] = parts[0]["outcome"]
            changed["reasons"] = [parts[0]["reasons"][0] if reason == NOT_CONSULTED else reason
                                  for reason in line["reasons"]]
        return changed

    written = write_mapping(out / EXPLAINED_NAME, (explained(line) for line in lines), occurrences=len(lines))
    return {**written, **tallies, "distinct": len(wanted),
            "listed": {role: scan.listed for role, scan in scans.items()}}
