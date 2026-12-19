"""Explaining missed UniProt accessions from the held deletion lists: a second job over a mapping record."""
from __future__ import annotations

import copy
import json
import shutil

import pytest

from science_crosswalk import (
    CrosswalkError, EXPLAINED_NAME, dataset_address, eligible_misses, explain, explain_misses, map_table,
)
from science_crosswalk import deletions as deletions_module
from science_crosswalk.canonical import decode_lines, digest_of, encode_line, read_lines

from synthetic_proteins import DELETED_TREMBL, RELEASE, deleted_bytes
from synthetic_release import tsv

# Q9ZZZ9 is only in the Swiss-Prot deletion fixture, Q9ZZZ7 twice in the TrEMBL one, Q9ZZZ8 in neither.
KEYS = ("P69905", "Q9ZZZ9", "Q9ZZZ7", "Q9ZZZ8", "Q9ZZZ9", "O00633", "Q9ZZZ1", "", "P69905-1")


@pytest.fixture
def mapped(built_proteins, tmp_path):
    """Map a column of keys against the synthetic P. Returns a factory giving the bytes of M."""
    def mapping(keys=KEYS, *, scheme="uniprot", rule="literal") -> bytes:
        inputs = tmp_path / "map-inputs"
        if inputs.exists():
            shutil.rmtree(inputs)
        shutil.copytree(built_proteins.root, inputs)
        data = tsv(("protein",), tuple((key,) for key in keys))
        (inputs / "keys.tsv").write_bytes(data)
        out = tmp_path / "map-out"
        map_table(inputs, out, {
            "input_dataset": dataset_address([digest_of(data)]), "input_resource": "keys.tsv", "tier": "protein",
            "protein_crosswalk": built_proteins.address, "key_column": "protein", "key_scheme": scheme,
            "key_version_rule": rule})
        return (out / "mapping.jsonl").read_bytes()

    return mapping


@pytest.fixture
def staged(mapped, make_deletions, tmp_path):
    """Stage an explanation job: M beside a D package. Returns a factory for the inputs and parameters."""
    counter = iter(range(1000))

    def stage(mapping: bytes | None = None, **deletion_arguments):
        mapping = mapped() if mapping is None else mapping
        package = make_deletions(**deletion_arguments)
        inputs = tmp_path / f"explain-inputs-{next(counter)}"
        shutil.copytree(package.root, inputs)
        (inputs / "mapping.jsonl").write_bytes(mapping)
        return inputs, {"mapping_dataset": dataset_address([digest_of(mapping)]),
                        "deletions_dataset": package.address, "uniprot_release": RELEASE}

    return stage


def lines_of(data: bytes):
    return decode_lines(data, table="mapping")


# --- which misses are checked -------------------------------------------------------------------

def test_only_missed_bare_accessions_are_eligible_each_once_in_order(mapped):
    assert eligible_misses(lines_of(mapped())) == ["Q9ZZZ9", "Q9ZZZ7", "Q9ZZZ8"]


@pytest.mark.parametrize(("keys", "scheme", "rule"), [
    (("P69905-9", "Q9ZZZ9-2"), "uniprot.isoform", "literal"),
    (("ENSP00000999999.1", "ENSP00000368165.1"), "ensembl", "exact-version"),
    (("NP_999999.1",), "refseq", "exact-version"),
    (("P69905", "O00633", "Q9ZZZ1", "Q9ZZZ2", "", "P6990"), "uniprot", "literal"),
], ids=["isoform suffixes", "Ensembl proteins", "RefSeq proteins", "hits, ambiguity, policy rejections and refusals"])
def test_no_other_miss_is_ever_checked_against_the_deletion_lists(mapped, staged, tmp_path, keys, scheme, rule):
    mapping = mapped(keys, scheme=scheme, rule=rule)
    assert eligible_misses(lines_of(mapping)) == []
    # With nothing to explain the job is not needed, and refuses instead of reading the lists.
    inputs, parameters = staged(mapping)
    with pytest.raises(CrosswalkError) as caught:
        explain_misses(inputs, tmp_path / "out", parameters)
    assert (caught.value.code, caught.value.table) == ("no-eligible-miss", "mapping")
    assert not (tmp_path / "out").exists()


