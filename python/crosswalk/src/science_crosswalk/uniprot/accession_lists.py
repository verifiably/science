"""UniProt's plain accession lists: the secondary accession index and the two deletion lists."""
from __future__ import annotations

import gzip
import re
import zlib
from collections.abc import Set
from dataclasses import dataclass
from pathlib import Path

from science_crosswalk.errors import CrosswalkError

__all__ = ["DeletedScan", "check_list_header", "scan_deleted", "secondary_pairs"]

LIST_NAMES = {"secondary": "sec_ac.txt", "deleted-swissprot": "delac_sp.txt", "deleted-trembl": "delac_tr.txt"}
# The column names over each list's rule, and the number of ruled columns.
_COLUMNS = {"secondary": (["Secondary", "AC", "Primary", "AC"], 2), "deleted": (["Accession", "number"], 1)}
_HEADER_LIMIT = 1 << 14
_CHUNK = 1 << 20
_LINE_LIMIT = 1 << 10
_FIELD_RE = re.compile(rb"^(Name|Release):[ ]+(\S.*?)[ ]*$", re.MULTILINE)
_RULE_RE = re.compile(rb"\n([^\n]+)\n(_+(?:[ ]+_+)*)\n")
_PAIR_RE = re.compile(r"^([A-Z0-9]+)[ ]+([A-Z0-9]+)$", re.MULTILINE)
_FOOTER_RE = re.compile(rb"(?:(?:-+|Copyrighted by [^\n]*|Distributed under [^\n]*)?\n)*")
_DELETED_RELEASE_RE = re.compile(r"([0-9]{4}_[0-9]{2}) of [0-9]{2}-[A-Z][a-z]{2}-[0-9]{4}")


@dataclass(frozen=True)
class DeletedScan:
    """One deletion list, read once: how many accessions it lists and where each wanted one stands,
    as record numbers from 1."""

    listed: int
    hits: dict[str, tuple[int, ...]]


def _refuse(role: str, detail: str, record: int | None = None) -> CrosswalkError:
    positions = [] if record is None else [{"role": role, "record": record}]
    return CrosswalkError("malformed-list", detail, table=role, positions=positions)


def _body_offset(head: bytes, role: str) -> tuple[str, int]:
    """Read a list's header from the start of the file. Returns the release it states and the offset
    of the first record: the line after the rule under the column names."""
    columns, ruled_columns = _COLUMNS["secondary" if role == "secondary" else "deleted"]
    ruled = _RULE_RE.search(head)
    if ruled is None or ruled.group(1).split() != [column.encode() for column in columns] or len(
            ruled.group(2).split()) != ruled_columns:
        raise _refuse(role, f"no header ends with the columns {' '.join(columns)!r} over a rule")
    fields: dict[str, list[str]] = {}
    for name, value in _FIELD_RE.findall(head[:ruled.start() + 1]):
        fields.setdefault(name.decode(), []).append(value.decode("utf-8", "replace"))
    if [len(fields.get(name, ())) for name in ("Name", "Release")] != [1, 1]:
        raise _refuse(role, "the header states its Name and its Release once each")
    if fields["Name"][0].lower() != LIST_NAMES[role]:
        raise _refuse(role, f"the header names {fields['Name'][0]!r}, not {LIST_NAMES[role]}")
    return fields["Release"][0], ruled.end()


def _first_record(head: bytes, role: str, expected: str) -> int:
    """Check that a list's header names the list of its role and states `expected`: the release date
    for the secondary list, which names no release number, and the release for a deletion list.
    Returns the offset of the first record."""
    stated, offset = _body_offset(head, role)
    if role == "secondary":
        agrees = stated == expected
    else:
        named = _DELETED_RELEASE_RE.fullmatch(stated)
        agrees = named is not None and named.group(1) == expected
    if not agrees:
        raise CrosswalkError("release-mismatch", f"the list states release {stated!r}, not {expected}", table=role)
    return offset


def check_list_header(path: Path, role: str, *, compressed: bool, expected: str) -> None:
    """Check what the list at `path` states of itself, reading only its header: it is the list of
    its role and of the release (`expected`, a date for the secondary list). This is the check a
    package passes before it is held; the records are checked when the list is read."""
    try:
        with (gzip.open(path, "rb") if compressed else path.open("rb")) as stream:
            head = stream.read(_HEADER_LIMIT)
    except (OSError, EOFError, zlib.error) as error:
        raise _refuse(role, f"the list is not readable: {error}") from error
    _first_record(head, role, expected)


