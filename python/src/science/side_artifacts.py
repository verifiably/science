"""Canonical `catalog.v1` and `providers.v1` envelopes and their evidence digest."""
from __future__ import annotations

import json
import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from hashlib import sha256

from beliefs.claim import require_identifier
from beliefs.coordination import CoordinationAddress
from beliefs.errors import MalformedReferent
from beliefs.session.ledger import require_sharing_view
from nodes.core.errors import IdError
from nodes.core.ids import NodeId

from science.evidence import EVIDENCE_LIMIT
from science.publication import require_remote_location
from science.refusal import Refused

__all__ = ["ArtifactInvalid", "Envelope", "decode", "digest", "encode"]


class ArtifactInvalid(ValueError):
    """An artifact failed its versioned schema or canonical wire form."""

    def __init__(self, reason: str) -> None:
        self.reason = reason
        super().__init__(reason)


@dataclass(frozen=True)
class Envelope:
    kind: str
    author: str
    predecessor: str | None
    entries: tuple[dict, ...]
    screening: tuple[dict, ...] = ()
    reproducibility: tuple[dict, ...] | None = None
    version: int = 1


def digest(data: bytes) -> str:
    return sha256(data).hexdigest()


def _wire(value: object) -> bytes:
    try:
        return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")
    except (ValueError, UnicodeError) as error:
        raise ArtifactInvalid(f"invalid JSON text: {error}") from error


Validator = Callable[[object, str], object]


def _object(value: object, path: str) -> dict:
    if type(value) is not dict:
        raise ArtifactInvalid(f"{path}: expected an object")
    return value


def _shape(fields: dict[str, Validator]) -> Callable[[object, str], dict]:
    def check(value: object, path: str) -> dict:
        obj = _object(value, path)
        if obj.keys() != fields.keys():
            missing = sorted(fields.keys() - obj.keys())
            unknown = sorted(obj.keys() - fields.keys(), key=str)
            raise ArtifactInvalid(f"{path}: missing fields {missing}, unknown fields {unknown}")
        return {name: validator(obj[name], f"{path}.{name}") for name, validator in fields.items()}
    return check


def _items(validate: Validator, *, key: Callable | None = _wire) -> Callable[[object, str], list]:
    def check(value: object, path: str) -> list:
        if type(value) not in (list, tuple):
            raise ArtifactInvalid(f"{path}: expected an array")
        items = [validate(item, f"{path}[{i}]") for i, item in enumerate(value)]
        if key is None:
            if len({_wire(item) for item in items}) != len(items):
                raise ArtifactInvalid(f"{path}: duplicate statement")
            return items
        keyed = [(key(item), item) for item in items]
        if len({item_key for item_key, _ in keyed}) != len(items):
            raise ArtifactInvalid(f"{path}: duplicate entry")
        return [item for _, item in sorted(keyed, key=lambda keyed_item: keyed_item[0])]
    return check


def _strings(validate: Validator) -> Callable[[object, str], list]:
    return _items(validate, key=lambda item: item)


def _optional(validate: Validator) -> Validator:
    return lambda value, path: None if value is None else validate(value, path)


def _text(value: object, path: str) -> str:
    if type(value) is not str:
        raise ArtifactInvalid(f"{path}: expected text")
    return value


def _pattern(pattern: str, expected: str) -> Callable[[object, str], str]:
    compiled = re.compile(pattern)

    def check(value: object, path: str) -> str:
        if type(value) is not str or compiled.fullmatch(value) is None:
            raise ArtifactInvalid(f"{path}: expected {expected}")
        return value
    return check


def _one_of(*choices: str) -> Validator:
    def check(value: object, path: str) -> str:
        text = _text(value, path)
        if text not in choices:
            raise ArtifactInvalid(f"{path}: expected one of {choices}, got {text!r}")
        return text
    return check


