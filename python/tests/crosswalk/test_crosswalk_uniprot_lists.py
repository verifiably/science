"""UniProt's plain accession lists: the secondary index read whole, the deletion lists scanned once."""
from __future__ import annotations

import gzip

import pytest

import refs
from science_crosswalk import CrosswalkError
from science_crosswalk.uniprot import accession_lists
from science_crosswalk.uniprot.accession_lists import DeletedScan, scan_deleted, secondary_pairs
from science_crosswalk.uniprot.idmapping import idmapping_records

import synthetic_proteins
from synthetic_proteins import DATE, DELETED_SWISSPROT, DELETED_TREMBL, RELEASE, SECONDARY, deleted_bytes, secondary_bytes

PATTERN = refs.Registry.default().scheme("uniprot").pattern
FOOTER = synthetic_proteins._FOOTER.encode()


# --- the secondary accession list ---------------------------------------------------------------

def test_every_pair_is_read_in_file_order():
    assert secondary_pairs(secondary_bytes(), release_date=DATE) == [tuple(pair) for pair in SECONDARY]
    assert secondary_pairs(secondary_bytes(()), release_date=DATE) == []


def test_a_closing_notice_after_a_blank_line_is_not_a_record():
    assert secondary_pairs(secondary_bytes() + b"\n" + FOOTER, release_date=DATE) == [tuple(pair) for pair in SECONDARY]
    assert secondary_pairs(secondary_bytes(()) + b"\n" + FOOTER, release_date=DATE) == []


def test_the_list_must_state_the_date_of_the_release():
    with pytest.raises(CrosswalkError) as caught:
        secondary_pairs(secondary_bytes(date="01-Oct-2026"), release_date=DATE)
    assert (caught.value.code, caught.value.table) == ("release-mismatch", "secondary")


@pytest.mark.parametrize(("data", "record"), [
    (secondary_bytes() + b"Q9ZZZ4 P69905 P17861\n", 7),
    (secondary_bytes() + b"Q9ZZZ4\n", 7),
    (secondary_bytes() + b"q9zzz4                        P69905\n", 7),
    (secondary_bytes() + b"Q9ZZZ4\tP69905\n", 7),
    (secondary_bytes() + b" Q9ZZZ4 P69905\n", 7),
    (secondary_bytes() + b"Q9ZZZ4 P69905", None),
    (secondary_bytes().replace(b"\nQ9ZZZ1", b"\r\nQ9ZZZ1"), None),
    (secondary_bytes() + b"\nQ9ZZZ4                        P69905\n", None),
    (secondary_bytes() + b"\n" + FOOTER + b"Q9ZZZ4                        P69905\n", None),
    (secondary_bytes(name="delac_sp.txt"), None),
    (secondary_bytes().replace(b"Name:", b"Title:"), None),
    (secondary_bytes().replace(b"Release:     " + DATE.encode(), b"Release:     " + DATE.encode() + b"\nRelease: x"),
     None),
    (secondary_bytes().replace(b"____________                  __________\n", b""), None),
    (secondary_bytes().replace(b"Secondary AC                  Primary AC", b"Accession number"), None),
], ids=["three accessions", "one accession", "lower case", "a tab", "a leading space", "no final line feed",
        "a carriage return", "records after the blank line", "records after the notice", "another list's name",
        "no name", "two releases", "no rule", "another list's columns"])
def test_a_malformed_secondary_list_is_refused_with_its_place(data, record):
    with pytest.raises(CrosswalkError) as caught:
        secondary_pairs(data, release_date=DATE)
    assert (caught.value.code, caught.value.table) == ("malformed-list", "secondary")
    assert caught.value.positions == (() if record is None else ({"role": "secondary", "record": record},))


# --- the deletion lists -------------------------------------------------------------------------

def scan(tmp_path, data, role="deleted-swissprot", *, wanted=("Q9ZZZ9",), release=RELEASE, compressed=False,
         pattern=PATTERN):
    path = tmp_path / "list"
    path.write_bytes(data)
    return scan_deleted(path, role, compressed=compressed, release=release, pattern=pattern, wanted=frozenset(wanted))


def test_a_scan_keeps_only_where_the_wanted_accessions_stand(tmp_path):
    assert scan(tmp_path, deleted_bytes("delac_sp.txt", DELETED_SWISSPROT), wanted=("Q9ZZZ9", "P69905")) == DeletedScan(
        2, {"Q9ZZZ9": (2,)})
    trembl = deleted_bytes("DELAC_TR.TXT", DELETED_TREMBL, footer=False, compressed=True)
    assert scan(tmp_path, trembl, "deleted-trembl", wanted=("Q9ZZZ7", "Q9ZZZ9"), compressed=True) == DeletedScan(
        4, {"Q9ZZZ7": (3, 4)})
    assert scan(tmp_path, deleted_bytes("delac_sp.txt", ())) == DeletedScan(0, {})
    assert scan(tmp_path, deleted_bytes("delac_sp.txt", (), footer=False)) == DeletedScan(0, {})


