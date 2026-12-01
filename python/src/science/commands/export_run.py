"""Export a production result from the verified holdings of its content dataset."""
from __future__ import annotations

import os
import stat
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from atoms.fs.syscalls import linux
from beliefs import stored
from beliefs.errors import MalformedRecord, ScienceError
from beliefs.holdings.records import StoreLocator, require_store_relative_path
from beliefs.production import mint_dataset
from beliefs.runrecord import decode_run_closure

from science.config import ReadContext, ScienceConfig, configured_stores
from science.holdings import found_observations
from science.lookup import captured_mounts, located_among
from science.refusal import Refusal, Refused, kernel_refusal
from science.report import KeyVals, Report

__all__ = ["export"]

_AT_FDCWD = -100
_DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC
_FILE_FLAGS = os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC


def _manifest(ctx, mounts, run, dataset):
    if dataset is not None:
        found = located_among(ctx, mounts, dataset)
        if found is None or found.node.kind != "dataset":
            raise Refused(Refusal("invalid-input", f"{dataset!r} does not resolve to a dataset"))
        dataset = found.address
        stored.validate_lineage_basis(found.node)
        routes = stored.basis_routes(found.node)
        if len(routes) != 1:
            raise Refused(Refusal("invalid-input", f"{dataset} needs exactly one producing run"))
        run = routes[0]["run"]
    found = located_among(ctx, mounts, run)
    if found is None or found.node.kind != "run":
        raise Refused(Refusal("invalid-input", f"{run!r} does not resolve to a run"))
    closure = decode_run_closure(found.node)
    if closure.recipe.shape != "dataset-production":
        raise Refused(Refusal("invalid-input", f"{found.address} is not a dataset-production run"))
    address = mint_dataset(closure, existing_bases={}).address
    if dataset is not None and dataset != address:
        raise Refused(Refusal("invalid-input", f"{found.address} does not produce {dataset}"))
    return found.address, address, closure.result.outputs


def _sources(ctx, mounts, dataset, outputs):
    views = tuple((mount.corpus_id, mount.view) for mount in mounts)
    observations = found_observations(views, ctx.world).get(dataset, ())
    stores = configured_stores(ctx.config)
    store_prefixes = tuple(f"store:{identity}:" for identity in stores)
    sources = {}
    for name, digest in outputs:
        candidates = tuple(
            obs for obs in observations
            if obs.digest == digest and obs.location.startswith(store_prefixes)
        )
        if not candidates:
            raise Refused(Refusal(
                "read-unavailable", f"{dataset} has no held file for {name!r}",
                {"dataset": dataset, "output": name, "digest": digest, "reason": "missing-holding"},
            ))
        # A content dataset can be reused by a run with different target names.
        produced_path = f"{digest.removeprefix('sha256:')}/{name}"
        named = tuple(obs for obs in candidates if obs.location.split(":", 2)[2] == produced_path)
        _, store_id, relative = (named or candidates)[0].location.split(":", 2)
        locator = StoreLocator(store_id, relative)
        sources[name] = stores[locator.store_id] / locator.relative_path
    return sources


def _targets(outputs):
    targets = dict(outputs)
    try:
        for name in targets:
            require_store_relative_path(name)
            if "\\" in name:
                raise MalformedRecord(f"backslash in output path {name!r}")
            if any(parent.as_posix() in targets for parent in Path(name).parents):
                raise MalformedRecord(f"output path {name!r} also requires another target as a directory")
        if not targets or len(targets) != len(outputs):
            raise MalformedRecord("output manifest is empty or contains duplicate names")
    except MalformedRecord as caught:
        raise Refused(Refusal("invalid-input", str(caught), {"reason": "invalid-output-path"})) from caught
    return targets


def _external_destination(config: ScienceConfig, path: Path) -> Path:
    # Keep traversal visible until validated. Linux treats repeated leading slashes as root.
    if ".." in path.parts:
        raise Refused(Refusal("invalid-input", f"export destination {str(path)!r} contains parent traversal"))
    destination = Path("/" + str(path.absolute()).lstrip("/"))
    managed = (config.world.world_root, *config.world.corpus_roots, config.operations_root,
               config.store_root, *config.read_store_roots, config.sharing_root)
    if not destination.name or any(root is not None and destination.is_relative_to(root) for root in managed):
        raise Refused(Refusal("invalid-input", f"export destination {str(destination)!r} is not external"))
    return destination


def _open_unlinked(path: Path, flags: int) -> int:
    try:
        return linux.openat2(_AT_FDCWD, os.fsencode(path), flags, 0, linux.RESOLVE_NO_SYMLINKS)
    except KeyError as caught:
        raise Refused(Refusal("path-confinement-unavailable", "openat2 is unavailable")) from caught


