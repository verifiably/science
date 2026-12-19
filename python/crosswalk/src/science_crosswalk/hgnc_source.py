"""The held HGNC package H: its source manifest, its inventory and the two source tables."""
from __future__ import annotations

import csv
import io
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from science_crosswalk.canonical import dataset_address, digest_of
from science_crosswalk.errors import CrosswalkError

__all__ = [
    "ApprovedRecord",
    "HgncSource",
    "RetiredRecord",
    "SourceEntry",
    "WrittenSource",
    "parse_complete",
    "parse_withdrawn",
    "read_source",
    "write_source_manifest",
]

SOURCE_SCHEMA = "science-crosswalk/source/1"
AUTHORITY = "hgnc"
MANIFEST_PATH = "hgnc/source.json"
SCOPE = "taxon:9606"
FORMATS = {"complete": "hgnc-complete-tsv/1", "withdrawn": "hgnc-withdrawn-tsv/1"}
COMPLETE_REQUIRED = ("hgnc_id", "symbol", "status", "alias_symbol", "prev_symbol", "entrez_id", "ensembl_gene_id",
                     "uniprot_ids")
WITHDRAWN_COLUMNS = ("HGNC_ID", "STATUS", "WITHDRAWN_SYMBOL", "MERGED_INTO_REPORT(S) (i.e HGNC_ID|SYMBOL|STATUS)")

_DATE_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
_DIGEST_RE = re.compile(r"sha256:[0-9a-f]{64}")
_FILE_FIELDS = frozenset({"role", "path", "source", "date", "scope", "format", "compression", "bytes", "sha256",
                          "evidence"})
_EVIDENCE_FIELDS = frozenset({"path", "sha256"})


@dataclass(frozen=True)
class SourceEntry:
    """One file to list in a source manifest: its role, where it sits in the package, the URI it was
    retrieved from, its exact release date and the held evidence that establishes that date."""

    role: str
    path: str
    source: str
    date: str
    evidence: str


@dataclass(frozen=True)
class WrittenSource:
    """What `write_source_manifest` wrote: the resource names to hold and the address they will have."""

    resources: tuple[str, ...]
    address: str


@dataclass(frozen=True)
class HgncSource:
    """A verified H package: every listed byte matched its digest. `resources` names every file it holds."""

    address: str
    resources: tuple[str, ...]
    manifest_sha256: str
    files: tuple[dict[str, Any], ...]
    dates: dict[str, str]
    complete: bytes
    withdrawn: bytes


@dataclass(frozen=True)
class ApprovedRecord:
    """One record of the complete set, with the cells the crosswalk reads. `record` counts data
    records from 1; identifiers and cross-references are still in the source's spelling."""

    record: int
    hgnc_id: str
    symbol: str
    status: str
    alias_symbols: tuple[str, ...]
    prev_symbols: tuple[str, ...]
    entrez_id: str
    ensembl_gene_id: str
    uniprot_ids: str


@dataclass(frozen=True)
class RetiredRecord:
    """One record of the withdrawn file. Each successor is the source's (id, symbol, status) triple."""

    record: int
    hgnc_id: str
    status: str
    symbol: str
    successors: tuple[tuple[str, str, str], ...]


def _relative(path: object, key: str) -> str:
    if not isinstance(path, str) or not path or "\0" in path:
        raise CrosswalkError("source-path", "a path must be a non-empty string without a NUL", table="source", key=key)
    pure = PurePosixPath(path)
    if pure.is_absolute() or ".." in pure.parts or pure.as_posix() != path or pure.parts[:1] != (AUTHORITY,):
        raise CrosswalkError("source-path", f"{path!r} is not a relative path under {AUTHORITY}/", table="source",
                             key=key)
    return path


def _check_date(date: object, key: str) -> str:
    if not isinstance(date, str) or _DATE_RE.fullmatch(date) is None:
        raise CrosswalkError("source-date", f"{date!r} is not an exact YYYY-MM-DD date", table="source", key=key)
    return date


def _read(root: Path, relative: str) -> bytes:
    try:
        return (root / relative).read_bytes()
    except OSError as error:
        raise CrosswalkError("unreadable", f"{relative}: {error.strerror}", table="source", key=relative) from error