def test_a_gene_line_is_never_eligible(gene_index):
    from science_crosswalk import Column, Policy, Table, map_rows

    table = Table("dataset:sha256:" + "5" * 64, "a.tsv", Column("s", "hgnc.symbol"))
    assert eligible_misses(map_rows(gene_index, table, [("0", {"s": "NOPE"})], Policy())) == []


# --- the pure explanation -----------------------------------------------------------------------

MISS = {"position": 0, "raw": "Q9ZZZ9", "key": "uniprot:Q9ZZZ9", "lookup": "uniprot:Q9ZZZ9", "operation": "literal",
        "version": None, "outcome": "not-found", "match": None, "status": None, "selected": None, "evidence": [],
        "candidates": [], "shadowed": [], "history": [], "replacements": [], "chain": [], "available": [],
        "reasons": ["deletion-not-consulted"]}
LISTS = ["deleted-swissprot", "deleted-trembl"]


def test_a_listed_accession_is_withdrawn_as_deleted_with_global_scope_and_no_replacement():
    before = copy.deepcopy(MISS)
    explained = explain(MISS, {"release": RELEASE, "lists": LISTS, "hits": [{"role": "deleted-swissprot", "record": 2}]})
    assert MISS == before
    assert explained == {
        **MISS, "outcome": "withdrawn", "status": "deleted", "reasons": ["deleted-accession"],
        "evidence": [{"role": "deleted-swissprot", "record": 2, "row_key": "uniprot:Q9ZZZ9", "field": "accession"}],
        "deletion": {"release": RELEASE, "lists": LISTS, "scope": "global", "taxon": None,
                     "prior": {"outcome": "not-found", "reasons": ["deletion-not-consulted"]}},
    }
    assert (explained["selected"], explained["replacements"]) == (None, [])


def test_an_accession_in_neither_list_stays_not_found_for_a_checked_reason():
    explained = explain(MISS, {"release": RELEASE, "lists": LISTS, "hits": []})
    assert explained == {
        **MISS, "reasons": ["absent-from-human-index-and-deletion-lists"],
        "deletion": {"release": RELEASE, "lists": LISTS, "scope": "global", "taxon": None,
                     "prior": {"outcome": "not-found", "reasons": ["deletion-not-consulted"]}},
    }


@pytest.mark.parametrize("change", [
    {"outcome": "resolved"}, {"outcome": "ambiguous", "reasons": ["several-primaries"]},
    {"reasons": ["unknown-isoform"]}, {"reasons": ["version-mismatch"]}, {"reasons": []},
])
def test_only_an_unconsulted_miss_is_explained(change):
    with pytest.raises(CrosswalkError) as caught:
        explain({**MISS, **change}, {"release": RELEASE, "lists": LISTS, "hits": []})
    assert caught.value.code == "not-a-miss"


# --- the job ------------------------------------------------------------------------------------

