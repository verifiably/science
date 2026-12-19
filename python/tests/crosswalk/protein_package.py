"""Read and rewrite a built protein crosswalk P, so that a test can change one thing in it."""
from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

from science_crosswalk import PROTEIN_FILES, dataset_address
from science_crosswalk.canonical import digest_of, encode_line, read_lines

TABLES = {"rows": "proteins/rows.jsonl", "links": "proteins/links.jsonl", "exclusions": "proteins/exclusions.jsonl"}


def address_of(root: Path) -> str:
    return dataset_address(digest_of((root / name).read_bytes()) for name in PROTEIN_FILES)


def records_of(root: Path, table: str) -> list[dict[str, Any]]:
    return read_lines(root / TABLES[table], table=table)


def manifest_of(root: Path) -> dict[str, Any]:
    return json.loads((root / "proteins/manifest.json").read_text(encoding="utf-8"))


def restate(root: Path) -> str:
    """Restate only the manifest's file entries after a byte edit to a data file. Returns the new address."""
    document = manifest_of(root)
    for entry in document["files"]:
        data = (root / entry["name"]).read_bytes()
        entry.update(bytes=len(data), sha256=digest_of(data), records=data.count(b"\n"))
    (root / "proteins/manifest.json").write_bytes(encode_line(document))
    return address_of(root)


def reseal(root: Path, *, manifest: Callable[[dict[str, Any]], Any] | None = None,
           **tables: list[dict[str, Any]]) -> str:
    """Rewrite P with edited rows, links, exclusions or manifest fields, restating the file entries
    and the counts so that only the edit under test is wrong. Returns the new address."""
    document = manifest_of(root)
    for table, records in tables.items():
        (root / TABLES[table]).write_bytes(b"".join(encode_line(record) for record in records))
    for entry in document["files"]:
        data = (root / entry["name"]).read_bytes()
        entry.update(bytes=len(data), sha256=digest_of(data), records=data.count(b"\n"))
    kinds = [row.get("kind") for row in records_of(root, "rows")]
    document["counts"].update(
        rows=len(kinds), by_kind={kind: kinds.count(kind) for kind in ("isoform", "primary", "secondary")},
        links=len(records_of(root, "links")), exclusions=len(records_of(root, "exclusions")))
    if manifest is not None:
        manifest(document)
    (root / "proteins/manifest.json").write_bytes(encode_line(document))
    return address_of(root)


def edit(root: Path, table: str, match: Callable[[dict[str, Any]], bool], change: Callable[[dict[str, Any]], Any]) -> str:
    """Change the one record of a table that `match` picks, and reseal."""
    records = records_of(root, table)
    picked = [record for record in records if match(record)]
    assert len(picked) == 1, picked
    change(picked[0])
    return reseal(root, **{table: records})
