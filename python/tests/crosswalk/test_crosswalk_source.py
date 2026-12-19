"""The held HGNC package: its manifest, inventory and the two source tables."""
from __future__ import annotations

import json

import pytest

from science_crosswalk import CrosswalkError, SourceEntry, read_source, write_source_manifest
from science_crosswalk.hgnc_source import parse_complete, parse_withdrawn

from corruption import unlocated
from synthetic_release import COMPLETE_COLUMNS, WITHDRAWN_COLUMNS, tsv


def test_the_manifest_lists_each_file_with_its_role_date_digest_and_evidence(make_release):
    release = make_release()
    manifest = json.loads((release.root / "hgnc/source.json").read_text(encoding="utf-8"))
    assert manifest["schema"] == "science-crosswalk/source/1"
    assert manifest["authority"] == "hgnc"
    by_role = {entry["role"]: entry for entry in manifest["files"]}
    assert set(by_role) == {"complete", "withdrawn"}
    complete = by_role["complete"]
    assert complete["path"] == "hgnc/hgnc_complete_set_2025-09-05.tsv"
    assert complete["date"] == "2025-09-05"
    assert complete["scope"] == "taxon:9606"
    assert complete["format"] == "hgnc-complete-tsv/1"
    assert complete["compression"] == "none"
    assert complete["bytes"] == (release.root / complete["path"]).stat().st_size
    assert complete["sha256"].startswith("sha256:")
    assert complete["evidence"]["path"] == "hgnc/evidence/hgnc_complete_set_2025-09-05.tsv.retrieval.json"
    assert complete["evidence"]["sha256"].startswith("sha256:")
    assert by_role["withdrawn"]["format"] == "hgnc-withdrawn-tsv/1"
    # The manifest never hashes itself, and the package holds it beside the files it lists.
    assert "hgnc/source.json" in release.resources
    assert len(release.resources) == 5


def test_reading_the_package_checks_every_listed_byte(make_release):
    release = make_release()
    source = read_source(release.root)
    assert source.address == release.address
    assert source.dates == {"complete": "2025-09-05", "withdrawn": "2025-09-02"}
    path = release.root / "hgnc/withdrawn_2025-09-02.tsv"
    path.write_bytes(path.read_bytes() + b"HGNC:999\tEntry Withdrawn\tZZZ\t\n")
    with pytest.raises(CrosswalkError) as caught:
        read_source(release.root)
    assert caught.value.code == "source-digest"
    assert caught.value.key == "hgnc/withdrawn_2025-09-02.tsv"


def test_changed_evidence_is_refused(make_release):
    release = make_release()
    (release.root / "hgnc/evidence/withdrawn_2025-09-02.tsv.retrieval.json").write_text("{}\n", encoding="utf-8")
    with pytest.raises(CrosswalkError) as caught:
        read_source(release.root)
    assert caught.value.code == "source-digest"


def test_a_file_the_manifest_does_not_list_changes_the_inventory(make_release):
    release = make_release()
    (release.root / "hgnc/extra.tsv").write_text("x\n", encoding="utf-8")
    with pytest.raises(CrosswalkError) as caught:
        read_source(release.root)
    assert caught.value.code == "unlisted-file"
    assert caught.value.key == "hgnc/extra.tsv"


