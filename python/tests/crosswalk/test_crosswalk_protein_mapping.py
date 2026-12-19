"""Protein-tier mapping: the record a protein line carries and the job that writes it."""
from __future__ import annotations

import itertools
import shutil

import pytest

from science_crosswalk import (
    Column, CrosswalkError, GENE_FILES, Policy, Table, about_facet, dataset_address, map_rows, map_table, write_mapping,
)
from science_crosswalk.canonical import digest_of, read_lines

from synthetic_proteins import RELEASE
from synthetic_release import COMPLETE_DATE, WITHDRAWN_DATE, tsv

DATASET = "dataset:sha256:" + "5" * 64
ACCESSION = Column("protein", "uniprot")
ISOFORM = Column("protein", "uniprot.isoform")
ENSP = Column("protein", "ensembl", "exact-version")
REFSEQ = Column("protein", "refseq", "exact-version")
RESOURCE = "embeddings/keys.tsv"


def ref(identity):
    return {"id": identity, "release": RELEASE}


def lines_for(index, column, values, policy=Policy()):
    table = Table(DATASET, "keys.tsv", column, tier="protein")
    return list(map_rows(index, table, [(str(number), {column.name: value}) for number, value in enumerate(values)],
                         policy))


# --- the record ---------------------------------------------------------------------------------

def test_a_protein_line_carries_the_protein_crosswalk_its_release_and_the_gene_provenance(protein_index):
    (line,) = lines_for(protein_index, ACCESSION, ["P69905"])
    assert line["source"] == {"dataset": DATASET, "resource": "keys.tsv", "row": "0", "column": "protein"}
    assert (line["original"], line["taxon"], line["tier"], line["prefix"], line["version_rule"], line["rules"]) == (
        "P69905", 9606, "protein", "uniprot", "literal", 2)
    assert line["crosswalks"] == {"protein": protein_index.address}
    assert line["releases"] == {"uniprot": RELEASE}
    assert line["genes"] == {"crosswalk": protein_index.genes["address"],
                             "releases": {"hgnc": COMPLETE_DATE, "withdrawn_date": WITHDRAWN_DATE}}
    assert (line["outcome"], line["accepted"], line["reasons"], line["overrides"]) == ("resolved", True, [], [])
    assert line["parts"][0]["selected"] == ref("uniprot:P69905")
    assert "split" not in line and "probe" not in line and "candidates" not in line


@pytest.mark.parametrize(("shadows", "secondary"), list(itertools.product([False, True], repeat=2)))
def test_a_single_secondary_records_its_override_only_when_the_permission_changed_it(protein_index, shadows, secondary):
    policy = Policy(allow_current_with_shadows=shadows, allow_single_secondary=secondary)
    (line,) = lines_for(protein_index, ACCESSION, ["Q9ZZZ1"], policy)
    assert line["policy"] == {"allow": ["exact"], "versions": ["literal"], "allow_current_with_shadows": shadows,
                              "allow_single_secondary": secondary}
    # The source accession and its pair are in the part under every policy.
    part = line["parts"][0]
    assert (part["raw"], part["key"], part["match"], part["status"], part["selected"]) == (
        "Q9ZZZ1", "uniprot:Q9ZZZ1", "secondary", "secondary", ref("uniprot:P69905"))
    assert part["evidence"] == [{"role": "secondary", "record": 3, "row_key": "uniprot:Q9ZZZ1", "field": "primary",
                                 "target": "uniprot:P69905", "scope": "human-index"}]
    assert (line["outcome"], line["accepted"]) == ("resolved", secondary)
    assert line["reasons"] == ([] if secondary else ["secondary-accession"])
    assert line["overrides"] == ([{"position": 0, "permission": "allow_single_secondary",
                                   "strict_reason": "secondary-accession"}] if secondary else [])