@pytest.mark.parametrize("chunk", [1, 7, 64, 1000, 1 << 16])
@pytest.mark.parametrize("footer", [True, False])
def test_a_list_longer_than_one_block_is_read_the_same_at_every_block_size(tmp_path, monkeypatch, chunk, footer):
    accessions = [f"P{number % 3000:05d}" for number in range(7000)]
    wanted = ("P00000", "P02999", "P01234", "Q9ZZZ9")
    expected = {accession: tuple(place for place, listed in enumerate(accessions, start=1) if listed == accession)
                for accession in wanted[:3]}
    monkeypatch.setattr(accession_lists, "_CHUNK", chunk)
    monkeypatch.setattr(accession_lists, "_HEADER_LIMIT", 512)
    data = deleted_bytes("delac_sp.txt", accessions, footer=footer)
    assert scan(tmp_path, data, wanted=wanted) == DeletedScan(7000, expected)
    assert scan(tmp_path, gzip.compress(data), wanted=wanted, compressed=True) == DeletedScan(7000, expected)


@pytest.mark.parametrize("chunk", [5, 1 << 20])
def test_a_list_of_another_release_is_refused(tmp_path, monkeypatch, chunk):
    monkeypatch.setattr(accession_lists, "_CHUNK", chunk)
    with pytest.raises(CrosswalkError) as caught:
        scan(tmp_path, deleted_bytes("delac_sp.txt", DELETED_SWISSPROT, release="2026_03"))
    assert (caught.value.code, caught.value.table) == ("release-mismatch", "deleted-swissprot")
    with pytest.raises(CrosswalkError) as caught:
        scan(tmp_path, deleted_bytes("delac_sp.txt", DELETED_SWISSPROT).replace(b" of " + DATE.encode(), b""))
    assert caught.value.code == "release-mismatch"


LONG = tuple(f"P{number:05d}" for number in range(4000))


@pytest.mark.parametrize(("data", "record"), [
    (deleted_bytes("delac_sp.txt", ("A0AV18", "q9zzz9")), 2),
    (deleted_bytes("delac_sp.txt", ("A0AV18", "Q9ZZZ9 ")), 2),
    (deleted_bytes("delac_sp.txt", ("A0AV18", "P6990")), 2),
    (deleted_bytes("delac_sp.txt", (*LONG, "A0AV18-2", "Q9ZZZ9")), 4001),
    (deleted_bytes("delac_sp.txt", (*LONG, "Q9ZZZ9"), footer=False)[:-1], 4001),
    (deleted_bytes("delac_sp.txt", LONG, footer=False) + b"\r\n", 4001),
    (deleted_bytes("delac_sp.txt", LONG) + b"Q9ZZZ9\n", None),
    (deleted_bytes("delac_sp.txt", LONG, footer=False) + b"\nQ9ZZZ9\n", None),
    (deleted_bytes("delac_sp.txt", LONG) + b"x" * 40000, None),
    (deleted_bytes("DELAC_TR.TXT", DELETED_SWISSPROT), None),
    (deleted_bytes("delac_sp.txt", DELETED_SWISSPROT).replace(b"Accession number", b"Accession"), None),
    (b"", None),
], ids=["lower case", "a trailing space", "not an accession", "an isoform far into the list", "no final line feed",
        "a carriage return", "a record after the notice", "a record after the blank line", "a long tail",
        "the other list's name", "other columns", "an empty file"])
@pytest.mark.parametrize("chunk", [9, 1 << 20])
def test_a_malformed_deletion_list_is_refused_with_its_place(tmp_path, monkeypatch, chunk, data, record):
    monkeypatch.setattr(accession_lists, "_CHUNK", chunk)
    with pytest.raises(CrosswalkError) as caught:
        scan(tmp_path, data)
    assert (caught.value.code, caught.value.table) == ("malformed-list", "deleted-swissprot")
    assert caught.value.positions == (() if record is None else ({"role": "deleted-swissprot", "record": record},))


