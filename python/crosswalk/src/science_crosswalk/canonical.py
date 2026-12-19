"""Canonical bytes for crosswalk packages: JSON lines, digests and dataset addresses."""
from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, NoReturn

from science_crosswalk.errors import CrosswalkError

__all__ = ["dataset_address", "digest_of", "digest_of_file", "encode_line", "read_document", "read_lines", "write_document", "write_lines"]


def digest_of(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def digest_of_file(path: Path, *, table: str) -> str:
    """The digest of a file's bytes, read in blocks so that its size never reaches memory."""
    try:
        with path.open("rb") as file:
            return "sha256:" + hashlib.file_digest(file, "sha256").hexdigest()
    except OSError as error:
        raise CrosswalkError("unreadable", f"{path.name}: {error.strerror}", table=table) from error


def dataset_address(digests: Iterable[str]) -> str:
    """The address Science and beliefs give a dataset: the SHA-256 of its unique resource digests,
    sorted byte-wise and each ended by a line feed. Names and repeats do not take part."""
    unique = sorted(set(digests))
    if not unique:
        raise CrosswalkError("empty-inventory", "a dataset with no resources has no address")
    folded = "".join(digest + "\n" for digest in unique).encode("utf-8")
    return "dataset:sha256:" + hashlib.sha256(folded).hexdigest()


def _refuse_floats(value: object) -> None:
    if isinstance(value, float):
        raise CrosswalkError("float-value", f"a float cannot be written canonically: {value!r}")
    if isinstance(value, Mapping):
        for item in value.values():
            _refuse_floats(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            _refuse_floats(item)


def encode_line(record: Mapping[str, Any]) -> bytes:
    """One record as compact UTF-8 JSON with sorted keys and a final line feed."""
    _refuse_floats(record)
    return (json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n").encode("utf-8")


def write_lines(path: Path, records: Iterable[Mapping[str, Any]]) -> bytes:
    data = b"".join(encode_line(record) for record in records)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return data


def write_document(path: Path, document: Mapping[str, Any]) -> bytes:
    """A single-record file, such as a manifest."""
    return write_lines(path, [document])


def _float_seen(text: str) -> NoReturn:
    raise CrosswalkError("float-value", f"a float is not a canonical value: {text}")


def _unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    record: dict[str, Any] = {}
    for key, value in pairs:
        if key in record:
            raise CrosswalkError("duplicate-field", f"field {key!r} appears twice")
        record[key] = value
    return record


def decode_lines(data: bytes, *, table: str) -> list[dict[str, Any]]:
    """Parse canonical JSON lines, refusing any byte a canonical writer would not have produced."""
    if data and not data.endswith(b"\n"):
        raise CrosswalkError("missing-final-newline", "the last record has no line feed", table=table)
    records: list[dict[str, Any]] = []
    for number, raw in enumerate(data.split(b"\n")[:-1], start=1):
        key = f"line {number}"
        try:
            text = raw.decode("utf-8")
        except UnicodeDecodeError as error:
            raise CrosswalkError("not-utf8", str(error), table=table, key=key) from error
        try:
            record = json.loads(text, object_pairs_hook=_unique_fields, parse_float=_float_seen,
                                parse_constant=_float_seen)
        except CrosswalkError as error:
            raise CrosswalkError(error.code, error.detail, table=table, key=key) from error
        except (ValueError, RecursionError) as error:
            raise CrosswalkError("non-canonical", f"not JSON: {error}", table=table, key=key) from error
        if not isinstance(record, dict):
            raise CrosswalkError("not-an-object", "each line holds one JSON object", table=table, key=key)
        try:
            canonical = encode_line(record)
        except (UnicodeEncodeError, RecursionError) as error:
            raise CrosswalkError("non-canonical", f"no canonical spelling: {error}", table=table, key=key) from error
        if canonical != raw + b"\n":
            raise CrosswalkError("non-canonical", "the line is not in canonical spelling", table=table, key=key)
        records.append(record)
    return records


def read_lines(path: Path, *, table: str) -> list[dict[str, Any]]:
    return decode_lines(_read(path, table), table=table)


def read_document(path: Path, *, table: str) -> dict[str, Any]:
    records = read_lines(path, table=table)
    if len(records) != 1:
        raise CrosswalkError("non-canonical", f"expected one record, found {len(records)}", table=table)
    return records[0]


def _read(path: Path, table: str) -> bytes:
    try:
        return path.read_bytes()
    except OSError as error:
        raise CrosswalkError("unreadable", f"{path.name}: {error.strerror}", table=table) from error