@pytest.mark.parametrize(
    ("mutate", "code"),
    [
        (lambda m: m.update(schema="science-crosswalk/source/2"), "source-schema"),
        (lambda m: m.update(authority="ensembl"), "source-authority"),
        (lambda m: m["files"].pop(), "source-roles"),
        (lambda m: m["files"].append(dict(m["files"][0])), "source-roles"),
        (lambda m: m["files"][0].update(date="September 2025"), "source-date"),
        (lambda m: m["files"][0].update(scope="taxon:10090"), "source-scope"),
        (lambda m: m["files"][0].update(compression="gzip"), "source-format"),
        (lambda m: m["files"][0].update(format="hgnc-withdrawn-tsv/1"), "source-format"),
        (lambda m: m["files"][0].pop("evidence"), "source-fields"),
        (lambda m: m["files"][0].update(path="../hgnc_complete_set_2025-09-05.tsv"), "source-path"),
        (lambda m: m["files"][0].update(note="extra"), "source-fields"),
        (lambda m: m["files"][0].update(role=["complete"]), "source-fields"),
        (lambda m: m["files"][0].update(path=""), "source-path"),
        (lambda m: m["files"][0].update(path=7), "source-path"),
        (lambda m: m.update(note="extra"), "source-fields"),
        (lambda m: m.update(files={}), "source-fields"),
        (lambda m: m["files"][0]["evidence"].update(note="extra"), "source-fields"),
        (lambda m: m["files"][0].update(evidence="hgnc/evidence.json"), "source-fields"),
        (lambda m: m["files"][0].update(source=""), "source-fields"),
        (lambda m: m["files"][0].update(bytes="12"), "source-fields"),
        (lambda m: m["files"][0].update(bytes=True), "source-fields"),
        (lambda m: m["files"][0].update(sha256="sha256:abc"), "source-fields"),
        (lambda m: m["files"][0]["evidence"].update(sha256="md5:" + "0" * 64), "source-fields"),
        (lambda m: m["files"][0]["evidence"].update(path=m["files"][0]["path"]), "source-path"),
        (lambda m: m["files"][0]["evidence"].update(path="hgnc/source.json"), "source-path"),
    ],
)
def test_a_manifest_outside_the_schema_is_refused(make_release, mutate, code):
    release = make_release()
    path = release.root / "hgnc/source.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    mutate(manifest)
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(CrosswalkError) as caught:
        read_source(release.root)
    assert caught.value.code == code


def test_no_corrupt_manifest_value_escapes_as_a_bare_error(make_release):
    release = make_release()
    path = release.root / "hgnc/source.json"

    def read(manifest):
        path.write_text(json.dumps(manifest), encoding="utf-8")
        read_source(release.root)

    bare, refused = unlocated(json.loads(path.read_text(encoding="utf-8")), read)
    assert bare == [] and refused > 200


@pytest.mark.parametrize("text", [
    '{"schema": ' + "9" * 5000 + "}",
    "[" * 100_000 + "]" * 100_000,
], ids=["an over-long integer", "deep nesting"])
def test_a_manifest_json_cannot_be_read_is_refused(make_release, text):
    release = make_release()
    (release.root / "hgnc/source.json").write_text(text, encoding="utf-8")
    with pytest.raises(CrosswalkError) as caught:
        read_source(release.root)
    assert (caught.value.code, caught.value.table) == ("source-schema", "source")


@pytest.mark.parametrize("field", ["source", "path"])
def test_a_manifest_with_text_utf8_cannot_spell_is_refused(make_release, field):
    release = make_release()
    path = release.root / "hgnc/source.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["files"][0][field] = "hgnc/\ud800"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(CrosswalkError) as caught:
        read_source(release.root)
    assert (caught.value.code, caught.value.table) == ("source-schema", "source")


def test_the_manifest_writer_refuses_an_undated_or_misplaced_entry(tmp_path):
    (tmp_path / "hgnc").mkdir()
    (tmp_path / "hgnc/a.tsv").write_text("x\n", encoding="utf-8")
    (tmp_path / "hgnc/a.json").write_text("{}\n", encoding="utf-8")
    entry = SourceEntry(role="complete", path="hgnc/a.tsv", source="https://example.invalid/latest", date="latest",
                        evidence="hgnc/a.json")
    with pytest.raises(CrosswalkError) as caught:
        write_source_manifest(tmp_path, [entry])
    assert caught.value.code == "source-date"


def test_the_manifest_writer_refuses_a_role_it_does_not_know(tmp_path):
    entry = SourceEntry(role="archive", path="hgnc/a.tsv", source="https://example.invalid/a.tsv", date="2025-09-05",
                        evidence="hgnc/a.json")
    with pytest.raises(CrosswalkError) as caught:
        write_source_manifest(tmp_path, [entry])
    assert (caught.value.code, caught.value.key) == ("source-roles", "hgnc/a.tsv")