def test_the_design_example_a_deleted_accession_is_withdrawn_and_rejected(mapped, staged, tmp_path):
    # In M the mapper has not read the deletion lists.
    mapping = mapped(("Q9ZZZ9",))
    (first,) = lines_of(mapping)
    assert (first["outcome"], first["accepted"], first["reasons"]) == ("not-found", False, ["deletion-not-consulted"])
    inputs, parameters = staged(mapping)
    summary = explain_misses(inputs, tmp_path / "out", parameters)
    (line,) = read_lines(tmp_path / "out" / EXPLAINED_NAME, table="mapping")
    assert (line["outcome"], line["accepted"], line["reasons"], line["overrides"]) == (
        "withdrawn", False, ["deleted-accession"], [])
    part = line["parts"][0]
    assert (part["outcome"], part["status"], part["reasons"], part["selected"], part["replacements"]) == (
        "withdrawn", "deleted", ["deleted-accession"], None, [])
    assert part["evidence"] == [{"role": "deleted-swissprot", "record": 2, "row_key": "uniprot:Q9ZZZ9",
                                 "field": "accession"}]
    assert part["deletion"] == {"release": RELEASE, "lists": ["deleted-swissprot", "deleted-trembl"],
                                "scope": "global", "taxon": None,
                                "prior": {"outcome": "not-found", "reasons": ["deletion-not-consulted"]}}
    assert line["explained"] == {"mapping": parameters["mapping_dataset"],
                                 "deletions": parameters["deletions_dataset"], "release": RELEASE}
    assert (summary["misses"], summary["deleted"], summary["absent"], summary["distinct"]) == (1, 1, 0, 1)


def test_every_occurrence_is_explained_in_order_and_nothing_else_changes(mapped, staged, tmp_path):
    mapping = mapped()
    inputs, parameters = staged(mapping)
    summary = explain_misses(inputs, tmp_path / "out", parameters)
    before, after = lines_of(mapping), read_lines(tmp_path / "out" / EXPLAINED_NAME, table="mapping")
    assert [(line.get("outcome"), line["accepted"], line["reasons"]) for line in after] == [
        ("resolved", True, []),
        ("withdrawn", False, ["deleted-accession"]),                               # the Swiss-Prot list
        ("withdrawn", False, ["deleted-accession"]),                               # the TrEMBL list
        ("not-found", False, ["absent-from-human-index-and-deletion-lists"]),      # a checked absence
        ("withdrawn", False, ["deleted-accession"]),                               # a repeated miss
        ("ambiguous", False, ["several-primaries"]),
        ("resolved", False, ["secondary-accession"]),
        (None, False, ["missing-key"]),
        (None, False, ["malformed-id"]),
    ]
    # An accession listed twice keeps both places; a repeated miss gets the same evidence each time.
    assert [evidence["record"] for evidence in after[2]["parts"][0]["evidence"]] == [3, 4]
    assert after[2]["parts"][0]["evidence"][0]["role"] == "deleted-trembl"
    assert after[1]["parts"] == after[4]["parts"]
    assert after[3]["parts"][0]["evidence"] == []
    # Prior outcome, reason and policy are preserved; every line names M, D and the checked release.
    provenance = {"mapping": parameters["mapping_dataset"], "deletions": parameters["deletions_dataset"],
                  "release": RELEASE}
    for old, new in zip(before, after, strict=True):
        assert new["explained"] == provenance
        assert (new["source"], new["original"], new["policy"], new["crosswalks"]) == (
            old["source"], old["original"], old["policy"], old["crosswalks"])
    for number in (0, 5, 6, 7, 8):
        assert after[number] == {**before[number], "explained": provenance}
    for number in (1, 2, 3, 4):
        assert after[number]["parts"][0]["deletion"]["prior"] == {"outcome": "not-found",
                                                                 "reasons": ["deletion-not-consulted"]}
    data = (tmp_path / "out" / EXPLAINED_NAME).read_bytes()
    assert summary == {"occurrences": 9, "accepted": 1, "rejected": 8, "parts": 8, "bytes": len(data),
                       "sha256": digest_of(data), "misses": 4, "deleted": 3, "absent": 1, "distinct": 3,
                       "listed": {"deleted-swissprot": 2, "deleted-trembl": 4}}
    # M is never edited in place.
    assert (inputs / "mapping.jsonl").read_bytes() == mapping
    assert sorted(path.name for path in (tmp_path / "out" / "explained").iterdir()) == ["mapping.jsonl"]


def test_two_runs_write_the_same_bytes(staged, tmp_path):
    inputs, parameters = staged()
    assert explain_misses(inputs, tmp_path / "one", parameters) == explain_misses(inputs, tmp_path / "two", parameters)
    assert (tmp_path / "one" / EXPLAINED_NAME).read_bytes() == (tmp_path / "two" / EXPLAINED_NAME).read_bytes()


