"""The two ways a crosswalk operation stops: a job-level failure and a per-value refusal."""
from __future__ import annotations

from collections.abc import Sequence

__all__ = ["CrosswalkError", "Refusal"]


class CrosswalkError(Exception):
    """A build, load or configuration failure. The job aborts; nothing is served or written after it.

    `table` names the file or table at fault, `key` the row or entry, and `positions` the
    source positions (file role and logical record number) the failure was read from.
    """

    def __init__(
        self,
        code: str,
        detail: str,
        *,
        table: str | None = None,
        key: str | None = None,
        positions: Sequence[object] = (),
    ) -> None:
        located = "".join(f" [{label} {value}]" for label, value in (("table", table), ("key", key)) if value)
        super().__init__(f"{code}: {detail}{located}")
        self.code = code
        self.detail = detail
        self.table = table
        self.key = key
        self.positions = tuple(positions)


class Refusal(Exception):
    """One value cannot be looked up as asked. The mapping keeps it as a rejected part with this code."""

    def __init__(self, code: str, detail: str) -> None:
        super().__init__(f"{code}: {detail}")
        self.code = code
        self.detail = detail