def test_every_outcome_and_refusal_is_one_rejected_or_accepted_line_in_source_order(protein_index, tmp_path):
    values = ["P69905", "Q9ZZZ9", "O00633", "Q9ZZZ1", "", "P69905-1", "P69905", "not an accession"]
    lines = lines_for(protein_index, ACCESSION, values)
    assert [(line.get("outcome"), line["accepted"], line["reasons"]) for line in lines] == [
        ("resolved", True, []),
        ("not-found", False, ["deletion-not-consulted"]),
        ("ambiguous", False, ["several-primaries"]),
        ("resolved", False, ["secondary-accession"]),
        (None, False, ["missing-key"]),
        (None, False, ["malformed-id"]),
        ("resolved", True, []),
        (None, False, ["malformed-id"]),
    ]
    assert lines[5]["parts"] == [{"position": 0, "raw": "P69905-1", "key": "uniprot:P69905-1",
                                  "refusal": lines[5]["parts"][0]["refusal"]}]
    assert lines[5]["parts"][0]["refusal"]["code"] == "malformed-id"
    summary = write_mapping(tmp_path / "mapping.jsonl", lines, occurrences=len(values))
    assert (summary["occurrences"], summary["accepted"], summary["rejected"]) == (8, 2, 6)


def test_an_isoform_match_needs_its_own_permission_in_the_record(protein_index):
    (strict,) = lines_for(protein_index, ENSP, ["ENSP00000361930.3"])
    assert (strict["outcome"], strict["accepted"], strict["reasons"]) == ("resolved", False, ["isoform-not-allowed"])
    (allowed,) = lines_for(protein_index, ENSP, ["ENSP00000361930.3"], Policy(allow=("exact", "isoform")))
    assert (allowed["accepted"], allowed["overrides"]) == (True, [])
    assert allowed["parts"][0]["selected"] == ref("uniprot.isoform:P31946-1")
    (wrong,) = lines_for(protein_index, REFSEQ, ["NM_130786.4"])
    assert (wrong.get("outcome"), wrong["reasons"], wrong["parts"][0]["refusal"]["code"]) == (
        None, ["wrong-tier"], "wrong-tier")


def test_the_about_facet_lists_the_accepted_uniprot_references(protein_index):
    policy = Policy(allow=("exact", "isoform"), allow_single_secondary=True)
    lines = (lines_for(protein_index, ACCESSION, ["P69905", "Q9ZZZ1", "O00633", "P17861"], policy)
             + lines_for(protein_index, ENSP, ["ENSP00000361930.3"], policy))
    assert about_facet(protein_index, lines) == [ref("uniprot.isoform:P31946-1"), ref("uniprot:P17861"),
                                                 ref("uniprot:P69905")]
    with pytest.raises(CrosswalkError) as caught:
        about_facet(protein_index, lines_for(protein_index, ACCESSION, ["Q9ZZZ9"]))
    assert caught.value.code == "empty-facet"


# --- declarations -------------------------------------------------------------------------------

@pytest.mark.parametrize("build", [
    lambda: Table(DATASET, "a.tsv", ACCESSION),
    lambda: Table(DATASET, "a.tsv", ENSP),
    lambda: Table(DATASET, "a.tsv", ACCESSION, tier="transcript"),
    lambda: Table(DATASET, "a.tsv", Column("gene", "hgnc"), tier="protein"),
    lambda: Table(DATASET, "a.tsv", Column("gene", "ensembl", "gene-stable"), tier="protein"),
    lambda: Table(DATASET, "a.tsv", Column("protein", "uniprot", compound=True), tier="protein"),
    lambda: Table(DATASET, "a.tsv", ACCESSION, Column("symbol", "hgnc.symbol"), tier="protein"),
    lambda: Column("protein", "ensembl", "literal"),
    lambda: Column("protein", "refseq"),
    lambda: Column("protein", "refseq", "gene-stable"),
    lambda: Column("protein", "uniprot.isoform", "exact-version"),
])
def test_a_declaration_that_mixes_the_tiers_aborts_the_job(build):
    with pytest.raises(CrosswalkError) as caught:
        build()
    assert caught.value.code == "mapping-plan"


def test_a_table_is_mapped_against_the_crosswalk_of_its_own_tier(protein_index, gene_index):
    with pytest.raises(CrosswalkError) as caught:
        list(map_rows(gene_index, Table(DATASET, "a.tsv", ACCESSION, tier="protein"), [("0", {"protein": "P69905"})],
                      Policy()))
    assert caught.value.code == "mapping-plan"
    with pytest.raises(CrosswalkError) as caught:
        list(map_rows(protein_index, Table(DATASET, "a.tsv", Column("s", "hgnc.symbol")), [("0", {"s": "NSD2"})],
                      Policy()))
    assert caught.value.code == "mapping-plan"


