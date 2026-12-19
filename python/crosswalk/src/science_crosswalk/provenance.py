"""The record a build keeps of the installed packages it ran under."""
from __future__ import annotations

from importlib import metadata
from typing import Any

__all__ = ["builder_record"]

DISTRIBUTION = "verifiably-science-crosswalk"
DEPENDENCIES = ("verifiably-nodes", "verifiably-refs")


def builder_record() -> dict[str, Any]:
    """The library's own version and the versions of the packages its output depends on."""
    return {
        "name": DISTRIBUTION,
        "version": metadata.version(DISTRIBUTION),
        "dependencies": {name: metadata.version(name) for name in DEPENDENCIES},
    }
