"""dataset: hold a local file or directory and mint the dataset record."""
from __future__ import annotations

import os
import tempfile
from hashlib import sha256
from pathlib import Path

from beliefs import stored
from beliefs.dataset import ByteObservation, Held, admission_state
from beliefs.errors import MalformedRecord
from beliefs.holdings.boundary import write
from beliefs.holdings.records import Found, StoreLocator

from beliefs.tree import tree_digest

from science.acquisition.declaration import propose_dataset
from science.acquisition.staging import stage_tree
from science.acquisition.tree_write import hold_tree
from science.refusal import Refusal, Refused
from science.report import Report, record_block

INSTRUMENT = "science/dataset.v1"


def _refuse(message: str):
    raise Refused(Refusal("invalid-input", message))


def _validate_locator_name(store_id: str, rel: str) -> None:
    try:
        StoreLocator(store_id, f"{'0' * 64}/{rel}")
    except MalformedRecord as caught:
        _refuse(str(caught))


def _read_entries(source: Path, store_id: str, path: str, resources) -> list[tuple[str, bytes, str]]:
    if source.is_symlink() or not (source.is_file() or source.is_dir()):
        _refuse(f"{path} is not a regular file or directory")
    if source.is_file():
        if resources is not None:
            _refuse("--resources requires --path to be a directory")
        _validate_locator_name(store_id, source.name)
        content = source.read_bytes()
        digest = "sha256:" + sha256(content).hexdigest()
        return [(source.name, content, digest)]

    root_resolved = source.resolve()
    if resources is not None:
        if len(resources) == 0:
            _refuse("--resources must not be empty")
        if len(set(resources)) != len(resources):
            _refuse("--resources must not contain duplicates")
        for rel in resources:
            _validate_locator_name(store_id, rel)
            current = source
            for part in Path(rel).parts:
                current = current / part
                if current.is_symlink():
                    _refuse(f"resource {rel!r} traverses a symlink at {current}")
            candidate = source / rel
            if (
                candidate.is_symlink()
                or not candidate.resolve().is_relative_to(root_resolved)
                or not candidate.is_file()
            ):
                _refuse(f"resource {rel!r} is not a regular file inside {path}")
        rel_names = sorted(resources)
    else:
        collected: list[str] = []
        for dirpath, dirnames, filenames in os.walk(source, followlinks=False):
            for dirname in dirnames:
                entry = Path(dirpath, dirname)
                if entry.is_symlink() or not entry.is_dir():
                    _refuse(f"{entry} is a symlink or non-directory")
            for filename in filenames:
                entry = Path(dirpath, filename)
                if entry.is_symlink() or not entry.is_file():
                    _refuse(f"{entry} is a symlink or non-regular file")
                collected.append(entry.relative_to(source).as_posix())
        if not collected:
            _refuse(f"{path} contains no regular files")
        for rel in collected:
            _validate_locator_name(store_id, rel)
        rel_names = sorted(collected)

    entries: list[tuple[str, bytes, str]] = []
    for rel in rel_names:
        content = (source / rel).read_bytes()
        digest = "sha256:" + sha256(content).hexdigest()
        entries.append((rel, content, digest))
    return entries


def handle(ctx, writer, *, path, title, locator=None, facets=None, resources=None, tree=None) -> Report:
    if tree:
        with tempfile.TemporaryDirectory(dir=ctx.config.operations_root) as tmp:
            held, members = stage_tree(Path(path), Path(tmp), ctx.config.acquire, selected=resources)
            proposed = propose_dataset(ctx, writer, title, locator, facets, [("data", tree_digest(held))])
            hold_tree(ctx, writer, INSTRUMENT, held, members)
            return (record_block(writer.add(proposed)),)
    holdings = writer.holdings_context(instrument=INSTRUMENT)
    source = Path(path)
    entries = _read_entries(source, writer.store_id, path, resources)
    proposed = propose_dataset(ctx, writer, title, locator, facets, [(name, digest) for name, _, digest in entries])
    view = ctx.write_view()
    planned_writes = []
    for name, content, digest in entries:
        relative = f"{digest.removeprefix('sha256:')}/{name}"
        try:
            location = StoreLocator(writer.store_id, relative)
        except MalformedRecord as caught:
            _refuse(str(caught))
        standing = tuple(
            stored.holdings_observation_value(node)
            for node in view.iter_stored()
            if node.kind == "holdings-observation"
            and stored.holdings_observation_value(node).location == location
        )
        planned_writes.append((location, standing, content, digest))
    # --- first act: the holdings writes --------------------------------------
    observations: list[ByteObservation] = []
    seen_locations: set[StoreLocator] = set()
    for location, standing, content, digest in planned_writes:
        if location in seen_locations:
            continue
        seen_locations.add(location)
        published = write(holdings, location, content, expected=digest, standing=standing)
        outcome = published.record.outcome
        assert isinstance(outcome, Found)
        observations.append(
            ByteObservation(digest=outcome.digest, location=published.record.location.canonical())
        )
    node = writer.add(proposed)
    verdict = admission_state(stored.dataset_declaration(node), tuple(observations))
    if not isinstance(verdict, Held):
        raise RuntimeError(f"held bytes with a matching digest did not read Held: {verdict!r}")
    return (record_block(node),)
