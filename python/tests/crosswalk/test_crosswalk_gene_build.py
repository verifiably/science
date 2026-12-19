"""Building G from a held HGNC pair: the agreement checks, the rows and what is excluded."""
from __future__ import annotations

import json

import pytest

import refs
from science_crosswalk import CrosswalkError, build_genes
from science_crosswalk.canonical import digest_of, read_lines
from science_crosswalk.genes import build as gene_build

from synthetic_release import APPROVED, RETIRED


def build(release, out, **overrides):
    parameters = {"hgnc_dataset": release.address, "hgnc_release": "2025-09-05", "withdrawn_date": "2025-09-02"}
    parameters.update(overrides)
    return build_genes(release.root, out, **parameters)


def rows_by_id(out):
    return {row["id"]: row for row in read_lines(out / "genes/rows.jsonl", table="rows")}


def test_the_build_writes_three_files_the_manifest_accounts_for(make_release, tmp_path):
    release = make_release()
    manifest = build(release, tmp_path / "out")
    out = tmp_path / "out"
    assert sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()) == [
        "genes/exclusions.jsonl", "genes/manifest.json", "genes/rows.jsonl"]
    assert json.loads((out / "genes/manifest.json").read_text(encoding="utf-8")) == manifest
    assert manifest["schema"] == "science-crosswalk/genes/1"
    assert manifest["rules"] == 2
    assert manifest["taxon"] == 9606
    assert manifest["inputs"] == {"hgnc_dataset": release.address}
    assert manifest["releases"] == {"hgnc": "2025-09-05", "withdrawn_date": "2025-09-02"}
    assert manifest["coverage"] == {"retirements_through": "2025-09-02",
                                    "gap": {"after": "2025-09-02", "through": "2025-09-05"}}
    assert manifest["vocabularies"] == {"hgnc": {"issuer": "external", "release": "2025-09-05"}}
    registry = refs.Registry.default()
    assert manifest["registry"]["fingerprint"] == registry.fingerprint
    assert sorted(manifest["registry"]["schemes"]) == ["ensembl", "hgnc", "hgnc.symbol", "ncbigene"]
    assert manifest["registry"]["schemes"]["hgnc.symbol"]["pattern"] == registry.scheme("hgnc.symbol").pattern
    assert manifest["builder"]["name"] == "verifiably-science-crosswalk"
    assert set(manifest["builder"]["dependencies"]) == {"verifiably-refs", "verifiably-nodes"}
    assert [entry["role"] for entry in manifest["source"]["files"]] == ["complete", "withdrawn"]
    assert manifest["source"]["manifest_sha256"] == digest_of((release.root / "hgnc/source.json").read_bytes())
    for entry in manifest["files"]:
        data = (out / entry["name"]).read_bytes()
        assert (entry["bytes"], entry["sha256"]) == (len(data), digest_of(data))
        assert entry["records"] == data.count(b"\n")
    assert [entry["name"] for entry in manifest["files"]] == ["genes/exclusions.jsonl", "genes/rows.jsonl"]


def test_rows_are_keyed_by_taxon_and_canonical_id_in_code_point_order(make_release, tmp_path):
    build(make_release(), tmp_path / "out")
    rows = read_lines(tmp_path / "out/genes/rows.jsonl", table="rows")
    ids = [row["id"] for row in rows]
    assert ids == sorted(ids)
    assert ids.index("hgnc:101") < ids.index("hgnc:12469") < ids.index("hgnc:6")
    assert {row["taxon"] for row in rows} == {9606}
    assert len(rows) == len(APPROVED) + len(RETIRED)


def test_an_approved_row_holds_its_labels_cross_references_and_raw_protein_strings(make_release, tmp_path):
    build(make_release(), tmp_path / "out")
    row = rows_by_id(tmp_path / "out")["hgnc:12766"]
    assert row == {
        "taxon": 9606, "id": "hgnc:12766", "status": "approved", "symbol": "NSD2",
        "previous": ["WHSC1"], "aliases": ["MMSET", "TRX5"],
        "ensembl": ["ensembl:ENSG00000109685"], "ncbigene": ["ncbigene:7468"],
        "collapsed": [], "uniprot_raw": "O96028", "replacements": [],
        "source": {"role": "complete", "record": 1},
    }


