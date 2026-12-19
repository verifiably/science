"""UniProt's own statements of a release: `reldate.txt` and a directory's `RELEASE.metalink`."""
from __future__ import annotations

import re
import xml.etree.ElementTree as ElementTree
from dataclasses import dataclass

from science_crosswalk.errors import CrosswalkError

__all__ = ["ListedFile", "RELEASE_RE", "listed_file", "release_and_date"]

RELEASE_RE = re.compile(r"[0-9]{4}_[0-9]{2}")
_DATED_RE = re.compile(r"Release ([0-9]{4}_[0-9]{2}) of ([0-9]{2}-[A-Z][a-z]{2}-[0-9]{4})")
_NAMED_RE = re.compile(r"Release ([0-9]{4}_[0-9]{2})")
_METALINK = "{http://www.metalinker.org/}"


@dataclass(frozen=True)
class ListedFile:
    """What a metalink says of one file: the release it belongs to, its size and its MD5."""

    release: str
    size: int
    md5: str


def _text(data: bytes, table: str) -> str:
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise CrosswalkError("not-utf8", str(error), table=table) from error


def release_and_date(data: bytes) -> tuple[str, str]:
    """The release and its date as `reldate.txt` states them, such as `2026_04` and `04-Nov-2026`.

    Every release the file names must be the same one, and every dated line the same date."""
    text = _text(data, "reldate")
    releases = set(_NAMED_RE.findall(text))
    dated = set(_DATED_RE.findall(text))
    if len(releases) != 1 or len(dated) != 1:
        raise CrosswalkError("release-evidence", "reldate.txt must name one release and one date for it",
                             table="reldate")
    return dated.pop()


def listed_file(data: bytes, name: str) -> ListedFile:
    """The metalink's entry for the file `name`: the release of the listing, and the file's size and MD5."""
    def refuse(detail: str) -> CrosswalkError:
        return CrosswalkError("release-evidence", detail, table="metalink", key=name)

    if b"<!" in data.replace(b"<!--", b""):
        raise refuse("the metalink declares a document type or an entity")
    try:
        root = ElementTree.fromstring(_text(data, "metalink"))
    except ElementTree.ParseError as error:
        raise refuse(f"the metalink is not XML: {error}") from error
    release = root.findtext(f"{_METALINK}version") or ""
    if RELEASE_RE.fullmatch(release) is None:
        raise refuse(f"the metalink names no release: {release!r}")
    entries = [entry for entry in root.iterfind(f"{_METALINK}files/{_METALINK}file") if entry.get("name") == name]
    if len(entries) != 1:
        raise refuse(f"the metalink lists the file {len(entries)} times")
    size = entries[0].findtext(f"{_METALINK}size") or ""
    hashes = [found.text or "" for found in entries[0].iterfind(f"{_METALINK}verification/{_METALINK}hash")
              if found.get("type") == "md5"]
    if not size.isascii() or not size.isdigit() or len(hashes) != 1 or re.fullmatch("[0-9a-f]{32}", hashes[0]) is None:
        raise refuse("the metalink entry gives no size or no MD5")
    return ListedFile(release, int(size), hashes[0])
