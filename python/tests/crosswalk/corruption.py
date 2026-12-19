"""Every one-place corruption of a JSON document: each value removed, or replaced by one of another type."""
from __future__ import annotations

import copy
from collections.abc import Iterator
from typing import Any

REPLACEMENTS = (None, True, -1, "", "x", ".", "hgnc/\0", [], [[]], ["x"], {}, {"x": "y"})


def _paths(value: Any, path: tuple[str | int, ...] = ()) -> Iterator[tuple[str | int, ...]]:
    if path:
        yield path
    if isinstance(value, (dict, list)):
        for key, item in value.items() if isinstance(value, dict) else enumerate(value):
            yield from _paths(item, (*path, key))


def corruptions(document: Any) -> Iterator[tuple[str, Any]]:
    """Yield each corruption with a label that names its place."""
    for path in _paths(document):
        for number in range(-1, len(REPLACEMENTS)):
            changed = copy.deepcopy(document)
            parent = changed
            for key in path[:-1]:
                parent = parent[key]
            if number < 0:
                del parent[path[-1]]
            else:
                parent[path[-1]] = copy.deepcopy(REPLACEMENTS[number])
            if changed != document:
                yield f"{path} {'removed' if number < 0 else repr(REPLACEMENTS[number])}", changed


def unlocated(document: Any, read: Any) -> tuple[list[str], int]:
    """Read every corruption. Returns the ones that fail with anything but a `CrosswalkError` naming its
    table, and the number refused."""
    from science_crosswalk import CrosswalkError

    bare, refused = [], 0
    for label, changed in corruptions(document):
        try:
            read(changed)
        except CrosswalkError as error:
            refused += 1
            if not error.table:
                bare.append(f"{label}: no table in {error}")
        except Exception as error:  # any other exception is what the sweep looks for
            bare.append(f"{label}: {type(error).__name__} {error}")
    return bare, refused