def test_a_retired_row_holds_its_lifecycle_and_direct_replacements(make_release, tmp_path):
    build(make_release(), tmp_path / "out")
    rows = rows_by_id(tmp_path / "out")
    assert rows["hgnc:6"] == {
        "taxon": 9606, "id": "hgnc:6", "status": "merged", "symbol": "A1S9T",
        "previous": [], "aliases": [], "ensembl": [], "ncbigene": [], "collapsed": [], "uniprot_raw": None,
        "replacements": [{"id": "hgnc:12469", "symbol": "UBA1", "status": "approved"}],
        "source": {"role": "withdrawn", "record": 1},
    }
    assert rows["hgnc:121"]["status"] == "withdrawn"
    assert rows["hgnc:121"]["replacements"] == []
    assert rows["hgnc:131"]["status"] == "split"
    assert [r["id"] for r in rows["hgnc:131"]["replacements"]] == ["hgnc:4823", "hgnc:4824"]
    assert rows["hgnc:101"]["replacements"] == [{"id": "hgnc:102", "symbol": "CONVB", "status": "merged"}]
    assert rows["hgnc:141"]["replacements"] == [{"id": "hgnc:142", "symbol": "CHNB", "status": "withdrawn"}]


def test_replacements_are_ordered_by_id_whatever_order_the_source_lists(make_release, tmp_path):
    reversed_split = ("HGNC:131", "Merged/Split", "SPLT", "HGNC:4824|HBA2|Approved, HGNC:4823|HBA1|Approved")
    retired = tuple(reversed_split if row[0] == "HGNC:131" else row for row in RETIRED)
    build(make_release(retired=retired), tmp_path / "out")
    assert [r["id"] for r in rows_by_id(tmp_path / "out")["hgnc:131"]["replacements"]] == ["hgnc:4823", "hgnc:4824"]


def test_labels_outside_the_grammar_are_excluded_with_their_owner_and_position(make_release, tmp_path):
    manifest = build(make_release(), tmp_path / "out")
    exclusions = read_lines(tmp_path / "out/genes/exclusions.jsonl", table="exclusions")
    assert exclusions == [
        {"role": "complete", "record": 11, "owner": "hgnc:303", "field": "alias_symbol", "position": 0,
         "raw": "H4/n", "reason": "label-outside-grammar"},
        {"role": "withdrawn", "record": 9, "owner": "hgnc:151", "field": "symbol", "position": 0,
         "raw": "CCD#", "reason": "label-outside-grammar"},
    ]
    rows = rows_by_id(tmp_path / "out")
    assert rows["hgnc:303"]["aliases"] == ["OLDY"]
    # The retired entry keeps its own label as display evidence; the loader does not index it.
    assert rows["hgnc:151"]["symbol"] == "CCD#"
    complete = manifest["counts"]["complete"]
    assert complete["alias_symbol"] == {"parsed": 5, "indexed": 4, "excluded": 1, "duplicate": 0}
    assert complete["records"] == len(APPROVED)
    assert manifest["counts"]["withdrawn"]["symbol"] == {"parsed": 9, "indexed": 8, "excluded": 1, "duplicate": 0}
    assert manifest["counts"]["withdrawn"]["by_status"] == {"merged": 5, "split": 1, "withdrawn": 3}
    assert manifest["counts"]["exclusions"] == 2
    assert manifest["counts"]["rows"] == len(APPROVED) + len(RETIRED)


def test_protein_strings_are_kept_raw_and_never_checked(make_release, tmp_path):
    approved = (("HGNC:5", "A1BG", "n", "Approved", "", "", "1", "ENSG00000121410", '"not an accession|P04217"'),)
    manifest = build(make_release(approved=approved, retired=()), tmp_path / "out")
    assert rows_by_id(tmp_path / "out")["hgnc:5"]["uniprot_raw"] == "not an accession|P04217"
    assert manifest["counts"]["complete"]["uniprot_ids"] == {"parsed": 1, "retained": 1}
    assert manifest["counts"]["complete"]["unindexed_columns"] == ["name"]


