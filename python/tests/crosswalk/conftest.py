"""Fixtures that write the synthetic HGNC release pair as an H package and build G from it."""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest

from science_crosswalk import SourceEntry, write_source_manifest

from synthetic_release import (
    APPROVED, COMPLETE_COLUMNS, COMPLETE_DATE, RETIRED, WITHDRAWN_COLUMNS, WITHDRAWN_DATE, tsv,
)


@dataclass(frozen=True)
class Release:
    """A written H package: its root, the names it holds and its dataset address."""

    root: Path
    address: str
    resources: tuple[str, ...]


ReleaseFactory = Callable[..., Release]


@pytest.fixture
def make_release(tmp_path: Path) -> ReleaseFactory:
    """Write an H package under a fresh directory; keyword arguments replace the default rows or dates."""
    counter = iter(range(1000))

    def make(
        *,
        approved: Sequence[Sequence[str]] = APPROVED,
        retired: Sequence[Sequence[str]] = RETIRED,
        complete_date: str = COMPLETE_DATE,
        withdrawn_date: str = WITHDRAWN_DATE,
        complete_bytes: bytes | None = None,
        withdrawn_bytes: bytes | None = None,
    ) -> Release:
        root = tmp_path / f"h{next(counter)}"
        package = root / "hgnc"
        (package / "evidence").mkdir(parents=True)
        entries = []
        for role, date, columns, rows, raw in (
            ("complete", complete_date, COMPLETE_COLUMNS, approved, complete_bytes),
            ("withdrawn", withdrawn_date, WITHDRAWN_COLUMNS, retired, withdrawn_bytes),
        ):
            stem = "hgnc_complete_set" if role == "complete" else "withdrawn"
            name = f"hgnc/{stem}_{date}.tsv"
            (root / name).write_bytes(tsv(columns, rows) if raw is None else raw)
            evidence = f"hgnc/evidence/{stem}_{date}.tsv.retrieval.json"
            (root / evidence).write_text(f'{{"url": "https://example.invalid/{stem}_{date}.tsv"}}\n', encoding="utf-8")
            entries.append(SourceEntry(role=role, path=name, source=f"https://example.invalid/{stem}_{date}.tsv",
                                       date=date, evidence=evidence))
        written = write_source_manifest(root, entries)
        return Release(root, written.address, written.resources)

    return make


@pytest.fixture
def make_index(make_release, tmp_path):
    """Build a synthetic release into G and load it; keyword arguments go to `make_release`."""
    from science_crosswalk import GENE_FILES, build_genes, dataset_address, load_genes
    from science_crosswalk.canonical import digest_of

    counter = iter(range(1000))

    def make(**release_arguments):
        release = make_release(**release_arguments)
        root = tmp_path / f"gene-index-{next(counter)}"
        build_genes(release.root, root, hgnc_dataset=release.address, hgnc_release=COMPLETE_DATE,
                    withdrawn_date=WITHDRAWN_DATE)
        names = GENE_FILES
        return load_genes(root, expected=dataset_address(digest_of((root / name).read_bytes()) for name in names))

    return make


@pytest.fixture
def gene_index(make_index):
    """The default synthetic release built into G and loaded."""
    return make_index()