def test_the_complete_table_parses_quoted_lists_and_keeps_record_numbers():
    columns, records = parse_complete(tsv(COMPLETE_COLUMNS, [
        ("HGNC:12766", "NSD2", "n", "Approved", '"MMSET|TRX5"', "WHSC1", "7468", "ENSG00000109685", '"O96028|Q9BZ95"'),
        ("HGNC:5", "A1BG", "n", "Approved", "", "", "1", "", ""),
    ]))
    assert columns == COMPLETE_COLUMNS
    first, second = records
    assert (first.record, first.hgnc_id, first.symbol, first.status) == (1, "HGNC:12766", "NSD2", "Approved")
    assert first.alias_symbols == ("MMSET", "TRX5")
    assert first.prev_symbols == ("WHSC1",)
    assert (first.entrez_id, first.ensembl_gene_id, first.uniprot_ids) == ("7468", "ENSG00000109685", "O96028|Q9BZ95")
    assert (second.record, second.alias_symbols, second.ensembl_gene_id) == (2, (), "")


def test_the_withdrawn_table_parses_successor_triples():
    records = parse_withdrawn(tsv(WITHDRAWN_COLUMNS, [
        ("HGNC:6", "Merged/Split", "A1S9T", "HGNC:12469|UBA1|Approved"),
        ("HGNC:131", "Merged/Split", "SPLT", "HGNC:4823|HBA1|Approved, HGNC:4824|HBA2|Approved"),
        ("HGNC:121", "Entry Withdrawn", "UNREL", ""),
    ]))
    assert [r.record for r in records] == [1, 2, 3]
    assert records[0].successors == (("HGNC:12469", "UBA1", "Approved"),)
    assert records[1].successors == (("HGNC:4823", "HBA1", "Approved"), ("HGNC:4824", "HBA2", "Approved"))
    assert records[2].successors == ()


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        (b"hgnc_id\tsymbol\r\nHGNC:5\tA1BG\r\n", "malformed-table"),
        (tsv(COMPLETE_COLUMNS, [("HGNC:5", "A1BG")]), "malformed-table"),
        (tsv(COMPLETE_COLUMNS[:-1], [("HGNC:5", "A1BG", "n", "Approved", "", "", "", "")]), "missing-column"),
        (tsv(COMPLETE_COLUMNS, [("HGNC:5", "A1BG", "n", "Approved", '"A||B"', "", "", "", "")]), "malformed-list"),
        (tsv(COMPLETE_COLUMNS, [("HGNC:5", "A1BG", "n", "Approved", "", "", "", "", "")])[:-1], "malformed-table"),
        (b"\xff\n", "not-utf8"),
        (tsv((*COMPLETE_COLUMNS, "symbol"), [("HGNC:5", "A1BG", "n", "Approved", "", "", "", "", "", "A1BG")]),
         "malformed-table"),
        (tsv(COMPLETE_COLUMNS, [("HGNC:5", "A1BG", '"alpha\nbeta"', "Approved", "", "", "", "", "")]),
         "malformed-table"),
    ],
)
def test_a_complete_table_outside_the_format_stops_the_build(raw, code):
    with pytest.raises(CrosswalkError) as caught:
        parse_complete(raw)
    assert caught.value.code == code
    assert caught.value.table == "complete"


@pytest.mark.parametrize(
    ("raw", "code"),
    [
        (tsv(("HGNC_ID", "STATUS", "WITHDRAWN_SYMBOL", "MERGED_INTO"), []), "missing-column"),
        (tsv(WITHDRAWN_COLUMNS, [("HGNC:6", "Merged/Split", "A1S9T", "HGNC:12469|UBA1")]), "malformed-list"),
        (tsv(WITHDRAWN_COLUMNS, [("HGNC:6", "Merged/Split", "A1S9T", "HGNC:1|A|Approved,HGNC:2|B|Approved")]),
         "malformed-list"),
        (tsv(WITHDRAWN_COLUMNS, [("HGNC:6", "Merged/Split", "A1S9T")]), "malformed-table"),
    ],
)
def test_a_withdrawn_table_outside_the_format_stops_the_build(raw, code):
    with pytest.raises(CrosswalkError) as caught:
        parse_withdrawn(raw)
    assert caught.value.code == code
    assert caught.value.table == "withdrawn"