def test_each_list_is_read_once_and_both_are_finished_before_anything_is_written(staged, tmp_path, monkeypatch):
    scanned = []
    scan = deletions_module.scan_deleted

    def counted(path, role, **arguments):
        assert not (tmp_path / "out").exists()
        scanned.append((role, sorted(arguments["wanted"])))
        return scan(path, role, **arguments)

    monkeypatch.setattr(deletions_module, "scan_deleted", counted)
    inputs, parameters = staged()
    explain_misses(inputs, tmp_path / "out", parameters)
    assert scanned == [("deleted-swissprot", ["Q9ZZZ7", "Q9ZZZ8", "Q9ZZZ9"]),
                       ("deleted-trembl", ["Q9ZZZ7", "Q9ZZZ8", "Q9ZZZ9"])]


# --- what aborts the job ------------------------------------------------------------------------

def test_deletion_lists_of_another_release_abort_the_job(staged, tmp_path):
    inputs, parameters = staged(release="2026_03")
    with pytest.raises(CrosswalkError) as caught:
        explain_misses(inputs, tmp_path / "out", parameters)
    assert (caught.value.code, caught.value.table) == ("release-mismatch", "source")
    # Nor does naming the other release help: the mapping was read from a crosswalk of release 2026_04.
    with pytest.raises(CrosswalkError) as caught:
        explain_misses(inputs, tmp_path / "out", {**parameters, "uniprot_release": "2026_03"})
    assert (caught.value.code, caught.value.table) == ("release-mismatch", "mapping")
    assert not (tmp_path / "out").exists()


def restaged(staged, name: str, data: bytes):
    """Stage a job, then replace one list and restate its manifest entry: a package whose list is not
    what its manifest says, which admission would have refused, with every digest in agreement."""
    inputs, parameters = staged()
    (inputs / "deletions" / name).write_bytes(data)
    path = inputs / "deletions/source.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    next(entry for entry in manifest["files"] if entry["path"] == f"deletions/{name}").update(
        bytes=len(data), sha256=digest_of(data))
    path.write_text(json.dumps(manifest), encoding="utf-8")
    address = dataset_address(digest_of(held.read_bytes()) for held in (inputs / "deletions").rglob("*")
                              if held.is_file())
    return inputs, {**parameters, "deletions_dataset": address}


@pytest.mark.parametrize(("name", "data"), [
    ("delac_sp.txt", deleted_bytes("delac_sp.txt", ("Q9ZZZ9",), release="2026_03")),
    ("delac_tr.txt.gz", deleted_bytes("DELAC_TR.TXT", DELETED_TREMBL, release="2026_03", footer=False,
                                      compressed=True)),
], ids=["the Swiss-Prot list", "the TrEMBL list"])
def test_a_list_that_states_another_release_than_its_manifest_aborts_the_job(staged, tmp_path, name, data):
    inputs, parameters = restaged(staged, name, data)
    with pytest.raises(CrosswalkError) as caught:
        explain_misses(inputs, tmp_path / "out", parameters)
    assert caught.value.code == "release-mismatch" and not (tmp_path / "out").exists()


@pytest.mark.parametrize(("name", "data", "table"), [
    ("delac_sp.txt", deleted_bytes("delac_sp.txt", ("Q9ZZZ9", "not an accession")), "deleted-swissprot"),
    ("delac_tr.txt.gz", deleted_bytes("DELAC_TR.TXT", DELETED_TREMBL, footer=False, compressed=True)[:-9],
     "deleted-trembl"),
    ("delac_tr.txt.gz", deleted_bytes("DELAC_TR.TXT", DELETED_TREMBL, footer=False), "deleted-trembl"),
    ("delac_tr.txt.gz", b"", "deleted-trembl"),
], ids=["a line that is no accession", "a truncated list", "a list that is not compressed", "an empty list"])
def test_a_corrupt_list_aborts_the_job_even_when_the_other_list_has_the_hit(staged, tmp_path, name, data, table):
    inputs, parameters = restaged(staged, name, data)
    with pytest.raises(CrosswalkError) as caught:
        explain_misses(inputs, tmp_path / "out", parameters)
    assert (caught.value.code, caught.value.table) == ("malformed-list", table)
    assert not (tmp_path / "out").exists()