def _check_footer(footer: bytes, role: str) -> None:
    if _FOOTER_RE.fullmatch(footer) is None:
        raise _refuse(role, "after the blank line that ends the records, only UniProt's closing notice may follow")


def secondary_pairs(data: bytes, *, release_date: str) -> list[tuple[str, str]]:
    """Every (secondary, primary) pair of `sec_ac.txt`, in file order; the record number of a pair is
    its place in the list, from 1.

    The header must state `release_date`, the date UniProt gives the release (the file names no
    release number). Each record is two accessions separated by spaces. Whether an accession is a
    valid identifier is the builder's question, asked of the pairs it keeps.
    """
    role = "secondary"
    offset = _first_record(data[:_HEADER_LIMIT], role, release_date)
    body, blank, footer = data[offset:].partition(b"\n\n")
    if body.startswith(b"\n"):
        body, blank, footer = b"", b"\n", data[offset + 1:]
    elif blank:
        body += b"\n"
    _check_footer(footer, role)
    try:
        text = body.decode("utf-8")
    except UnicodeDecodeError as error:
        raise CrosswalkError("not-utf8", str(error), table=role) from error
    if "\r" in text or (text and not text.endswith("\n")):
        raise _refuse(role, "lines end with a single line feed, the last one included")
    pairs = _PAIR_RE.findall(text)
    if len(pairs) != text.count("\n"):
        for number, line in enumerate(text.split("\n")[:-1], start=1):
            if _PAIR_RE.fullmatch(line) is None:
                raise _refuse(role, f"a record is two accessions separated by spaces, not {line!r}", number)
    return pairs


def scan_deleted(path: Path, role: str, *, compressed: bool, release: str, pattern: str | None,
                 wanted: Set[str]) -> DeletedScan:
    """Read one deletion list once, from start to end, keeping only where the wanted accessions stand.

    `pattern` is the anchored expression every listed accession must match (the registry's own
    for `uniprot`), and `release` the release the header must state. The list is never held in
    memory: it is read in blocks, each checked whole against the pattern. A list that is missing,
    truncated, of another release or holds anything but accessions is refused.
    """
    if pattern is None or not (pattern.startswith("^") and pattern.endswith("$")):
        raise CrosswalkError("registry-pattern", "the registry gives accessions no pattern anchored at both ends",
                             table=role)
    records = re.compile(b"(?:(?:" + pattern[1:-1].encode("ascii") + b")\n)*")
    sought = {accession.encode("ascii") for accession in wanted}
    hits: dict[str, list[int]] = {}
    listed = 0
    footer: bytes | None = None
    try:
        with (gzip.open(path, "rb") if compressed else path.open("rb")) as stream:
            head = stream.read(_HEADER_LIMIT)
            pending = head[_first_record(head, role, release):]
            while True:
                chunk = stream.read(_CHUNK)
                data = pending + chunk
                if footer is not None:
                    footer += data
                    if len(footer) > _HEADER_LIMIT:
                        raise _refuse(role, "records continue after the blank line that ends them")
                else:
                    # A blank line ends the records; a block otherwise ends with its last whole line.
                    ended = 0 if data.startswith(b"\n") else data.find(b"\n\n") + 1
                    if ended or data.startswith(b"\n"):
                        block, footer, pending = data[:ended], data[ended + 1:], b""
                    else:
                        cut = len(data) if not chunk else data.rfind(b"\n") + 1
                        block, pending = data[:cut], data[cut:]
                        if len(pending) > _LINE_LIMIT or (block and not block.endswith(b"\n")):
                            raise _refuse(role, "a record does not end with a line feed",
                                          listed + block.count(b"\n") + 1)
                    if records.fullmatch(block) is None:
                        for number, line in enumerate(block.split(b"\n")[:-1], start=listed + 1):
                            if records.fullmatch(line + b"\n") is None:
                                raise _refuse(role, f"{line[:40]!r} is not an accession", number)
                        raise _refuse(role, "the records are not one accession per line", listed + 1)
                    lines = block.split(b"\n")
                    lines.pop()
                    for found in sought.intersection(lines):
                        hits.setdefault(found.decode("ascii"), []).extend(
                            listed + place for place, line in enumerate(lines, start=1) if line == found)
                    listed += len(lines)
                if not chunk:
                    break
    except (OSError, EOFError, zlib.error) as error:
        raise _refuse(role, f"the list is not readable: {error}") from error
    _check_footer(footer or b"", role)
    return DeletedScan(listed, {accession: tuple(places) for accession, places in sorted(hits.items())})
