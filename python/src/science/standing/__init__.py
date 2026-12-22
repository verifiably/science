"""Read assessment standing on the capture used for a belief."""

from ._capture import Unavailable, capture
from ._exposure import exposure
from ._reservation import reservations
from ._rows import record_row, rows

__all__ = ["Unavailable", "capture", "evaluate", "record_row", "rows"]


def evaluate(captured, selected, chain=None):
    evidence = exposure(captured, selected)
    return evidence, reservations(captured, evidence.by_address, chain)
