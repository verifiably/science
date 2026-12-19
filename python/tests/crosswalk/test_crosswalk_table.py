"""The mapping job a workflow rule calls: one held tab-separated table in, `mapping.jsonl` out."""
from __future__ import annotations

import tracemalloc

import pytest

from science_crosswalk import CrosswalkError, dataset_address, map_table
from science_crosswalk.canonical import digest_of, read_lines

from synthetic_release import COMPLETE_DATE, WITHDRAWN_DATE, tsv

HEADER = ("ID", "Gene Symbol", "ENTREZ_GENE_ID")
ROWS = (
    ("1007_s_at", "XBP1", "7494"),
    ("217414_x_at", "HBA2 /// HBA1", "3040 /// 3039"),
    ("p3", "WHSC1", "7468"),
    ("p4", "", "7468"),
)
RESOURCE = "annotations/gpl570.tsv"


@pytest.fixture
def staged(make_release, tmp_path):
    """A job's staged inputs: the built G beside one annotation table. Returns a factory for the
    parameters of a job over it."""
    from science_crosswalk import build_genes

    release = make_release()
    inputs = tmp_path / "inputs"
    build_genes(release.root, inputs, hgnc_dataset=release.address, hgnc_release=COMPLETE_DATE,
                withdrawn_date=WITHDRAWN_DATE)
    genes = dataset_address(digest_of(path.read_bytes()) for path in (inputs / "genes").iterdir())

    def stage(data: bytes = tsv(HEADER, ROWS), **overrides: str | None) -> tuple:
        table = inputs / RESOURCE
        table.parent.mkdir(exist_ok=True)
        table.write_bytes(data)
        parameters = {"input_dataset": dataset_address([digest_of(data)]), "input_resource": RESOURCE,
                      "gene_crosswalk": genes, "key_column": "Gene Symbol", "key_scheme": "hgnc.symbol",
                      "key_split": "delimiter-trimmed", "row_column": "ID", **overrides}
        return inputs, {key: value for key, value in parameters.items() if value is not None}

    return stage


def test_a_symbol_keyed_job_writes_one_line_per_row_and_reports_the_counts(staged, tmp_path):
    inputs, parameters = staged(allow="exact,previous")
    summary = map_table(inputs, tmp_path / "out", parameters)
    data = (tmp_path / "out" / "mapping.jsonl").read_bytes()
    assert summary == {"occurrences": 4, "accepted": 1, "rejected": 3, "parts": 4, "bytes": len(data),
                       "sha256": digest_of(data)}
    lines = read_lines(tmp_path / "out" / "mapping.jsonl", table="mapping")
    assert [line["source"] for line in lines] == [
        {"dataset": parameters["input_dataset"], "resource": RESOURCE, "row": row[0], "column": "Gene Symbol"}
        for row in ROWS]
    assert all(line["crosswalks"] == {"gene": parameters["gene_crosswalk"]} for line in lines)
    assert all(line["policy"]["allow"] == ["exact", "previous"] for line in lines)
    assert [(line.get("outcome"), line["accepted"], line["reasons"]) for line in lines] == [
        ("resolved", False, ["current-symbol-shadowed"]),
        ("ambiguous", False, ["multi-gene-probe"]),
        ("resolved", True, []),
        (None, False, ["missing-key"]),
    ]
    assert [part["raw"] for part in lines[1]["parts"]] == ["HBA2 ", " HBA1"]
    assert sorted(path.name for path in (tmp_path / "out").iterdir()) == ["mapping.jsonl"]


def test_a_gene_id_keyed_job_keeps_both_columns_of_every_row(staged, tmp_path):
    inputs, parameters = staged(key_column="ENTREZ_GENE_ID", key_scheme="ncbigene", symbol_column="Gene Symbol",
                                symbol_split="delimiter-trimmed")
    summary = map_table(inputs, tmp_path / "out", parameters)
    lines = read_lines(tmp_path / "out" / "mapping.jsonl", table="mapping")
    assert (summary["occurrences"], summary["accepted"], len(lines)) == (8, 3, 8)
    assert [(line["source"]["row"], line["source"]["column"]) for line in lines[:2]] == [
        ("1007_s_at", "ENTREZ_GENE_ID"), ("1007_s_at", "Gene Symbol")]
    assert [line["probe"]["corroboration"] for line in lines[::2]] == [
        "gene-id-corroborated", "not-evaluated", "gene-id-corroborated", "symbol-absent"]


def test_rows_are_numbered_from_one_when_no_row_column_is_declared(staged, tmp_path):
    inputs, parameters = staged(row_column=None)
    map_table(inputs, tmp_path / "out", parameters)
    assert [line["source"]["row"] for line in read_lines(tmp_path / "out" / "mapping.jsonl", table="mapping")] == [
        1, 2, 3, 4]


