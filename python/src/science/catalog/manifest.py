"""Read the host's catalog annotations and exact followed inputs."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

from science.publication import require_remote_location
from science.refusal import Refusal, Refused


def _bad(message: str) -> Refused:
    return Refused(Refusal("invalid-input", f"catalog manifest: {message}"))


def _object(value, required: set[str], optional: set[str]) -> dict:
    if not isinstance(value, dict):
        raise _bad("expected an object")
    missing, unknown = required - value.keys(), value.keys() - required - optional
    if missing or unknown:
        raise _bad(f"missing keys {sorted(missing)}, unknown keys {sorted(unknown)}")
    return value


def _array(obj: dict, name: str) -> list:
    values = obj.get(name, [])
    if not isinstance(values, list):
        raise _bad(f"{name} must be an array")
    return values


def _hex(value, name: str, width: int) -> str:
    if not isinstance(value, str) or re.fullmatch(rf"[0-9a-f]{{{width}}}", value) is None:
        raise _bad(f"{name} must be a {width}-digit lowercase hexadecimal identifier")
    return value


def _pairs(items) -> dict:
    result = {}
    for key, value in items:
        if key in result:
            raise _bad(f"duplicate key {key!r}")
        result[key] = value
    return result


@dataclass(frozen=True)
class PinIdentity:
    world: str
    corpus_id: str
    marker: str
    artifact: str

    @classmethod
    def of(cls, row: dict) -> PinIdentity:
        return cls(_hex(row["world"], "world", 32), _hex(row["corpus_id"], "corpus_id", 32),
                   _hex(row["marker"], "marker", 32), _hex(row["artifact"], "artifact", 64))


@dataclass(frozen=True)
class Statement:
    pin: PinIdentity
    inclusion: dict
    locations: tuple[str, ...]
    execution: tuple[dict, ...]


@dataclass(frozen=True)
class Manifest:
    previous: str | None
    follows: tuple[str, ...]
    screening: tuple[dict, ...]
    statements: dict[PinIdentity, Statement]


def read_manifest(path: str | None, author: str) -> Manifest:
    if not isinstance(path, str) or not path:
        raise _bad("a fresh catalog requires a manifest file")
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"), object_pairs_hook=_pairs)
    except (OSError, ValueError, RecursionError) as error:
        raise _bad(f"{path}: {error}") from error
    value = _object(value, {"statements"}, {"previous", "follows", "screening"})
    previous = value.get("previous")
    if previous is not None:
        _hex(previous, "previous", 64)
    follows = tuple(sorted({_hex(digest, "follow", 64) for digest in _array(value, "follows")}))
    statements = {}
    for row in _array(value, "statements"):
        row = _object(row, {"world", "corpus_id", "marker", "artifact", "reason", "relates", "preserves"},
                      {"locations", "execution"})
        pin = PinIdentity.of(row)
        if pin in statements:
            raise _bad(f"repeated statement for {pin}")
        locations = tuple(sorted({require_remote_location(url).locator for url in _array(row, "locations")}))
        if len(locations) > 8:
            raise _bad(f"{pin}: at most eight distinct locations are allowed")
        execution = []
        for claim in _array(row, "execution"):
            claim = _object(claim, {"run", "verification", "repository", "commit", "bundle"}, set())
            if any(not isinstance(field, str) or not field for field in claim.values()):
                raise _bad(f"{pin}: execution fields must be nonempty strings")
            execution.append(claim)
        inclusion = {"by": author, "from": None, "reason": row["reason"], "relates": _array(row, "relates"),
                     "preserves": _array(row, "preserves")}
        statements[pin] = Statement(pin, inclusion, locations, tuple(execution))
    screening = tuple(_object(row, {"subject", "decision", "reason", "overlap_basis", "at"}, set())
                      | {"by": author, "from": None} for row in _array(value, "screening"))
    return Manifest(previous, follows, screening, statements)

