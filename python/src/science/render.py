"""The one budgeted renderer: budget, progress, audit."""
from __future__ import annotations

import hashlib
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass

from science.cursor import MARKER_TEMPLATE
from science.report import Finding, KeyVals, RecordBlock, Report, SelectionBlock, serialize_block

__all__ = [
    "AuditViolation", "RenderedPage", "audit_session_report", "audit_sharing_report", "audit_write_report",
    "display_cells", "omitted_line", "render_full", "render_page", "render_terminal", "report_digest",
]


class AuditViolation(Exception):
    pass


@dataclass(frozen=True)
class RenderedPage:
    text: str
    next_position: tuple[int, int] | None
    report_digest: str


def report_digest(report: Report) -> str:
    digest = hashlib.sha256()
    for block in report:
        piece = serialize_block(block).encode()
        digest.update(len(piece).to_bytes(8, "big"))
        digest.update(piece)
    return digest.hexdigest()


def audit_write_report(report: Report, minted: frozenset[tuple[str, str]]) -> None:
    for block in report:
        if type(block) is not RecordBlock:
            raise AuditViolation(f"write reports carry record blocks only, got {type(block).__name__}")
        if (block.uid, block.record_id) not in minted:
            raise AuditViolation(
                f"record ({block.uid!r}, {block.record_id!r}) was not minted by this invocation"
            )


def audit_session_report(report: Report, recorded: str | None) -> None:
    """a `session` report is exactly one selection
    block naming what the ledger recorded — the pinned address, or None."""
    if len(report) != 1 or type(report[0]) is not SelectionBlock:
        raise AuditViolation("a session report is exactly one selection block")
    if report[0].address != recorded:
        raise AuditViolation(
            f"the selection block names {report[0].address!r}; the ledger recorded {recorded!r}"
        )


def audit_sharing_report(report: Report) -> None:
    """Handlers return commentary; the dispatcher alone derives the ledger evidence blocks."""
    for block in report:
        if type(block) not in (KeyVals, Finding):
            raise AuditViolation(f"sharing tails carry KeyVals or Finding only, got {type(block).__name__}")


def render_full(report: Report) -> str:
    return "".join(serialize_block(block) for block in report)


def display_cells(text: str) -> int:
    return sum(0 if unicodedata.category(char) in {"Mn", "Me", "Cf"} else
               2 if unicodedata.east_asian_width(char) in {"W", "F"} else 1 for char in text)


def omitted_line(count: int) -> str:
    """The fold count a limited `next` report shows with its rows."""
    return f"… {count} more {'proposition' if count == 1 else 'propositions'}"


def _terminal_fields(heading: str, value: str, width: int, indent: str) -> list[str]:
    joined = f"{heading} {value}"
    if display_cells(joined) <= width:
        return [joined + "\n"]
    lines = [heading + "\n"]
    pending = ""
    for word in value.split():
        joined = f"{pending} {word}" if pending else word
        if pending and display_cells(indent + joined) > width:
            lines.append(indent + pending + "\n")
            pending = word
        else:
            pending = joined
    if pending:
        lines.append(indent + pending + "\n")
    return lines


def render_terminal(report: Report, *, width: int = 100) -> str:
    """Reflow a complete operator report using presentation-only annotations."""
    corpora = {}
    for block in report:
        if isinstance(block, Finding) and block.corpus_id is not None:
            corpora.setdefault(block.corpus_id, []).append(block)

    lines = []
    placed = set()
    for block in report:
        if isinstance(block, KeyVals) and block.title == "corpora":
            lines.append("corpora:\n")
            for corpus, value in block.pairs:
                lines.extend(_terminal_fields(f"  {corpus}:", value, width, "    "))
                for finding in corpora.get(corpus, ()):
                    lines.extend(_terminal_fields("    !", finding.text, width, "      "))
                placed.add(corpus)
        elif isinstance(block, Finding) and block.corpus_id in placed:
            continue
        elif isinstance(block, KeyVals) and block.title.startswith("records in "):
            label_width = max((display_cells(key) for key, _ in block.pairs), default=0)
            value_width = max((display_cells(value) for _, value in block.pairs), default=0)
            lines.append(f"\n{block.title}:\n")
            for key, value in block.pairs:
                if label_width + value_width + 4 <= width:
                    gap = 2 + label_width - display_cells(key) + value_width - display_cells(value)
                    lines.append(f"  {key}{' ' * gap}{value}\n")
                else:
                    lines.extend(_terminal_fields(f"  {key}:", value, width, "    "))
        else:
            lines.append(serialize_block(block))
            if isinstance(block, KeyVals) and block.omitted:
                lines.append(f"  {omitted_line(block.omitted)}\n")
    return "".join(lines)