_id = _pattern(r"[0-9a-f]{32}", "a 32-hex identifier")
_sha = _pattern(r"[0-9a-f]{64}", "a SHA-256 digest")
_revision = _pattern(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", "a Git commit identifier")
_at_text = _pattern(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?(?:Z|[+-][0-9]{2}:[0-9]{2})",
                    "an RFC 3339 timestamp")
_record_kind = _pattern(r"[a-z][a-z0-9-]*", "a record kind")


def _at(value: object, path: str) -> str:
    text = _at_text(value, path)
    try:
        datetime.fromisoformat(text)
    except ValueError as error:
        raise ArtifactInvalid(f"{path}: invalid timestamp") from error
    return text


def _url(value: object, path: str) -> str:
    try:
        return require_remote_location(_text(value, path)).locator
    except Refused as error:
        raise ArtifactInvalid(f"{path}: {error.refusal.message}") from error


def _view(value: object, path: str) -> str:
    try:
        return str(require_sharing_view(value, path))
    except ValueError as error:
        raise ArtifactInvalid(str(error)) from error


def _reference(value: object, path: str) -> str:
    text = _text(value, path)
    try:
        if text.startswith("coord:"):
            CoordinationAddress.parse(text)
        elif re.fullmatch(r"(?:[0-9a-f]{32}|[0-9a-f]{64})", text) is None:
            NodeId.parse(text)
    except (ValueError, IdError) as error:
        raise ArtifactInvalid(f"{path}: invalid record identifier {text!r}") from error
    if any(character.isspace() for character in text):
        raise ArtifactInvalid(f"{path}: invalid record identifier {text!r}")
    return text


def _term(value: object, path: str) -> str:
    try:
        require_identifier(value, path)
    except MalformedReferent as error:
        raise ArtifactInvalid(str(error)) from error
    return value


def _kinds(value: object, path: str) -> dict:
    kinds = _object(value, path)
    for key, count in kinds.items():
        _record_kind(key, path)
        if type(count) is not int or count < 0:
            raise ArtifactInvalid(f"{path}.{key}: expected a nonnegative integer count")
    return kinds


def _supersedes(value: object, path: str) -> list:
    if type(value) not in (list, tuple) or len(value) != 2:
        raise ArtifactInvalid(f"{path}: expected [corpus_id, marker]")
    return [_id(value[0], path), _id(value[1], path)]


_pin_fields = {"corpus_id": _id, "marker": _id, "artifact": _sha}
_pin = _shape(_pin_fields)
_attribution = {"by": _id, "from": _optional(_sha)}
_location_item = _shape({"url": _url, "observer": _id, "outcome": _one_of("present", "absent"),
                         "revision": _optional(_revision), "digest": _optional(_sha), "at": _at, "from": _optional(_sha)})


def _location(value: object, path: str) -> dict:
    location = _location_item(value, path)
    if (location["digest"] is None) != (location["outcome"] == "absent"):
        raise ArtifactInvalid(f"{path}.digest: expected a digest only for a present observation")
    return location


_pin_source_item = _shape({**_attribution, "kind": _one_of("provider", "catalog"), "reference": _text})


def _pin_source(value: object, path: str) -> dict:
    source = _pin_source_item(value, path)
    validate = _url if source["kind"] == "provider" else _sha
    validate(source["reference"], f"{path}.reference")
    return source


_redistribution = _shape({**_attribution, "status": _one_of("redistributable", "not-redistributable", "unknown"),
                          "basis": _text})
_dataset = _shape({"identity": _reference, "locations": _items(_location), "redistribution": _items(_redistribution)})
_execution = _shape({**_attribution, "run": _reference, "repository": _url, "commit": _revision, "bundle": _url,
                     "verification": _reference, "original": _reference, "replayed": _reference,
                     "scope": _term, "at": _at})
_relation = _shape({"pin": _pin, "relation": _one_of("alternative-analysis-of", "addresses-related-question",
                                                     "supersedes-in-our-view"), "reason": _text})
_inclusion = _shape({**_attribution, "reason": _text, "relates": _items(_relation),
                     "preserves": _strings(_one_of("records", "data", "execution"))})
_catalog_entry = _shape({**_pin_fields, "world": _id, "view": _view, "supersedes": _items(_supersedes),
                        "superseded_by": _strings(_id), "locations": _items(_location), "pin_sources": _items(_pin_source),
                        "kinds": _kinds, "propositions": _strings(_reference), "terms": _strings(_term),
                        "datasets": _items(_dataset), "execution": _items(_execution),
                        "inclusions": _items(_inclusion, key=None), "contributed_by": _strings(_sha)})
_provider_entry = _shape({"world": _id, "location": _url, "confirmed_at": _at, "via": _strings(_sha)})


def _subject(value: object, path: str) -> object:
    return _term(value, path) if isinstance(value, str) else _pin(value, path)


_screening = _shape({**_attribution, "subject": _subject, "decision": _term, "reason": _text,
                     "overlap_basis": _optional(_text), "at": _at})
_holding = _shape({**_pin_fields, "at": _optional(_at)})
_record = _shape({"reference": _reference, "at": _optional(_at)})
_assessment = _shape({"assessment": _reference, "spec": _reference, "proposition": _reference,
                     "verifications": _strings(_reference), "scope": _optional(_term), "outcome": _optional(_term),
                     "producing_worlds": _strings(_id), "opposite": _strings(_reference)})
_summary = _shape({**_attribution, "holdings": _items(_holding), "records": _items(_record),
                   "assessments": _items(_assessment)})


def _catalog_checks(obj: dict) -> None:
    entries = {entry["corpus_id"]: entry for entry in obj["entries"]}
    if len(entries) != len(obj["entries"]):
        raise ArtifactInvalid("entries: repeated corpus_id")
    for corpus_id, entry in entries.items():
        for location in entry["locations"]:
            if location["outcome"] == "present" and location["digest"] != entry["artifact"]:
                raise ArtifactInvalid(f"{corpus_id}: present location digest differs from the publication artifact")
        for execution in entry["execution"]:
            if execution["original"] != execution["run"]:
                raise ArtifactInvalid(f"{corpus_id}: execution original differs from its run")
        for statement in entry["inclusions"]:
            for relation in statement["relates"]:
                pin = relation["pin"]
                target = entries.get(pin["corpus_id"])
                if target is not None and any(pin[field] != target[field] for field in ("marker", "artifact")):
                    raise ArtifactInvalid(f"{corpus_id}: relates pin contradicts entry {pin['corpus_id']}")
    # These are the only claim schemas with a `from` field, including claims nested in datasets.
    pending = [obj]
    while pending:
        value = pending.pop()
        if isinstance(value, list):
            pending.extend(value)
        elif isinstance(value, dict):
            author = value.get("by", value.get("observer"))
            if "from" in value and value["from"] is None and author != obj["author"]:
                raise ArtifactInvalid("a claim from another world must name its source catalog")
            pending.extend(value.values())


def _normalize(value: object, kind: str) -> dict:
    obj = _object(value, "envelope")
    if kind not in ("catalog", "providers") or obj.get("kind") != kind:
        raise ArtifactInvalid(f"artifact kind {obj.get('kind')!r} does not match {kind!r}")
    if type(obj.get("version")) is not int or obj["version"] != 1:
        raise ArtifactInvalid(f"unsupported {kind} version {obj.get('version')!r}")
    fields = {"kind": _text, "version": lambda version, _: version, "author": _id, "predecessor": _optional(_sha)}
    if kind == "providers":
        fields["entries"] = _items(_provider_entry, key=lambda entry: (entry["world"], entry["location"]))
        return _shape(fields)(obj, "envelope")
    fields.update(entries=_items(_catalog_entry), screening=_items(_screening, key=None))
    if "reproducibility" in obj:
        fields["reproducibility"] = _items(_summary)
    result = _shape(fields)(obj, "envelope")
    _catalog_checks(result)
    return result


def _within_limit(data: bytes) -> bytes:
    if len(data) > EVIDENCE_LIMIT:
        raise ArtifactInvalid(f"artifact exceeds the {EVIDENCE_LIMIT}-byte limit")
    return data


def encode(envelope: Envelope) -> bytes:
    """Validate and put sets in their canonical order, preserving statement order."""
    value = {"kind": envelope.kind, "version": envelope.version, "author": envelope.author,
             "predecessor": envelope.predecessor, "entries": envelope.entries}
    if envelope.kind == "catalog" or envelope.screening:
        value["screening"] = envelope.screening
    if envelope.reproducibility is not None:
        value["reproducibility"] = envelope.reproducibility
    return _within_limit(_wire(_normalize(value, envelope.kind)))


def _pairs(pairs: list[tuple[str, object]]) -> dict:
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ArtifactInvalid(f"duplicate JSON key {key!r}")
        obj[key] = value
    return obj


def _bad_number(value: str) -> None:
    raise ArtifactInvalid(f"non-integer JSON number {value!r}")


def decode(data: bytes, *, kind: str) -> Envelope:
    """Accept only the exact canonical wire representation of the requested kind."""
    try:
        value = json.loads(_within_limit(data).decode("utf-8"), object_pairs_hook=_pairs,
                           parse_float=_bad_number, parse_constant=_bad_number)
    except ArtifactInvalid:
        raise
    except (ValueError, RecursionError) as error:
        raise ArtifactInvalid(f"invalid artifact JSON: {error}") from error
    normalized = _normalize(value, kind)
    if _wire(normalized) != data:
        raise ArtifactInvalid("artifact bytes are not canonical")
    summaries = normalized.get("reproducibility")
    return Envelope(kind, normalized["author"], normalized["predecessor"], tuple(normalized["entries"]),
                    tuple(normalized.get("screening", ())), None if summaries is None else tuple(summaries))