@contextmanager
def _opened_directory(path: Path, *, parent: int | None = None) -> Iterator[int]:
    if parent is None:
        descriptor = _open_unlinked(path, _DIRECTORY_FLAGS)
    else:
        descriptor = os.open(path, _DIRECTORY_FLAGS | os.O_NOFOLLOW, dir_fd=parent)
    try:
        yield descriptor
    finally:
        os.close(descriptor)


def _copy_output(source: Path, target: Path, name: str, expected: str) -> None:
    digest = sha256()
    try:
        with os.fdopen(_open_unlinked(source, _FILE_FLAGS), "rb") as held:
            info = os.fstat(held.fileno())
            if not stat.S_ISREG(info.st_mode):
                raise OSError("holding is not a regular file")
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as output:
                remaining = info.st_size
                while remaining:
                    chunk = held.read(min(1024**2, remaining))
                    if not chunk:
                        raise OSError("holding shortened during export")
                    output.write(chunk)
                    digest.update(chunk)
                    remaining -= len(chunk)
                if held.read(1):
                    raise OSError("holding grew during export")
    except OSError as caught:
        raise Refused(Refusal(
            "read-unavailable", f"cannot copy held output {name!r}: {caught}",
            {"output": name, "digest": expected, "reason": "copy-failed"},
        )) from caught
    actual = "sha256:" + digest.hexdigest()
    if actual != expected:
        raise Refused(Refusal(
            "read-unavailable", f"held output {name!r} does not match its manifest digest",
            {"output": name, "digest": expected, "actual": actual, "reason": "digest-mismatch"},
        ))


def _require_current_parent(destination: Path, parent_fd: int, *, installed: bool) -> None:
    try:
        with _opened_directory(destination.parent) as current:
            if os.path.samestat(os.fstat(parent_fd), os.fstat(current)):
                return
    except OSError:
        pass
    data = {"destination": str(destination), "reason": "destination-parent-changed"}
    if installed:
        raise Refused(Refusal("outcome-unknown", "export parent moved during installation", data))
    raise Refused(Refusal("invalid-input", "export parent changed before installation", data))


def _install(destination: Path, targets: Mapping[str, str], sources: Mapping[str, Path]) -> None:
    installed = False
    try:
        with _opened_directory(destination.parent) as parent_fd:
            try:
                os.stat(destination.name, dir_fd=parent_fd, follow_symlinks=False)
            except FileNotFoundError:
                pass
            else:
                raise FileExistsError(destination)
            # The descriptor keeps staging, cleanup and installation in the same directory.
            parent = Path(f"/proc/self/fd/{parent_fd}")
            with TemporaryDirectory(dir=parent, prefix=".science-export-") as scratch:
                with _opened_directory(Path(scratch).name, parent=parent_fd) as scratch_fd:
                    stage = Path(f"/proc/self/fd/{scratch_fd}/targets")
                    stage.mkdir(mode=0o700)
                    for name, expected in targets.items():
                        _copy_output(sources[name], stage / name, name, expected)
                    _require_current_parent(destination, parent_fd, installed=False)
                    linux.renameat2(scratch_fd, b"targets", parent_fd, os.fsencode(destination.name),
                                    linux.RENAME_NOREPLACE)
                    installed = True
                    _require_current_parent(destination, parent_fd, installed=True)
    except (OSError, KeyError) as caught:
        if installed:
            raise Refused(Refusal(
                "outcome-unknown", f"export installed but could not finish at {str(destination)!r}: {caught}",
                {"reason": "export-finalization-failed"},
            )) from caught
        if isinstance(caught, FileExistsError):
            raise Refused(Refusal(
                "invalid-input", f"export destination {str(destination)!r} already exists",
                {"reason": "destination-exists"},
            )) from caught
        raise Refused(Refusal(
            "read-unavailable", f"cannot install export at {str(destination)!r}: {caught}",
            {"reason": "destination-unavailable"},
        )) from caught


def export(ctx: ReadContext, *, run: str | None, dataset: str | None, destination: Path) -> Report:
    destination = _external_destination(ctx.config, destination)
    try:
        mounts = captured_mounts(ctx)
        run, dataset, outputs = _manifest(ctx, mounts, run, dataset)
        targets = _targets(outputs)
        sources = _sources(ctx, mounts, dataset, outputs)
    except ScienceError as caught:
        raise Refused(kernel_refusal(caught)) from caught
    except OSError as caught:
        raise Refused(Refusal("read-unavailable", f"cannot resolve held outputs: {caught}")) from caught
    _install(destination, targets, sources)
    return (KeyVals("run export", (
        ("run", run), ("dataset", dataset), ("destination", str(destination)), ("targets", str(len(targets))),
    )),)