def test_an_ensembl_column_declares_the_gene_stable_rule(staged, tmp_path):
    data = tsv(("gene",), (("ENSG00000109685.15",), ("ENSG99999999999.15",)))
    inputs, parameters = staged(data, key_column="gene", key_scheme="ensembl", key_version_rule="gene-stable",
                                key_split=None, row_column=None, versions="literal,gene-stable")
    summary = map_table(inputs, tmp_path / "out", parameters)
    assert (summary["accepted"], summary["rejected"]) == (1, 1)
    undeclared = {key: value for key, value in parameters.items() if key != "key_version_rule"}
    with pytest.raises(CrosswalkError) as caught:
        map_table(inputs, tmp_path / "other", undeclared)
    assert caught.value.code == "mapping-plan"


def test_two_runs_write_the_same_bytes(staged, tmp_path):
    inputs, parameters = staged()
    first = map_table(inputs, tmp_path / "one", parameters)
    second = map_table(inputs, tmp_path / "two", parameters)
    assert first == second
    assert (tmp_path / "one" / "mapping.jsonl").read_bytes() == (tmp_path / "two" / "mapping.jsonl").read_bytes()


@pytest.mark.parametrize(("overrides", "code"), [
    ({"input_dataset": "dataset:sha256:" + "0" * 64}, "input-identity"),
    ({"gene_crosswalk": "dataset:sha256:" + "0" * 64}, "identity"),
    ({"input_resource": "annotations/other.tsv"}, "missing-resource"),
    ({"key_column": "Symbol"}, "missing-column"),
    ({"row_column": "probe"}, "missing-column"),
    ({"symbol_column": "Gene Symbol"}, "mapping-plan"),
    ({"key_scheme": "uniprot"}, "mapping-plan"),
    ({"key_split": "comma"}, "parameters"),
    ({"symbol_split": "delimiter"}, "parameters"),
    ({"key_columns": "Gene Symbol"}, "parameters"),
    ({"gene_crosswalk": None}, "parameters"),
    ({"input_resource": None}, "parameters"),
    ({"allow": "exact,fuzzy"}, "policy"),
    ({"row_column": "ENTREZ_GENE_ID"}, "duplicate-row"),
])
def test_an_invalid_job_configuration_aborts_before_anything_is_written(staged, tmp_path, overrides, code):
    inputs, parameters = staged(**overrides)
    with pytest.raises(CrosswalkError) as caught:
        map_table(inputs, tmp_path / "out", parameters)
    assert caught.value.code == code and not (tmp_path / "out").exists()


@pytest.mark.parametrize(("data", "code"), [
    (b"ID\tGene Symbol\n1\tNSD2\textra\n", "malformed-table"),
    (b"ID\tGene Symbol\n1\n", "malformed-table"),
    (b"ID\tGene Symbol\tID\n1\tNSD2\t1\n", "malformed-table"),
    (b"ID\tGene Symbol\r\n1\tNSD2\r\n", "malformed-table"),
    (b"ID\tGene Symbol\n1\tNSD2", "malformed-table"),
    (b"", "malformed-table"),
    (b"ID\tGene Symbol\n1\t\xff\n", "not-utf8"),
])
def test_a_malformed_table_aborts_the_job(staged, tmp_path, data, code):
    inputs, parameters = staged(data)
    with pytest.raises(CrosswalkError) as caught:
        map_table(inputs, tmp_path / "out", parameters)
    assert caught.value.code == code and not (tmp_path / "out").exists()


@pytest.mark.parametrize("stray", ["annotations/stray.tsv", "genes/stray.tsv"])
def test_a_staged_file_outside_the_declared_inventory_is_refused(staged, tmp_path, stray):
    inputs, parameters = staged()
    (inputs / stray).write_bytes(b"ID\n")
    with pytest.raises(CrosswalkError) as caught:
        map_table(inputs, tmp_path / "out", parameters)
    assert caught.value.code == "input-identity"


def test_a_large_resource_beside_the_table_is_never_held_in_memory(staged, tmp_path):
    inputs, parameters = staged()
    table = (inputs / RESOURCE).read_bytes()
    large = bytes(32 * 1024 * 1024)
    (inputs / "annotations" / "large.bin").write_bytes(large)
    parameters["input_dataset"] = dataset_address([digest_of(table), digest_of(large)])
    del large
    tracemalloc.start()
    try:
        map_table(inputs, tmp_path / "out", parameters)
        peak = tracemalloc.get_traced_memory()[1]
    finally:
        tracemalloc.stop()
    assert peak < 8 * 1024 * 1024


def test_a_double_quote_is_an_ordinary_character(staged, tmp_path):
    data = b'ID\tGene Symbol\n"p1"\t"NSD2"\n'
    inputs, parameters = staged(data, key_split=None)
    map_table(inputs, tmp_path / "out", parameters)
    line, = read_lines(tmp_path / "out" / "mapping.jsonl", table="mapping")
    assert (line["source"]["row"], line["original"], line["accepted"]) == ('"p1"', '"NSD2"', False)


def test_a_damaged_crosswalk_is_refused_before_the_first_lookup(staged, tmp_path):
    inputs, parameters = staged()
    rows = inputs / "genes" / "rows.jsonl"
    rows.write_bytes(rows.read_bytes().replace(b'"symbol":"NSD2"', b'"symbol":"NSD9"'))
    with pytest.raises(CrosswalkError) as caught:
        map_table(inputs, tmp_path / "out", parameters)
    assert caught.value.code == "identity" and not (tmp_path / "out").exists()