def test_a_missing_or_changed_list_aborts_the_job(staged, tmp_path):
    inputs, parameters = staged()
    (inputs / "deletions/delac_tr.txt.gz").unlink()
    with pytest.raises(CrosswalkError) as caught:
        explain_misses(inputs, tmp_path / "out", parameters)
    assert caught.value.code == "unreadable"
    inputs, parameters = staged()
    path = inputs / "deletions/delac_sp.txt"
    path.write_bytes(path.read_bytes().replace(b"Q9ZZZ9", b"Q9ZZZ6"))
    with pytest.raises(CrosswalkError) as caught:
        explain_misses(inputs, tmp_path / "out", parameters)
    assert caught.value.code == "source-digest" and not (tmp_path / "out").exists()


@pytest.mark.parametrize(("change", "code"), [
    (lambda p: p.update(mapping_dataset="dataset:sha256:" + "0" * 64), "input-identity"),
    (lambda p: p.update(deletions_dataset="dataset:sha256:" + "0" * 64), "input-identity"),
    (lambda p: p.pop("uniprot_release"), "parameters"),
    (lambda p: p.pop("mapping_dataset"), "parameters"),
    (lambda p: p.update(protein_crosswalk="dataset:sha256:" + "0" * 64), "parameters"),
])
def test_a_pin_that_does_not_match_the_staged_inputs_aborts_the_job(staged, tmp_path, change, code):
    inputs, parameters = staged()
    change(parameters)
    with pytest.raises(CrosswalkError) as caught:
        explain_misses(inputs, tmp_path / "out", parameters)
    assert caught.value.code == code and not (tmp_path / "out").exists()


@pytest.mark.parametrize("stray", ["stray.txt", "deletions/extra.txt", "proteins/rows.jsonl", "uniprot/sec_ac.txt"])
def test_a_staged_file_that_is_neither_the_mapping_nor_a_listed_deletion_file_is_refused(staged, tmp_path, stray):
    inputs, parameters = staged()
    (inputs / stray).parent.mkdir(exist_ok=True)
    (inputs / stray).write_text("x\n", encoding="utf-8")
    with pytest.raises(CrosswalkError) as caught:
        explain_misses(inputs, tmp_path / "out", parameters)
    assert (caught.value.code, caught.value.key) == ("unlisted-file", stray)


@pytest.mark.parametrize("damage", [
    lambda line: line.pop("parts"),
    lambda line: line.update(parts=["Q9ZZZ9"]),
    lambda line: line["releases"].update(uniprot="2026_03"),
    lambda line: line.pop("releases"),
])
def test_a_mapping_that_is_not_a_protein_mapping_of_this_release_aborts_the_job(mapped, staged, tmp_path, damage):
    lines = lines_of(mapped())
    damage(lines[1])
    inputs, parameters = staged(b"".join(encode_line(line) for line in lines))
    with pytest.raises(CrosswalkError) as caught:
        explain_misses(inputs, tmp_path / "out", parameters)
    assert caught.value.table == "mapping" and caught.value.positions == (1,)
    assert not (tmp_path / "out").exists()


def test_a_mapping_that_is_not_canonical_aborts_the_job(mapped, staged, tmp_path):
    inputs, parameters = staged(mapped().replace(b'":', b'": ', 1))
    with pytest.raises(CrosswalkError) as caught:
        explain_misses(inputs, tmp_path / "out", parameters)
    assert (caught.value.code, caught.value.table) == ("non-canonical", "mapping")