def _marker(
    budget: int,
    position: tuple[int, int],
    digest: str,
    cursor_for: Callable[[tuple[int, int], str], str],
) -> bytes:
    cursor = cursor_for(position, digest)
    if type(cursor) is not str:
        raise TypeError("cursor_for must return str")
    return MARKER_TEMPLATE.format(budget=budget, cursor=cursor).encode()


def _validate_position(pieces: list[bytes], position: tuple[int, int]) -> None:
    if (type(position) is not tuple or len(position) != 2
            or any(type(value) is not int for value in position)):
        raise ValueError("position must be a pair of integers")
    block, offset = position
    if block == len(pieces) and offset == 0:
        return
    if not 0 <= block < len(pieces) or not 0 <= offset < len(pieces[block]):
        raise ValueError("position is outside the report")
    if offset and pieces[block][offset] & 0xC0 == 0x80:
        raise ValueError("position splits a UTF-8 code point")


def _split(
    piece: bytes,
    *,
    block: int,
    offset: int,
    used: int,
    budget: int,
    digest: str,
    cursor_for: Callable[[tuple[int, int], str], str],
) -> tuple[bytes, tuple[int, int], bytes]:
    for take in range(min(len(piece) - 1, budget - used), 0, -1):
        if piece[take] & 0xC0 == 0x80:
            continue
        position = (block, offset + take)
        marker = _marker(budget, position, digest, cursor_for)
        if used + take + len(marker) <= budget:
            return piece[:take], position, marker
    raise ValueError("cursor marker leaves no room for report content")


def render_page(
    report: Report,
    *,
    budget: int,
    position: tuple[int, int] = (0, 0),
    cursor_for: Callable[[tuple[int, int], str], str],
) -> RenderedPage:
    if type(budget) is not int or budget < 0:
        raise ValueError("budget must be a non-negative integer")

    digest = report_digest(report)
    pieces = [serialize_block(block).encode() for block in report]
    _validate_position(pieces, position)
    block, offset = position
    remaining = b"" if block == len(pieces) else b"".join(
        [pieces[block][offset:]] + pieces[block + 1:]
    )
    if len(remaining) <= budget:
        return RenderedPage(remaining.decode(), None, digest)

    out: list[bytes] = []
    used = 0
    while block < len(pieces):
        piece = pieces[block][offset:]
        next_position = (block + 1, 0)
        marker = _marker(budget, next_position, digest, cursor_for)
        if used + len(piece) + len(marker) <= budget:
            out.append(piece)
            used += len(piece)
            block += 1
            offset = 0
            continue
        if out:
            marker = _marker(budget, (block, offset), digest, cursor_for)
            if used + len(marker) > budget:
                raise ValueError("cursor marker leaves no room for report content")
            return RenderedPage(b"".join(out).decode() + marker.decode(), (block, offset), digest)
        prefix, next_position, marker = _split(
            piece,
            block=block,
            offset=offset,
            used=used,
            budget=budget,
            digest=digest,
            cursor_for=cursor_for,
        )
        return RenderedPage(prefix.decode() + marker.decode(), next_position, digest)

    raise AssertionError("truncated report exhausted")
