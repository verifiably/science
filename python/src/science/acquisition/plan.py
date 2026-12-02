"""Validate an acquisition plan before publishing a set or making a retrieval."""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from beliefs.errors import IdentityError, MalformedRecord
from beliefs.holdings.acquire import LOCATOR_SCHEMES, ResourceRequest
from beliefs.holdings.records import require_store_relative_path, url_locator
from beliefs.identity import v1
from science.refusal import Refusal, Refused

__all__ = ["AcquisitionPlan", "MemberNames", "parse_plan", "parse_request"]


@dataclass(frozen=True)
class AcquisitionPlan:
    source: dict
    seeds: tuple[ResourceRequest, ...]
    intervals: dict[str, int | Decimal]


def _object(pairs: list[tuple[str, object]]) -> dict:
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise ValueError(f"duplicate plan field {key!r}")
        obj[key] = value
    return obj


def _fields(obj: object, required: set[str], optional: set[str]) -> dict:
    if not isinstance(obj, dict):
        raise ValueError("expected a plan object")
    missing = required.difference(obj)
    extra = obj.keys() - required - optional
    if missing or extra:
        raise ValueError(f"missing fields {sorted(missing)}, unexpected fields {sorted(extra)}")
    return obj


def parse_request(row: object, path_field: str) -> ResourceRequest:
    item = _fields(row, {path_field, "url"}, {"expected"})
    name = item[path_field]
    try:
        require_store_relative_path(name)
        if not unicodedata.is_normalized("NFC", name):
            raise ValueError("member path must be NFC")
        location = url_locator(item["url"])
        if not location.url.startswith("https://"):
            raise ValueError("retrieval requires HTTPS")
        if "expected" in item and not isinstance(item["expected"], str):
            raise ValueError("expected must be a digest string")
        return ResourceRequest(name, location, expected=item.get("expected"))
    except (ValueError, MalformedRecord) as exc:
        raise ValueError(f"member {name!r}: {exc}") from exc


class MemberNames:
    """Reserve both file names and their directory prefixes."""

    def __init__(self):
        self.files = set()
        self.dirs = set()

    def add(self, name):
        if name in self.files:
            raise ValueError("duplicate member path")
        if name in self.dirs:
            raise ValueError(f"member {name!r} is also a directory")
        parent = name
        while "/" in parent:
            parent = parent.rsplit("/", 1)[0]
            if parent in self.files:
                raise ValueError(f"member {parent!r} is also a directory")
            self.dirs.add(parent)
        self.files.add(name)


def _parse(raw: bytes, max_requests: int) -> AcquisitionPlan:
    source = json.loads(raw.decode("utf-8"), object_pairs_hook=_object, parse_float=Decimal)
    if not isinstance(source, dict):
        raise ValueError("the plan must be an object")
    # The original input object, including producer metadata, must fit the log header.
    v1.encode(source)
    rich = "seeds" in source
    rows_key, path_field = ("seeds", "member") if rich else ("resources", "name")
    required = {"title", "locator", rows_key}
    if rich:
        required.update(("resource", "native", "parameters"))
    _fields(source, required, {"politeness", "traversal", "traversal_identity"} if rich else set())
    if "traversal" in source or "traversal_identity" in source:
        if (not isinstance(source.get("traversal"), str) or not source["traversal"]
                or not isinstance(source.get("traversal_identity"), str)
                or not re.fullmatch(r"sha256:[0-9a-f]{64}", source["traversal_identity"])):
            raise ValueError("a traversal needs its name and sha256 identity")
    if not isinstance(source["title"], str) or not source["title"]:
        raise ValueError("a plan needs a nonempty title")
    locator = source["locator"]
    scheme, _, rest = locator.partition(":") if isinstance(locator, str) else ("", "", "")
    if scheme not in LOCATOR_SCHEMES or not rest:
        raise ValueError("invalid empirical locator")
    if rich and (not isinstance(source["resource"], str) or not source["resource"]
                 or not isinstance(source["parameters"], dict)):
        raise ValueError("seed plans name a resource and supply a parameters object")
    rows = source[rows_key]
    if not isinstance(rows, list) or not rows:
        raise ValueError("a static plan needs at least one request")
    if len(rows) > max_requests:
        raise ValueError(f"plan exceeds max_requests ({max_requests})")
    seeds = tuple(parse_request(row, path_field) for row in rows)
    names = MemberNames()
    for seed in seeds:
        names.add(seed.name)
    intervals = source.get("politeness", {})
    if not isinstance(intervals, dict):
        raise ValueError("politeness must map hosts to intervals in seconds")
    normalized = {}
    for host, seconds in intervals.items():
        if (not host or any(c in host for c in "/@?#") or host.lower() in normalized
                or type(seconds) not in (int, Decimal) or seconds < 0):
            raise ValueError(f"invalid service interval for {host!r}")
        normalized[host.lower()] = seconds
    return AcquisitionPlan(source, seeds, normalized)


def parse_plan(raw: bytes, *, max_requests: int) -> AcquisitionPlan:
    try:
        return _parse(raw, max_requests)
    except (ValueError, InvalidOperation, IdentityError, MalformedRecord, RecursionError) as exc:
        raise Refused(Refusal("invalid-input", f"Invalid acquisition plan: {exc}")) from exc
