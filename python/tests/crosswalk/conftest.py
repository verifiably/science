"""Fixtures that write the synthetic HGNC and UniProt releases as held packages and build G and P from them."""
from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import pytest

from science_crosswalk import SourceEntry, UniprotEntry, write_source_manifest, write_uniprot_manifest

import synthetic_proteins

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


@dataclass(frozen=True)
class Built:
    """A built P: the job's staged inputs, the output root, the address of P and the pins it was built with."""

    inputs: Path
    root: Path
    address: str
    pins: dict[str, str]


def _write_package(root: Path, package: str, release: str, files: dict[str, tuple[str, bytes]]) -> Release:
    """Write the files of a U or D package with a retrieval record each, then its manifest."""
    (root / package / "evidence").mkdir(parents=True)
    entries = []
    for role, (name, data) in files.items():
        (root / package / name).write_bytes(data)
        evidence = f"{package}/evidence/{name}.retrieval.json"
        (root / evidence).write_text(f'{{"url": "https://example.invalid/{name}"}}\n', encoding="utf-8")
        entries.append(UniprotEntry(role=role, path=f"{package}/{name}", source=f"https://example.invalid/{name}",
                                    evidence=evidence))
    written = write_uniprot_manifest(root, package, release, entries)
    return Release(root, written.address, written.resources)


@pytest.fixture
def make_uniprot(tmp_path: Path) -> ReleaseFactory:
    """Write a U package under a fresh directory; keyword arguments replace the default records, the
    bytes of one file, or the release the manifest states."""
    counter = iter(range(1000))

    def make(
        *,
        idmapping: Sequence[Sequence[str]] = synthetic_proteins.IDMAPPING,
        secondary: Sequence[Sequence[str]] = synthetic_proteins.SECONDARY,
        release: str = synthetic_proteins.RELEASE,
        idmapping_bytes: bytes | None = None,
        secondary_bytes: bytes | None = None,
        reldate_bytes: bytes | None = None,
        metalink_bytes: bytes | None = None,
    ) -> Release:
        mapped = synthetic_proteins.idmapping_bytes(idmapping) if idmapping_bytes is None else idmapping_bytes
        return _write_package(tmp_path / f"u{next(counter)}", "uniprot", release, {
            "idmapping": (synthetic_proteins.IDMAPPING_NAME, mapped),
            "metalink": ("RELEASE.metalink", synthetic_proteins.metalink_bytes(mapped, release=release)
                         if metalink_bytes is None else metalink_bytes),
            "reldate": ("reldate.txt", synthetic_proteins.reldate_bytes(release) if reldate_bytes is None
                        else reldate_bytes),
            "secondary": ("sec_ac.txt", synthetic_proteins.secondary_bytes(secondary) if secondary_bytes is None
                          else secondary_bytes),
        })

    return make


@pytest.fixture
def make_deletions(tmp_path: Path) -> ReleaseFactory:
    """Write a D package under a fresh directory; keyword arguments replace the listed accessions,
    the bytes of one list, or the release."""
    counter = iter(range(1000))

    def make(
        *,
        swissprot: Sequence[str] = synthetic_proteins.DELETED_SWISSPROT,
        trembl: Sequence[str] = synthetic_proteins.DELETED_TREMBL,
        release: str = synthetic_proteins.RELEASE,
        swissprot_bytes: bytes | None = None,
        trembl_bytes: bytes | None = None,
    ) -> Release:
        return _write_package(tmp_path / f"d{next(counter)}", "deletions", release, {
            "deleted-swissprot": ("delac_sp.txt", synthetic_proteins.deleted_bytes(
                "delac_sp.txt", swissprot, release=release) if swissprot_bytes is None else swissprot_bytes),
            "deleted-trembl": ("delac_tr.txt.gz", synthetic_proteins.deleted_bytes(
                "DELAC_TR.TXT", trembl, release=release, footer=False, compressed=True)
                if trembl_bytes is None else trembl_bytes),
        })

    return make


@pytest.fixture
def stage_proteins(make_release, make_uniprot, tmp_path):
    """Stage a P job's inputs: a U package beside the G built from the synthetic HGNC release with
    its protein citations. Returns the inputs root and the job's three pins."""
    from science_crosswalk import GENE_FILES, build_genes, dataset_address
    from science_crosswalk.canonical import digest_of

    counter = iter(range(1000))

    def stage(*, approved=synthetic_proteins.APPROVED_WITH_PROTEINS, **uniprot_arguments):
        import shutil

        held = make_release(approved=approved)
        package = make_uniprot(**uniprot_arguments)
        inputs = tmp_path / f"protein-inputs-{next(counter)}"
        shutil.copytree(package.root, inputs)
        build_genes(held.root, inputs, hgnc_dataset=held.address, hgnc_release=COMPLETE_DATE,
                    withdrawn_date=WITHDRAWN_DATE)
        genes = dataset_address(digest_of((inputs / name).read_bytes()) for name in GENE_FILES)
        return inputs, {"uniprot_dataset": package.address, "uniprot_release": uniprot_arguments.get(
            "release", synthetic_proteins.RELEASE), "gene_crosswalk": genes}

    return stage


@pytest.fixture
def build_synthetic_proteins(stage_proteins, tmp_path):
    """Build P from staged synthetic inputs; keyword arguments go to `stage_proteins`."""
    from science_crosswalk import PROTEIN_FILES, build_proteins, dataset_address
    from science_crosswalk.canonical import digest_of

    counter = iter(range(1000))

    def build(**arguments) -> Built:
        inputs, pins = stage_proteins(**arguments)
        root = tmp_path / f"protein-index-{next(counter)}"
        build_proteins(inputs, root, **pins)
        address = dataset_address(digest_of((root / name).read_bytes()) for name in PROTEIN_FILES)
        return Built(inputs, root, address, pins)

    return build


@pytest.fixture
def built_proteins(build_synthetic_proteins) -> Built:
    """The default synthetic release built into P."""
    return build_synthetic_proteins()


@pytest.fixture
def protein_index(built_proteins):
    """The default synthetic P, loaded."""
    from science_crosswalk import load_proteins

    return load_proteins(built_proteins.root, expected=built_proteins.address)