# --- the job ------------------------------------------------------------------------------------

HEADER = ("key", "protein")
ROWS = (("e1", "P69905"), ("e2", "Q9ZZZ9"), ("e3", "Q9ZZZ1"), ("e4", "O00633"))


@pytest.fixture
def staged(built_proteins, tmp_path):
    """A protein job's staged inputs: P beside one table of keys. Returns a factory for a job's parameters."""
    inputs = tmp_path / "job-inputs"
    shutil.copytree(built_proteins.root, inputs)

    def stage(data: bytes = tsv(HEADER, ROWS), **overrides: str | None) -> tuple:
        table = inputs / RESOURCE
        table.parent.mkdir(exist_ok=True)
        table.write_bytes(data)
        parameters = {"input_dataset": dataset_address([digest_of(data)]), "input_resource": RESOURCE,
                      "tier": "protein", "protein_crosswalk": built_proteins.address, "key_column": "protein",
                      "key_scheme": "uniprot", "row_column": "key", **overrides}
        return inputs, {key: value for key, value in parameters.items() if value is not None}

    return stage


def stage_genes(built_proteins, inputs):
    for name in GENE_FILES:
        (inputs / name).parent.mkdir(exist_ok=True)
        shutil.copyfile(built_proteins.inputs / name, inputs / name)


def test_a_protein_job_writes_one_line_per_row(staged, built_proteins, tmp_path):
    inputs, parameters = staged(allow_single_secondary="true")
    summary = map_table(inputs, tmp_path / "out", parameters)
    lines = read_lines(tmp_path / "out" / "mapping.jsonl", table="mapping")
    assert (summary["occurrences"], summary["accepted"], summary["rejected"], summary["parts"]) == (4, 2, 2, 4)
    assert [(line["source"]["row"], line.get("outcome"), line["accepted"], line["reasons"]) for line in lines] == [
        ("e1", "resolved", True, []),
        ("e2", "not-found", False, ["deletion-not-consulted"]),
        ("e3", "resolved", True, []),
        ("e4", "ambiguous", False, ["several-primaries"]),
    ]
    assert all(line["crosswalks"] == {"protein": built_proteins.address} for line in lines)
    assert all(line["genes"]["crosswalk"] == built_proteins.pins["gene_crosswalk"] for line in lines)
    assert sorted(path.name for path in (tmp_path / "out").iterdir()) == ["mapping.jsonl"]


def test_a_versioned_key_column_declares_the_exact_version_rule(staged, tmp_path):
    data = tsv(("protein",), (("ENSP00000361930.3",), ("ENSP00000368165.1",), ("NP_003395.1",)))
    inputs, parameters = staged(data, key_scheme="ensembl", key_version_rule="exact-version", row_column=None,
                                allow="exact,isoform")
    map_table(inputs, tmp_path / "out", parameters)
    lines = read_lines(tmp_path / "out" / "mapping.jsonl", table="mapping")
    assert [(line.get("outcome"), line["reasons"]) for line in lines] == [
        ("resolved", []), ("not-found", ["version-mismatch"]), (None, ["wrong-tier"])]
    assert lines[1]["parts"][0]["available"] == ["ensembl:ENSP00000368165.2"]
    undeclared = {key: value for key, value in parameters.items() if key != "key_version_rule"}
    with pytest.raises(CrosswalkError) as caught:
        map_table(inputs, tmp_path / "other", undeclared)
    assert caught.value.code == "mapping-plan"


def test_a_joined_job_pins_the_gene_crosswalk_the_proteins_were_built_against(staged, built_proteins, tmp_path):
    inputs, parameters = staged()
    alone = map_table(inputs, tmp_path / "alone", parameters)
    stage_genes(built_proteins, inputs)
    joined = map_table(inputs, tmp_path / "joined", {**parameters, "gene_crosswalk": built_proteins.pins["gene_crosswalk"]})
    # The join checks the two crosswalks against each other; it does not change a lookup.
    assert joined == alone