def test_a_versioned_source_ensembl_id_is_indexed_by_its_base_and_recorded(make_release, tmp_path):
    approved = (("HGNC:5", "A1BG", "n", "Approved", "", "", "1", "ENSG00000121410.7", ""),)
    build(make_release(approved=approved, retired=()), tmp_path / "out")
    row = rows_by_id(tmp_path / "out")["hgnc:5"]
    assert row["ensembl"] == ["ensembl:ENSG00000121410"]
    assert row["collapsed"] == [{"field": "ensembl_gene_id", "raw": "ENSG00000121410.7", "version": "7"}]


def test_a_cross_reference_outside_the_gene_tier_is_excluded_not_indexed(make_release, tmp_path):
    approved = (("HGNC:5", "A1BG", "n", "Approved", "", "", "0", "ENST00000263100", ""),)
    manifest = build(make_release(approved=approved, retired=()), tmp_path / "out")
    exclusions = read_lines(tmp_path / "out/genes/exclusions.jsonl", table="exclusions")
    assert [(e["field"], e["raw"], e["reason"]) for e in exclusions] == [
        ("ensembl_gene_id", "ENST00000263100", "cross-reference-outside-tier"),
        ("entrez_id", "0", "cross-reference-outside-tier"),
    ]
    row = rows_by_id(tmp_path / "out")["hgnc:5"]
    assert (row["ensembl"], row["ncbigene"]) == ([], [])
    assert manifest["counts"]["complete"]["entrez_id"] == {"parsed": 1, "indexed": 0, "excluded": 1, "duplicate": 0}


def test_two_builds_of_one_package_are_byte_identical(make_release, tmp_path):
    release = make_release()
    build(release, tmp_path / "a")
    build(release, tmp_path / "b")
    for name in ("genes/manifest.json", "genes/rows.jsonl", "genes/exclusions.jsonl"):
        assert (tmp_path / "a" / name).read_bytes() == (tmp_path / "b" / name).read_bytes()


def test_a_manifest_that_cannot_be_encoded_leaves_no_file_behind(make_release, tmp_path, monkeypatch):
    monkeypatch.setattr(gene_build, "builder_record", lambda: {"version": 0.1})
    with pytest.raises(CrosswalkError) as caught:
        build(make_release(), tmp_path / "out")
    assert caught.value.code == "float-value" and not (tmp_path / "out").exists()


def test_the_same_date_for_both_files_leaves_no_coverage_gap(make_release, tmp_path):
    release = make_release(withdrawn_date="2025-09-05")
    manifest = build(release, tmp_path / "out", withdrawn_date="2025-09-05")
    assert manifest["coverage"] == {"retirements_through": "2025-09-05", "gap": None}


@pytest.mark.parametrize(
    ("overrides", "code"),
    [
        ({"hgnc_dataset": "dataset:sha256:" + "0" * 64}, "input-identity"),
        ({"hgnc_release": "2025-09-06"}, "release-mismatch"),
        ({"withdrawn_date": "2025-09-05"}, "release-mismatch"),
        ({"hgnc_release": "latest"}, "release-mismatch"),
    ],
)
def test_a_pin_that_does_not_match_the_staged_package_is_refused(make_release, tmp_path, overrides, code):
    with pytest.raises(CrosswalkError) as caught:
        build(make_release(), tmp_path / "out", **overrides)
    assert caught.value.code == code
    assert not (tmp_path / "out").exists()


def test_a_withdrawn_file_later_than_the_release_is_refused(make_release, tmp_path):
    release = make_release(withdrawn_date="2025-09-09")
    with pytest.raises(CrosswalkError) as caught:
        build(release, tmp_path / "out", withdrawn_date="2025-09-09")
    assert caught.value.code == "withdrawn-after-release"


