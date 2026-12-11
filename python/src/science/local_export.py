"""Install verified held bytes at a fresh external directory.

Both local export commands stage every target beside the destination, check
each copy against its expected digest (and size, when the manifest records
one), and make the destination visible with one no-replace rename only after
every target passed. A refused export leaves no destination and no staging."""
from __future__ import annotations

import os
import stat
from collections.abc import Generator, Iterable, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from atoms.fs.syscalls import linux
from beliefs.errors import MalformedRecord
from beliefs.holdings.records import require_store_relative_path

from science.config import ScienceConfig
from science.refusal import Refusal, Refused

__all__ = ["FILE_FLAGS", "ExportTarget", "external_destination", "install", "open_unlinked", "require_target_paths"]

_AT_FDCWD = -100
_DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_CLOEXEC
FILE_FLAGS = os.O_RDONLY | os.O_NONBLOCK | os.O_CLOEXEC


@dataclass(frozen=True)
class ExportTarget:
    """One file to export: where its held bytes are and what they must be.
    `kind` names the target in refusals (`output` of a run, `member` of a tree)."""

    source: Path
    digest: str
    kind: str
    size: int | None = None


def require_target_paths(names: Iterable[str]) -> None:
    """Each name is a safe relative path, and none needs another as a directory."""
    names = tuple(names)
    present = frozenset(names)
    try:
        for name in names:
            require_store_relative_path(name)
            if "\\" in name:
                raise MalformedRecord(f"backslash in output path {name!r}")
            if any(parent.as_posix() in present for parent in Path(name).parents):
                raise MalformedRecord(f"output path {name!r} also requires another target as a directory")
        if not names or len(present) != len(names):
            raise MalformedRecord("output manifest is empty or contains duplicate names")
    except MalformedRecord as caught:
        raise Refused(Refusal("invalid-input", str(caught), {"reason": "invalid-output-path"})) from caught


def external_destination(config: ScienceConfig, path: Path) -> Path:
    # Keep traversal visible until validated. Linux treats repeated leading slashes as root.
    if ".." in path.parts:
        raise Refused(Refusal("invalid-input", f"export destination {str(path)!r} contains parent traversal"))
    destination = Path("/" + str(path.absolute()).lstrip("/"))
    managed = (config.world.world_root, *config.world.corpus_roots, config.operations_root,
               config.store_root, *config.read_store_roots, config.sharing_root)
    if not destination.name or any(root is not None and destination.is_relative_to(root) for root in managed):
        raise Refused(Refusal("invalid-input", f"export destination {str(destination)!r} is not external"))
    return destination


def open_unlinked(path: Path, flags: int) -> int:
    """A descriptor for `path`, refusing a symlink anywhere along it."""
    try:
        return linux.openat2(_AT_FDCWD, os.fsencode(path), flags, 0, linux.RESOLVE_NO_SYMLINKS)
    except KeyError as caught:
        raise Refused(Refusal("path-confinement-unavailable", "openat2 is unavailable")) from caught


@contextmanager
def _opened_directory(path: Path | str, *, parent: int | None = None) -> Generator[int]:
    if parent is None:
        descriptor = open_unlinked(Path(path), _DIRECTORY_FLAGS)
    else:
        descriptor = os.open(path, _DIRECTORY_FLAGS | os.O_NOFOLLOW, dir_fd=parent)
    try:
        yield descriptor
    finally:
        os.close(descriptor)


def _copy_target(target: Path, name: str, expected: ExportTarget) -> None:
    data = {expected.kind: name, "digest": expected.digest}
    digest = sha256()
    try:
        with os.fdopen(open_unlinked(expected.source, FILE_FLAGS), "rb") as held:
            info = os.fstat(held.fileno())
            if not stat.S_ISREG(info.st_mode):
                raise OSError("holding is not a regular file")
            if expected.size is not None and info.st_size != expected.size:
                raise Refused(Refusal(
                    "read-unavailable", f"held {expected.kind} {name!r} does not match its manifest size",
                    {**data, "size": expected.size, "actual_size": info.st_size, "reason": "size-mismatch"},
                ))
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
            "read-unavailable", f"cannot copy held {expected.kind} {name!r}: {caught}",
            {**data, "reason": "copy-failed"},
        )) from caught
    actual = "sha256:" + digest.hexdigest()
    if actual != expected.digest:
        raise Refused(Refusal(
            "read-unavailable", f"held {expected.kind} {name!r} does not match its manifest digest",
            {**data, "actual": actual, "reason": "digest-mismatch"},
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


def install(destination: Path, targets: Mapping[str, ExportTarget]) -> None:
    """Copy every target to `destination/<name>` and install the directory atomically."""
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
            with (
                TemporaryDirectory(dir=parent, prefix=".science-export-") as scratch,
                _opened_directory(Path(scratch).name, parent=parent_fd) as scratch_fd,
            ):
                stage = Path(f"/proc/self/fd/{scratch_fd}/targets")
                stage.mkdir(mode=0o700)
                for name, expected in targets.items():
                    _copy_target(stage / name, name, expected)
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
