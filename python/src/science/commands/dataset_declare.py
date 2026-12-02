"""Mint a dataset record from existing digest pins."""
from __future__ import annotations

from beliefs.dataset import ACCEPTED_ALGORITHMS
from beliefs.errors import MalformedRecord
from beliefs.holdings.records import require_canonical_digest, require_store_relative_path

from science.acquisition.declaration import propose_dataset
from science.refusal import Refusal, Refused
from science.report import Report, record_block


def _resource_pins(resources: list[str]) -> dict[str, str]:
    pins: dict[str, str] = {}
    for entry in resources:
        name, separator, digest = entry.rpartition("=")
        if not separator:
            raise MalformedRecord(f"resource {entry!r} must be relative-name=DIGEST")
        require_store_relative_path(name)
        require_canonical_digest(digest, f"resource {name!r}")
        if digest.split(":", 1)[0] not in ACCEPTED_ALGORITHMS:
            raise MalformedRecord(f"resource {name!r} must use sha256 or sha256-tree")
        if name in pins:
            raise MalformedRecord(f"resource {name!r} occurs more than once")
        pins[name] = digest
    if not pins:
        raise MalformedRecord("at least one resource digest is required")
    return pins


def handle(ctx, writer, *, title, resources, locator=None, facets=None) -> Report:
    try:
        pins = _resource_pins(resources)
    except MalformedRecord as caught:
        raise Refused(Refusal("invalid-input", str(caught))) from caught
    proposed = propose_dataset(ctx, writer, title, locator, facets, pins.items())
    return (record_block(writer.add(proposed)),)
