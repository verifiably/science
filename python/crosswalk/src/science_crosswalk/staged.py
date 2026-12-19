"""The files staged for a job under its inputs root: what is there, and what no pinned package accounts for."""
from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from science_crosswalk.errors import CrosswalkError

__all__ = ["refuse_unlisted", "staged_files"]


def staged_files(root: Path) -> dict[str, Path]:
    """Every staged file by its name relative to `root`, sorted. A link to a directory counts as a
    file: what lies behind it is in no inventory."""
    return {path.relative_to(root).as_posix(): path for path in sorted(root.rglob("*"))
            if path.is_symlink() or not path.is_dir()}


def refuse_unlisted(root: Path, listed: Iterable[str]) -> None:
    """Refuse a staged file that none of the job's pinned packages lists."""
    for name in sorted(set(staged_files(root)) - set(listed)):
        raise CrosswalkError("unlisted-file", "the job's inputs hold a file no pinned package lists", table="inputs",
                             key=name)
