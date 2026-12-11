"""Export a held dataset tree to a fresh local directory, verified member by member."""
from __future__ import annotations

import os
from hashlib import sha256
from pathlib import Path

from beliefs import stored
from beliefs.boundary import HeldTree
from beliefs.errors import MalformedRecord, ScienceError
from beliefs.tree import Tree, object_path, parse_tree_file

from science.config import ReadContext
from science.local_export import (
    FILE_FLAGS,
    ExportTarget,
    external_destination,
    install,
    open_unlinked,
    require_target_paths,
)
from science.lookup import captured_mounts, located_among
from science.refusal import Refusal, Refused, kernel_refusal
from science.report import KeyVals, Report

__all__ = ["export"]

# A tree file lists paths, digests and sizes; a manifest this large is not one.
_TREE_FILE_LIMIT = 256 * 1024**2


def _held_tree(ctx: ReadContext, dataset: str) -> tuple[str, HeldTree]:
    found = located_among(ctx, captured_mounts(ctx), dataset)
    if found is None or found.node.kind != "dataset":
        raise Refused(Refusal("invalid-input", f"{dataset!r} does not resolve to a dataset"))
    resources = stored.dataset_declaration(found.node).resources
    if len(resources) != 1 or not (resources[0].digest or "").startswith("sha256-tree:"):
        raise Refused(Refusal(
            "invalid-input", f"{found.address} does not declare exactly one tree resource",
            {"dataset": found.address, "reason": "not-a-tree"},
        ))
    (held,) = ctx.held_resources(found.address).values()
    if not isinstance(held, HeldTree):
        raise Refused(Refusal("invalid-input", f"{found.address} does not hold its tree resource"))
    return found.address, held


def _tree(held: HeldTree) -> Tree:
    """The tree file's members, after its bytes matched the declared digest."""
    data = {"tree": held.digest}
    try:
        with os.fdopen(open_unlinked(held.store_root / object_path(held.digest), FILE_FLAGS), "rb") as stream:
            content = stream.read(_TREE_FILE_LIMIT + 1)
    except OSError as caught:
        raise Refused(Refusal(
            "read-unavailable", f"cannot read the tree file of {held.digest}: {caught}",
            {**data, "reason": "tree-unreadable"},
        )) from caught
    actual = "sha256-tree:" + sha256(content).hexdigest()
    if len(content) > _TREE_FILE_LIMIT or actual != held.digest:
        raise Refused(Refusal(
            "read-unavailable", f"the tree file does not match {held.digest}",
            {**data, "actual": actual, "reason": "tree-digest-mismatch"},
        ))
    try:
        return parse_tree_file(content)
    except MalformedRecord as caught:
        raise Refused(Refusal(
            "read-unavailable", f"the tree file of {held.digest} does not parse: {caught}",
            {**data, "reason": "tree-malformed"},
        )) from caught


def export(ctx: ReadContext, *, dataset: str, destination: Path) -> Report:
    destination = external_destination(ctx.config, destination)
    try:
        dataset, held = _held_tree(ctx, dataset)
    except ScienceError as caught:
        raise Refused(kernel_refusal(caught)) from caught
    except OSError as caught:
        raise Refused(Refusal("read-unavailable", f"cannot resolve the held tree: {caught}")) from caught
    tree = _tree(held)
    require_target_paths(member.path for member in tree.members)
    install(destination, {
        member.path: ExportTarget(held.store_root / object_path(member.digest), member.digest, "member", member.size)
        for member in tree.members
    })
    return (KeyVals("dataset export", (
        ("dataset", dataset), ("tree", held.digest), ("destination", str(destination)),
        ("members", str(len(tree.members))),
    )),)
