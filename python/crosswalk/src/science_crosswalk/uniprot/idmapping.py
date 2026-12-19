"""UniProt's long-form idmapping file: one accession, identifier type and value per line."""
from __future__ import annotations

import gzip
import zlib
from collections.abc import Iterator
from pathlib import Path

from science_crosswalk.errors import CrosswalkError

__all__ = ["idmapping_records"]

ROLE = "idmapping"


def idmapping_records(path: Path) -> Iterator[tuple[int, str, str, str]]:
    """Each record of the gzip-compressed file as (record number from 1, accession, type, value).

    A record is three non-empty tab-separated cells on a line ended by a single line feed. The
    accession is whatever column one holds, an entry or one of its isoforms; nothing is grouped here.
    """
    def refuse(detail: str, number: int) -> CrosswalkError:
        return CrosswalkError("malformed-table", detail, table=ROLE, key=f"record {number}",
                              positions=[{"role": ROLE, "record": number}])

    number = 0
    try:
        with gzip.open(path, "rb") as stream:
            for number, raw in enumerate(stream, start=1):
                if not raw.endswith(b"\n") or b"\r" in raw:
                    raise refuse("lines end with a single line feed, the last one included", number)
                try:
                    cells = raw[:-1].decode("utf-8").split("\t")
                except UnicodeDecodeError as error:
                    raise CrosswalkError("not-utf8", str(error), table=ROLE, key=f"record {number}") from error
                if len(cells) != 3 or any(cell == "" or cell != cell.strip() for cell in cells):
                    raise refuse(f"expected three non-empty cells, found {cells!r}", number)
                yield number, cells[0], cells[1], cells[2]
    except (OSError, EOFError, zlib.error) as error:
        raise refuse(f"the file is not readable gzip: {error}", number + 1) from error