@pytest.mark.parametrize("stray", ["stray.tsv", "genes/rows.jsonl"])
def test_a_staged_file_the_source_package_does_not_hold_is_refused(make_release, tmp_path, stray):
    release = make_release()
    (release.root / stray).parent.mkdir(exist_ok=True)
    (release.root / stray).write_text("x\n", encoding="utf-8")
    with pytest.raises(CrosswalkError) as caught:
        build(release, tmp_path / "out")
    assert (caught.value.code, caught.value.table, caught.value.key) == ("unlisted-file", "inputs", stray)
    assert not (tmp_path / "out").exists()


def test_a_staged_link_is_a_staged_file(make_release, tmp_path):
    release = make_release()
    (tmp_path / "elsewhere").mkdir()
    (release.root / "linked").symlink_to(tmp_path / "elsewhere")
    with pytest.raises(CrosswalkError) as caught:
        build(release, tmp_path / "out")
    assert (caught.value.code, caught.value.key) == ("unlisted-file", "linked")


@pytest.mark.parametrize(
    ("approved", "retired", "table", "record"),
    [
        ((*APPROVED, ("HGNC:7", "", "n", "Approved", "", "", "", "", "")), RETIRED, "complete", len(APPROVED) + 1),
        (APPROVED, (*RETIRED, ("HGNC:7", "Entry Withdrawn", "", "")), "withdrawn", len(RETIRED) + 1),
    ],
)
def test_a_source_record_without_a_symbol_stops_the_build(make_release, tmp_path, approved, retired, table, record):
    with pytest.raises(CrosswalkError) as caught:
        build(make_release(approved=approved, retired=retired), tmp_path / "out")
    assert (caught.value.code, caught.value.table, caught.value.key) == ("missing-symbol", table, "hgnc:7")
    assert caught.value.positions == ({"role": table, "record": record, "field": "symbol"},)
    assert not (tmp_path / "out").exists()


def retired_with(*replaced):
    """The default retired rows, with the named ids replaced or added."""
    by_id = {row[0]: row for row in RETIRED}
    by_id.update({row[0]: row for row in replaced})
    return tuple(by_id.values())


@pytest.mark.parametrize(
    ("approved", "retired", "code", "key"),
    [
        (APPROVED, retired_with(("HGNC:6", "Merged/Split", "A1S9T", "HGNC:99999|GONE|Approved")),
         "dangling-replacement", "hgnc:6"),
        (APPROVED, retired_with(("HGNC:6", "Merged/Split", "A1S9T", "HGNC:12469|UBE1|Approved")),
         "replacement-symbol-mismatch", "hgnc:6"),
        (APPROVED, retired_with(("HGNC:6", "Merged/Split", "A1S9T", "HGNC:12469|UBA1|Entry Withdrawn")),
         "replacement-status-mismatch", "hgnc:6"),
        (APPROVED, retired_with(("HGNC:141", "Merged/Split", "CHN", "HGNC:142|CHNB|Approved")),
         "replacement-status-mismatch", "hgnc:141"),
        (APPROVED, retired_with(("HGNC:141", "Merged/Split", "CHN", "HGNC:142|CHNX|Entry Withdrawn")),
         "replacement-symbol-mismatch", "hgnc:141"),
        (APPROVED, retired_with(("HGNC:12766", "Entry Withdrawn", "NSD2", "")), "lifecycle-overlap", "hgnc:12766"),
        (APPROVED, (*RETIRED, ("HGNC:6", "Entry Withdrawn", "A1S9T", "")), "duplicate-id", "hgnc:6"),
        ((*APPROVED, APPROVED[0]), RETIRED, "duplicate-id", "hgnc:12766"),
        (APPROVED, retired_with(("HGNC:012", "Entry Withdrawn", "ZERO", "")), "malformed-id", "HGNC:012"),
        (APPROVED, retired_with(("hgnc:7", "Entry Withdrawn", "LOWER", "")), "malformed-id", "hgnc:7"),
        (APPROVED, retired_with(("HGNC:1234567", "Entry Withdrawn", "LONG", "")), "malformed-id", "HGNC:1234567"),
        (APPROVED, retired_with(("HGNC:121", "Entry Withdrawn", "UNREL", "HGNC:300|OTHER|Approved")),
         "successor-count", "hgnc:121"),
        (APPROVED, retired_with(("HGNC:6", "Merged/Split", "A1S9T", "")), "successor-count", "hgnc:6"),
        (APPROVED, retired_with(("HGNC:131", "Merged/Split", "SPLT", "HGNC:4823|HBA1|Approved, HGNC:4823|HBA2|Approved")),
         "successor-count", "hgnc:131"),
        (APPROVED, retired_with(("HGNC:6", "Retired", "A1S9T", "")), "unknown-status", "hgnc:6"),
        ((*APPROVED, ("HGNC:7", "OLD", "n", "Entry Withdrawn", "", "", "", "", "")), RETIRED, "unknown-status", "hgnc:7"),
        (APPROVED, retired_with(("HGNC:101", "Merged/Split", "CONV", "HGNC:102|CONVB|Merged/Split"),
                                ("HGNC:102", "Merged/Split", "CONVB", "HGNC:101|CONV|Merged/Split")),
         "replacement-cycle", "hgnc:101"),
        (APPROVED, retired_with(("HGNC:6", "Merged/Split", "A1S9T", "HGNC:6|A1S9T|Merged/Split")),
         "replacement-cycle", "hgnc:6"),
    ],
)
def test_broken_lifecycle_evidence_stops_the_build(make_release, tmp_path, approved, retired, code, key):
    release = make_release(approved=approved, retired=retired)
    with pytest.raises(CrosswalkError) as caught:
        build(release, tmp_path / "out")
    assert (caught.value.code, caught.value.key) == (code, key)
    assert caught.value.positions
    assert not (tmp_path / "out").exists()