def test_a_joined_job_with_another_gene_crosswalk_is_refused(staged, make_release, tmp_path):
    from science_crosswalk import build_genes

    inputs, parameters = staged()
    other = make_release()
    build_genes(other.root, inputs, hgnc_dataset=other.address, hgnc_release=COMPLETE_DATE,
                withdrawn_date=WITHDRAWN_DATE)
    genes = dataset_address(digest_of((inputs / name).read_bytes()) for name in GENE_FILES)
    with pytest.raises(CrosswalkError) as caught:
        map_table(inputs, tmp_path / "out", {**parameters, "gene_crosswalk": genes})
    assert caught.value.code == "gene-crosswalk-mismatch" and not (tmp_path / "out").exists()


def test_a_gene_crosswalk_is_staged_only_when_the_job_pins_it(staged, built_proteins, tmp_path):
    inputs, parameters = staged()
    with pytest.raises(CrosswalkError) as caught:
        map_table(inputs, tmp_path / "out", {**parameters, "gene_crosswalk": built_proteins.pins["gene_crosswalk"]})
    assert caught.value.code == "unreadable"
    stage_genes(built_proteins, inputs)
    with pytest.raises(CrosswalkError) as caught:
        map_table(inputs, tmp_path / "out", parameters)
    assert caught.value.code == "input-identity" and not (tmp_path / "out").exists()


def test_the_deletion_lists_are_never_staged_in_a_mapping_job(staged, make_deletions, tmp_path):
    inputs, parameters = staged()
    shutil.copytree(make_deletions().root / "deletions", inputs / "deletions")
    with pytest.raises(CrosswalkError) as caught:
        map_table(inputs, tmp_path / "out", parameters)
    assert caught.value.code == "input-identity" and not (tmp_path / "out").exists()


@pytest.mark.parametrize(("overrides", "code"), [
    ({"protein_crosswalk": None}, "parameters"),
    ({"tier": "transcript"}, "parameters"),
    ({"tier": "gene"}, "parameters"),
    ({"tier": None, "protein_crosswalk": None, "gene_crosswalk": "dataset:sha256:" + "0" * 64}, "mapping-plan"),
    ({"protein_crosswalk": "dataset:sha256:" + "0" * 64}, "identity"),
    ({"input_dataset": "dataset:sha256:" + "0" * 64}, "input-identity"),
    ({"key_scheme": "hgnc.symbol"}, "mapping-plan"),
    ({"key_scheme": "ensembl"}, "mapping-plan"),
    ({"key_split": "delimiter"}, "mapping-plan"),
    ({"symbol_column": "key"}, "mapping-plan"),
    ({"allow_single_secondary": "yes"}, "policy"),
])
def test_an_invalid_protein_job_aborts_before_anything_is_written(staged, tmp_path, overrides, code):
    inputs, parameters = staged(**overrides)
    with pytest.raises(CrosswalkError) as caught:
        map_table(inputs, tmp_path / "out", parameters)
    assert caught.value.code == code and not (tmp_path / "out").exists()


def test_a_gene_job_reads_no_protein_crosswalk(make_release, tmp_path):
    from science_crosswalk import build_genes

    release = make_release()
    inputs = tmp_path / "inputs"
    build_genes(release.root, inputs, hgnc_dataset=release.address, hgnc_release=COMPLETE_DATE,
                withdrawn_date=WITHDRAWN_DATE)
    data = tsv(("symbol",), (("NSD2",),))
    (inputs / "table.tsv").write_bytes(data)
    parameters = {"input_dataset": dataset_address([digest_of(data)]), "input_resource": "table.tsv",
                  "gene_crosswalk": dataset_address(digest_of((inputs / name).read_bytes()) for name in GENE_FILES),
                  "key_column": "symbol", "key_scheme": "hgnc.symbol"}
    assert map_table(inputs, tmp_path / "ok", parameters)["accepted"] == 1
    with pytest.raises(CrosswalkError) as caught:
        map_table(inputs, tmp_path / "out", {**parameters, "protein_crosswalk": "dataset:sha256:" + "0" * 64})
    assert caught.value.code == "parameters" and not (tmp_path / "out").exists()


def test_a_damaged_protein_crosswalk_is_refused_before_the_first_lookup(staged, tmp_path):
    inputs, parameters = staged()
    links = inputs / "proteins" / "links.jsonl"
    links.write_bytes(links.read_bytes().replace(b'"symbol":"XBP1"', b'"symbol":"XBP9"'))
    with pytest.raises(CrosswalkError) as caught:
        map_table(inputs, tmp_path / "out", parameters)
    assert caught.value.code == "identity" and not (tmp_path / "out").exists()