def test_a_truncated_or_missing_compressed_list_is_refused(tmp_path):
    whole = deleted_bytes("DELAC_TR.TXT", LONG, footer=False, compressed=True)
    for data in (whole[:len(whole) // 2], whole[:-4], b"not gzip at all"):
        with pytest.raises(CrosswalkError) as caught:
            scan(tmp_path, data, "deleted-trembl", compressed=True)
        assert (caught.value.code, caught.value.table) == ("malformed-list", "deleted-trembl")
    with pytest.raises(CrosswalkError) as caught:
        scan_deleted(tmp_path / "absent", "deleted-trembl", compressed=True, release=RELEASE, pattern=PATTERN,
                     wanted=frozenset())
    assert caught.value.code == "malformed-list"


def test_a_short_list_with_no_final_line_feed_is_refused_at_its_last_record(tmp_path):
    # The whole list arrives in one read, so the unfinished record is not the first of its block.
    with pytest.raises(CrosswalkError) as caught:
        scan(tmp_path, deleted_bytes("delac_sp.txt", DELETED_SWISSPROT, footer=False)[:-1])
    assert caught.value.code == "malformed-list"
    assert caught.value.positions == ({"role": "deleted-swissprot", "record": 2},)


def test_a_line_longer_than_the_limit_is_refused_before_it_is_held(tmp_path, monkeypatch):
    # No accession is this long in a real list; the small limit shows that an unbroken line is not gathered whole.
    monkeypatch.setattr(accession_lists, "_CHUNK", 1)
    monkeypatch.setattr(accession_lists, "_HEADER_LIMIT", 512)
    monkeypatch.setattr(accession_lists, "_LINE_LIMIT", 4)
    listed = deleted_bytes("delac_sp.txt", [f"P{number:05d}" for number in range(200)])
    with pytest.raises(CrosswalkError) as caught:
        scan(tmp_path, listed)
    assert caught.value.code == "malformed-list" and "line feed" in caught.value.detail
    monkeypatch.setattr(accession_lists, "_LINE_LIMIT", 6)
    assert scan(tmp_path, listed).listed == 200


def test_a_closing_notice_longer_than_the_limit_is_refused(tmp_path, monkeypatch):
    # Every added line is one the notice may hold, so only the bound on what follows the records refuses it.
    monkeypatch.setattr(accession_lists, "_CHUNK", 64)
    monkeypatch.setattr(accession_lists, "_HEADER_LIMIT", 512)
    listed = deleted_bytes("delac_sp.txt", DELETED_SWISSPROT)
    assert scan(tmp_path, listed).listed == 2
    with pytest.raises(CrosswalkError) as caught:
        scan(tmp_path, listed + b"-----\n" * 200)
    assert (caught.value.code, caught.value.positions) == ("malformed-list", ())


@pytest.mark.parametrize("pattern", ["[A-Z0-9]+", "^[A-Z0-9]+", None])
def test_a_missing_or_unanchored_pattern_is_refused(tmp_path, pattern):
    with pytest.raises(CrosswalkError) as caught:
        scan(tmp_path, deleted_bytes("delac_sp.txt", DELETED_SWISSPROT), pattern=pattern)
    assert caught.value.code == "registry-pattern"


# --- the idmapping file -------------------------------------------------------------------------

def test_idmapping_records_are_numbered_from_one(tmp_path):
    path = tmp_path / "idmapping.dat.gz"
    path.write_bytes(synthetic_proteins.idmapping_bytes())
    records = list(idmapping_records(path))
    assert records[0] == (1, "P69905", "UniProtKB-ID", "HBA_HUMAN")
    assert records[-1] == (46, "P69905", "Ensembl_PRO", "ENSP00000251595.6")
    assert len(records) == len(synthetic_proteins.IDMAPPING)


@pytest.mark.parametrize(("raw", "record"), [
    (b"P69905\tUniProtKB-ID\n", 1),
    (b"P69905\tUniProtKB-ID\tHBA_HUMAN\tx\n", 1),
    (b"P69905\tUniProtKB-ID\t\n", 1),
    (b"P69905\tUniProtKB-ID\t HBA_HUMAN\n", 1),
    (b"P69905\tUniProtKB-ID\tHBA_HUMAN\r\n", 1),
    (b"P69905\tUniProtKB-ID\tHBA_HUMAN\nP69905\tNCBI_TaxID\t9606", 2),
    (b"P69905\tUniProtKB-ID\tHBA_HUMAN\n\n", 2),
])
def test_a_malformed_idmapping_record_is_refused_with_its_place(tmp_path, raw, record):
    path = tmp_path / "idmapping.dat.gz"
    path.write_bytes(gzip.compress(raw))
    with pytest.raises(CrosswalkError) as caught:
        list(idmapping_records(path))
    assert (caught.value.code, caught.value.table) == ("malformed-table", "idmapping")
    assert caught.value.positions == ({"role": "idmapping", "record": record},)


def test_an_idmapping_file_that_is_not_gzip_or_not_utf8_is_refused(tmp_path):
    path = tmp_path / "idmapping.dat.gz"
    path.write_bytes(b"P69905\tUniProtKB-ID\tHBA_HUMAN\n")
    with pytest.raises(CrosswalkError) as caught:
        list(idmapping_records(path))
    assert caught.value.code == "malformed-table"
    path.write_bytes(gzip.compress(b"P69905\tUniProtKB-ID\t\xff\n"))
    with pytest.raises(CrosswalkError) as caught:
        list(idmapping_records(path))
    assert caught.value.code == "not-utf8"
    whole = synthetic_proteins.idmapping_bytes()
    path.write_bytes(whole[:-8])
    with pytest.raises(CrosswalkError) as caught:
        list(idmapping_records(path))
    assert caught.value.code == "malformed-table"
