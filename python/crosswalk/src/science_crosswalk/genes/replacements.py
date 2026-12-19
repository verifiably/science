"""The replacement graph of the gene rows: each retired entry points to its direct successors."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from science_crosswalk.errors import CrosswalkError

__all__ = ["refuse_cycles"]


def refuse_cycles(rows: Mapping[str, Mapping[str, Any]]) -> None:
    """Refuse a replacement path that returns to an entry already on it. An entry's
    successors are followed once, however many paths reach it."""
    settled: set[str] = set()
    for start in sorted(rows):
        on_path = {start}
        stack = [(start, iter([r["id"] for r in rows[start]["replacements"]]))]
        while stack:
            node, successors = stack[-1]
            following = next(successors, None)
            if following is None:
                stack.pop()
                on_path.discard(node)
                settled.add(node)
            elif following in on_path:
                raise CrosswalkError("replacement-cycle", f"the replacements return to {following}", table="rows",
                                     key=start, positions=[rows[start]["source"]])
            elif following not in settled:
                stack.append((following, iter([r["id"] for r in rows[following]["replacements"]])))
                on_path.add(following)
