"""Describe each request of a set as one JSON row, for status and export."""

from __future__ import annotations

__all__ = ["file_rows"]


def _row(seq, request, live):
    history = request.history()
    row = {"seq": seq, "member": request.seed.name, "url": request.seed.url.url,
           "state": "active" if live else request.state, "attempts": len(history)}
    if request.state == "fetched":
        row.update(size=request.size, digest=request.digest, completed_at=history[-1].completed_at)
        return row
    last = next((attempt for attempt in reversed(history) if attempt.failure is not None), None)
    if last is not None:
        row["failure"] = last.failure
        if last.status is not None:
            row["status"] = last.status
    if request.state == "failed":
        row["stopped"] = request.stop
    if request.partial is not None:
        row["saved_bytes"] = request.partial.size
    return row


def file_rows(journal) -> list[dict]:
    """One row per request, in sequence order. Needs only the folded journal."""
    return [_row(seq, request, seq in journal.live) for seq, request in enumerate(journal.requests, 1)]