def write_source_manifest(root: Path, entries: Sequence[SourceEntry]) -> WrittenSource:
    """Write `hgnc/source.json` for files already placed under `root`, from their actual bytes.

    Returns the resource names to hold with `science dataset --resources` and the address the
    package will have. The manifest lists the data files and their evidence; it never hashes itself.
    """
    files = []
    for entry in entries:
        if entry.role not in FORMATS:
            raise CrosswalkError("source-roles", f"unknown role {entry.role!r}", table="source", key=entry.path)
        data = _read(root, _relative(entry.path, entry.role))
        evidence = _read(root, _relative(entry.evidence, entry.role))
        files.append({
            "role": entry.role,
            "path": entry.path,
            "source": entry.source,
            "date": _check_date(entry.date, entry.path),
            "scope": SCOPE,
            "format": FORMATS[entry.role],
            "compression": "none",
            "bytes": len(data),
            "sha256": digest_of(data),
            "evidence": {"path": entry.evidence, "sha256": digest_of(evidence)},
        })
    manifest = {"schema": SOURCE_SCHEMA, "authority": AUTHORITY, "files": sorted(files, key=lambda f: f["role"])}
    _checked_files(manifest)
    encoded = (json.dumps(manifest, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    (root / MANIFEST_PATH).write_bytes(encoded)
    source = read_source(root)
    return WrittenSource(source.resources, source.address)


def _checked_files(manifest: object) -> list[dict[str, Any]]:
    if not isinstance(manifest, dict) or manifest.get("schema") != SOURCE_SCHEMA:
        raise CrosswalkError("source-schema", f"the manifest schema must be {SOURCE_SCHEMA}", table="source")
    if manifest.get("authority") != AUTHORITY:
        raise CrosswalkError("source-authority", f"the manifest authority must be {AUTHORITY}", table="source")
    files = manifest.get("files")
    if set(manifest) != {"schema", "authority", "files"} or not isinstance(files, list):
        raise CrosswalkError("source-fields", "the manifest holds schema, authority and files", table="source")
    for position, entry in enumerate(files):
        key = f"files[{position}]"
        if not isinstance(entry, dict) or set(entry) != _FILE_FIELDS:
            raise CrosswalkError("source-fields", f"an entry holds exactly {sorted(_FILE_FIELDS)}", table="source",
                                 key=key)
        if not isinstance(entry["role"], str):
            raise CrosswalkError("source-fields", "the role must be text", table="source", key=key)
        evidence = entry["evidence"]
        if not isinstance(evidence, dict) or set(evidence) != _EVIDENCE_FIELDS:
            raise CrosswalkError("source-fields", "evidence holds a path and its sha256", table="source", key=key)
        _relative(entry["path"], key)
        _relative(evidence["path"], key)
        _check_date(entry["date"], key)
        if entry["scope"] != SCOPE:
            raise CrosswalkError("source-scope", f"the scope must be {SCOPE}", table="source", key=key)
        if entry["format"] != FORMATS.get(entry["role"]) or entry["compression"] != "none":
            raise CrosswalkError("source-format", "the role, format revision and compression do not agree",
                                 table="source", key=key)
        if not isinstance(entry["source"], str) or not entry["source"]:
            raise CrosswalkError("source-fields", "the original source URI is required", table="source", key=key)
        if type(entry["bytes"]) is not int:
            raise CrosswalkError("source-fields", "bytes must be an integer", table="source", key=key)
        for digest in (entry["sha256"], evidence["sha256"]):
            if not isinstance(digest, str) or _DIGEST_RE.fullmatch(digest) is None:
                raise CrosswalkError("source-fields", "a digest is sha256: and 64 hex digits", table="source", key=key)
    if sorted(entry["role"] for entry in files) != sorted(FORMATS):
        raise CrosswalkError("source-roles", f"the manifest lists exactly one file per role {sorted(FORMATS)}",
                             table="source")
    paths = [path for entry in files for path in (entry["path"], entry["evidence"]["path"])]
    if len(set(paths)) != len(paths) or MANIFEST_PATH in paths:
        raise CrosswalkError("source-path", "listed paths must be distinct and cannot name the manifest",
                             table="source")
    return files


def read_source(root: Path) -> HgncSource:
    """Read the H package staged under `root`, checking each listed file and its evidence against
    the manifest and refusing any file under `hgnc/` that the manifest does not list."""
    raw = _read(root, MANIFEST_PATH)
    try:
        manifest = json.loads(raw.decode("utf-8"))
        # An escaped lone surrogate reads as JSON but has no UTF-8 spelling, as a path or in G's manifest.
        json.dumps(manifest, ensure_ascii=False).encode("utf-8")
    except (ValueError, RecursionError) as error:
        raise CrosswalkError("source-schema", f"the manifest is not UTF-8 JSON: {error}", table="source") from error
    files = _checked_files(manifest)
    digests = [digest_of(raw)]
    contents: dict[str, bytes] = {}
    listed = {MANIFEST_PATH}
    for entry in files:
        data = _read(root, entry["path"])
        if len(data) != entry["bytes"] or digest_of(data) != entry["sha256"]:
            raise CrosswalkError("source-digest", "the file does not match its listed bytes and digest",
                                 table="source", key=entry["path"])
        evidence = entry["evidence"]
        if digest_of(_read(root, evidence["path"])) != evidence["sha256"]:
            raise CrosswalkError("source-digest", "the evidence does not match its listed digest", table="source",
                                 key=evidence["path"])
        contents[entry["role"]] = data
        digests += [entry["sha256"], evidence["sha256"]]
        listed |= {entry["path"], evidence["path"]}
    for path in sorted((root / AUTHORITY).rglob("*")):
        relative = path.relative_to(root).as_posix()
        if path.is_file() and relative not in listed:
            raise CrosswalkError("unlisted-file", "the package holds a file its manifest does not list",
                                 table="source", key=relative)
    return HgncSource(
        address=dataset_address(digests),
        resources=tuple(sorted(listed)),
        manifest_sha256=digest_of(raw),
        files=tuple(files),
        dates={entry["role"]: entry["date"] for entry in files},
        complete=contents["complete"],
        withdrawn=contents["withdrawn"],
    )


def _table(data: bytes, table: str) -> list[list[str]]:
    """Tab-separated records, one per line. A quoted cell is HGNC's spelling of a list."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise CrosswalkError("not-utf8", str(error), table=table) from error
    if "\r" in text or not text.endswith("\n"):
        raise CrosswalkError("malformed-table", "lines end with a single line feed, the last one included",
                             table=table)
    lines = text.split("\n")[:-1]
    try:
        records = list(csv.reader(io.StringIO(text, newline=""), delimiter="\t", quotechar='"', strict=True))
    except csv.Error as error:
        raise CrosswalkError("malformed-table", f"the quoting is malformed: {error}", table=table) from error
    if len(records) != len(lines) or not records:
        raise CrosswalkError("malformed-table", "a record spans lines or the header is missing", table=table)
    width = len(records[0])
    if len(set(records[0])) != width:
        raise CrosswalkError("malformed-table", "the header repeats a column", table=table)
    for number, record in enumerate(records[1:], start=1):
        if len(record) != width:
            raise CrosswalkError("malformed-table", f"expected {width} cells, found {len(record)}", table=table,
                                 key=f"record {number}", positions=[{"role": table, "record": number}])
    return records


def _items(cell: str, separator: str, table: str, number: int, field: str) -> tuple[str, ...]:
    if cell == "":
        return ()
    items = tuple(cell.split(separator))
    if any(item == "" or item != item.strip() for item in items):
        raise CrosswalkError("malformed-list", f"{field} holds an empty or padded item: {cell!r}", table=table,
                             key=f"record {number}", positions=[{"role": table, "record": number, "field": field}])
    return items


def parse_complete(data: bytes) -> tuple[tuple[str, ...], list[ApprovedRecord]]:
    """The complete set: its column names and one `ApprovedRecord` per data record."""
    records = _table(data, "complete")
    columns = tuple(records[0])
    missing = [name for name in COMPLETE_REQUIRED if name not in columns]
    if missing:
        raise CrosswalkError("missing-column", f"the complete set lacks {missing}", table="complete")
    at = {name: columns.index(name) for name in COMPLETE_REQUIRED}
    parsed = []
    for number, record in enumerate(records[1:], start=1):
        parsed.append(ApprovedRecord(
            record=number,
            hgnc_id=record[at["hgnc_id"]],
            symbol=record[at["symbol"]],
            status=record[at["status"]],
            alias_symbols=_items(record[at["alias_symbol"]], "|", "complete", number, "alias_symbol"),
            prev_symbols=_items(record[at["prev_symbol"]], "|", "complete", number, "prev_symbol"),
            entrez_id=record[at["entrez_id"]],
            ensembl_gene_id=record[at["ensembl_gene_id"]],
            uniprot_ids=record[at["uniprot_ids"]],
        ))
    return columns, parsed


def parse_withdrawn(data: bytes) -> list[RetiredRecord]:
    """The withdrawn file: one `RetiredRecord` per data record, successors as source triples."""
    records = _table(data, "withdrawn")
    if tuple(records[0]) != WITHDRAWN_COLUMNS:
        raise CrosswalkError("missing-column", f"the withdrawn file's columns must be {list(WITHDRAWN_COLUMNS)}",
                             table="withdrawn")
    parsed = []
    for number, (hgnc_id, status, symbol, merged) in enumerate(records[1:], start=1):
        successors = []
        for item in _items(merged, ", ", "withdrawn", number, "successors"):
            triple = tuple(item.split("|"))
            if len(triple) != 3 or any(part == "" or part != part.strip() for part in triple):
                raise CrosswalkError("malformed-list", f"a successor is HGNC_ID|SYMBOL|STATUS, not {item!r}",
                                     table="withdrawn", key=f"record {number}",
                                     positions=[{"role": "withdrawn", "record": number, "field": "successors"}])
            successors.append(triple)
        parsed.append(RetiredRecord(number, hgnc_id, status, symbol, tuple(successors)))
    return parsed