def test_a_label_that_is_neither_indexed_excluded_nor_a_repeat_stops_the_build(make_release, tmp_path, monkeypatch):
    counted = gene_build._labels

    def lossy(values, *, tally, **rest):
        tally.parsed += 1
        return counted(values, tally=tally, **rest)

    monkeypatch.setattr(gene_build, "_labels", lossy)
    with pytest.raises(CrosswalkError) as caught:
        build(make_release(), tmp_path / "out")
    assert (caught.value.code, caught.value.table) == ("unexplained-loss", "counts")
    assert not list((tmp_path / "out").rglob("*.json*"))


def test_the_checks_are_counted_in_the_manifest(make_release, tmp_path):
    manifest = build(make_release(), tmp_path / "out")
    assert manifest["checks"] == {
        "approved_ids": len(APPROVED), "retired_ids": len(RETIRED),
        "replacement_targets": 7, "distinct_replacements": 7, "approved_targets": 5, "retired_targets": 2,
        "repeated_replacements": 0,
    }


def test_an_exact_repeat_of_one_successor_is_one_successor_and_is_counted(make_release, tmp_path):
    # The admitted 2025-09-02 withdrawn file lists HGNC:35188 twice among HGNC:21128's successors.
    repeat = ("HGNC:6", "Merged/Split", "A1S9T", "HGNC:12469|UBA1|Approved, HGNC:12469|UBA1|Approved")
    split = ("HGNC:131", "Merged/Split", "SPLT", "HGNC:4823|HBA1|Approved, HGNC:4824|HBA2|Approved, HGNC:4823|HBA1|Approved")
    manifest = build(make_release(retired=retired_with(repeat, split)), tmp_path / "out")
    rows = rows_by_id(tmp_path / "out")
    assert rows["hgnc:6"]["status"] == "merged"
    assert rows["hgnc:6"]["replacements"] == [{"id": "hgnc:12469", "symbol": "UBA1", "status": "approved"}]
    assert [r["id"] for r in rows["hgnc:131"]["replacements"]] == ["hgnc:4823", "hgnc:4824"]
    assert manifest["checks"]["replacement_targets"] == 9
    assert manifest["checks"]["distinct_replacements"] == 7
    assert manifest["checks"]["repeated_replacements"] == 2
