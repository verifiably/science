"""Building P from a held UniProt package and a pinned gene crosswalk."""
from __future__ import annotations

import pytest

import refs
from refs.registry import Amendment
from science_crosswalk import CrosswalkError, build_proteins
from science_crosswalk.canonical import digest_of
from science_crosswalk.proteins import build as protein_build

import synthetic_proteins
from protein_package import manifest_of, records_of
from synthetic_proteins import DATE, IDMAPPING, RELEASE, SECONDARY

# A grammar like the one refs had before refs-4f3bcb: no ten-character accession takes a suffix, and a
# bare accession passes as an isoform.
DEFECTIVE_ISOFORM = "^([OPQ][0-9][A-Z0-9]{3}[0-9]|[A-NR-Z][0-9][A-Z][A-Z0-9]{2}[0-9])(-[0-9]+)?$"


def rows(root):
    return {row["id"]: row for row in records_of(root, "rows")}


# --- what is built ------------------------------------------------------------------------------

def test_the_manifest_pins_every_input_and_names_every_sibling(built_proteins):
    manifest = manifest_of(built_proteins.root)
    registry = refs.Registry.default()
    assert (manifest["schema"], manifest["rules"], manifest["taxon"]) == ("science-crosswalk/proteins/1", 2, 9606)
    assert manifest["inputs"] == {"uniprot_dataset": built_proteins.pins["uniprot_dataset"],
                                  "gene_crosswalk": built_proteins.pins["gene_crosswalk"]}
    assert manifest["releases"] == {"uniprot": RELEASE, "uniprot_date": DATE}
    # U's file metadata and its manifest hash travel with P; so does the provenance of G.
    source = (built_proteins.inputs / "uniprot/source.json").read_bytes()
    assert manifest["source"]["manifest_sha256"] == digest_of(source)
    assert [entry["role"] for entry in manifest["source"]["files"]] == ["idmapping", "metalink", "reldate", "secondary"]
    assert manifest["genes"] == {
        "address": built_proteins.pins["gene_crosswalk"],
        "manifest_sha256": digest_of((built_proteins.inputs / "genes/manifest.json").read_bytes()),
        "releases": {"hgnc": "2025-09-05", "withdrawn_date": "2025-09-02"},
        "registry_fingerprint": registry.fingerprint,
    }
    assert manifest["coverage"] == {"population": "human-idmapping", "isoforms": "listed-in-idmapping",
                                    "secondaries": "groups-with-a-human-primary"}
    assert manifest["registry"]["fingerprint"] == registry.fingerprint
    assert sorted(manifest["registry"]["schemes"]) == ["ensembl", "hgnc", "refseq", "uniprot", "uniprot.isoform"]
    assert manifest["registry"]["schemes"]["uniprot.isoform"]["pattern"] == registry.scheme("uniprot.isoform").pattern
    assert manifest["vocabularies"] == {
        "hgnc": {"issuer": "external", "release": "2025-09-05"},
        "uniprot": {"issuer": "external", "release": RELEASE},
        "uniprot.isoform": {"issuer": "external", "release": RELEASE},
    }
    assert set(manifest["builder"]) == {"name", "version", "dependencies"}
    for entry in manifest["files"]:
        data = (built_proteins.root / entry["name"]).read_bytes()
        assert entry == {"name": entry["name"], "bytes": len(data), "sha256": digest_of(data),
                         "records": data.count(b"\n")}
    assert [entry["name"] for entry in manifest["files"]] == [
        "proteins/exclusions.jsonl", "proteins/links.jsonl", "proteins/rows.jsonl"]


def test_every_accession_of_column_one_becomes_a_primary_or_a_listed_isoform(built_proteins):
    held = rows(built_proteins.root)
    assert held["uniprot:P69905"] == {
        "taxon": 9606, "id": "uniprot:P69905", "kind": "primary", "name": "HBA_HUMAN", "parent": None,
        # The entry's records are not contiguous in the file: its Ensembl protein is record 46.
        "ensembl": [{"key": "ensembl:ENSP00000251595.6", "records": [46]}],
        "refseq": [{"key": "refseq:NP_000508.1", "records": [5]}, {"key": "refseq:NP_000549.1", "records": [6]}],
        "targets": [], "source": {"role": "idmapping", "record": 1},
    }
    assert held["uniprot.isoform:P31946-1"] == {
        "taxon": 9606, "id": "uniprot.isoform:P31946-1", "kind": "isoform", "name": None, "parent": "uniprot:P31946",
        "ensembl": [{"key": "ensembl:ENSP00000361930.3", "records": [16]}],
        "refseq": [{"key": "refseq:NP_003395.1", "records": [17]}],
        "targets": [], "source": {"role": "idmapping", "record": 16},
    }
    kinds = {kind: sorted(identity for identity, row in held.items() if row["kind"] == kind)
             for kind in ("primary", "isoform", "secondary")}
    assert kinds["primary"] == sorted(f"uniprot:{accession}" for accession in (
        "A0A024RBG1", "A6NFY7", "O96028", "P17861", "P22314", "P31946", "P60484", "P69905", "V9HWD6"))
    # No suffix is generated: the isoforms are the ones the file lists, each under its own entry.
    assert kinds["isoform"] == ["uniprot.isoform:A0A024RBG1-2", "uniprot.isoform:A6NFY7-2",
                                "uniprot.isoform:O96028-2", "uniprot.isoform:P31946-1"]
    assert list(held) == sorted(held)


def test_a_fact_stated_twice_is_one_fact_with_both_records(built_proteins):
    assert rows(built_proteins.root)["uniprot:P17861"]["refseq"] == [{"key": "refseq:NP_005071.2", "records": [41, 42]}]
    assert manifest_of(built_proteins.root)["counts"]["idmapping"]["RefSeq"] == {
        "parsed": 8, "indexed": 6, "duplicate": 1, "out_of_tier": 1, "excluded": 0}


def test_a_secondary_keeps_every_primary_its_group_names_with_its_scope(built_proteins):
    held = rows(built_proteins.root)
    assert held["uniprot:O00633"] == {
        "taxon": 9606, "id": "uniprot:O00633", "kind": "secondary", "name": None, "parent": None,
        "ensembl": [], "refseq": [],
        "targets": [{"id": "uniprot:P60483", "scope": "outside-human-index", "records": [1]},
                    {"id": "uniprot:P60484", "scope": "human-index", "records": [2]}],
        "source": {"role": "secondary", "record": 1},
    }
    assert [target["id"] for target in held["uniprot:Q9ZZZ2"]["targets"]] == ["uniprot:P17861", "uniprot:P22314"]
    # The primary outside the index has no row of its own, and a group with no human primary is left out.
    assert "uniprot:P60483" not in held and "uniprot:Q9ZZZ3" not in held
    assert manifest_of(built_proteins.root)["counts"]["secondary"] == {
        "pairs": 6, "groups": 4, "retained_groups": 3, "retained_pairs": 5, "omitted_groups": 1, "omitted_pairs": 1,
        "repeated_pairs": 0, "groups_with_outside_target": 1, "outside_targets": 1}


def test_a_link_keeps_what_each_authority_states_apart(built_proteins):
    links = {(link["protein"], link["gene"]): link for link in records_of(built_proteins.root, "links")}
    assert list(links) == sorted(links)
    # Both authorities.
    assert links["uniprot:P17861", "hgnc:12801"] == {
        "protein": "uniprot:P17861", "gene": "hgnc:12801", "status": "approved", "symbol": "XBP1",
        "gene_source": {"role": "complete", "record": 4}, "uniprot": [39], "hgnc": [{"record": 4, "position": 0}]}
    # UniProt alone, HGNC alone: a disagreement is kept as its own link, never dropped or completed.
    assert (links["uniprot:V9HWD6", "hgnc:303"]["uniprot"], links["uniprot:V9HWD6", "hgnc:303"]["hgnc"]) == ([22], [])
    assert links["uniprot:P31946", "hgnc:400"]["uniprot"] == []
    assert links["uniprot:P22314", "hgnc:401"]["hgnc"] == [{"record": 14, "position": 3}]
    # Both gene links of one protein.
    assert sorted(gene for protein, gene in links if protein == "uniprot:P69905") == ["hgnc:4823", "hgnc:4824"]
    # A retired endpoint is recorded as G holds it.
    assert (links["uniprot:P60484", "hgnc:121"]["status"], links["uniprot:P60484", "hgnc:121"]["gene_source"]) == (
        "withdrawn", {"role": "withdrawn", "record": 5})
    # No isoform is given its parent's link.
    assert not [protein for protein, _ in links if protein.startswith("uniprot.isoform:")]


def test_an_assertion_that_cannot_be_linked_is_kept_as_an_exclusion(built_proteins):
    assert records_of(built_proteins.root, "exclusions") == [
        {"role": "complete", "record": 14, "owner": "hgnc:401", "field": "uniprot_ids", "position": 0,
         "raw": "Q9ZZZ1", "reason": "protein-endpoint-secondary"},
        {"role": "complete", "record": 14, "owner": "hgnc:401", "field": "uniprot_ids", "position": 1,
         "raw": "Q9ZZZ8", "reason": "protein-endpoint-unknown"},
        {"role": "complete", "record": 14, "owner": "hgnc:401", "field": "uniprot_ids", "position": 2,
         "raw": "P6990", "reason": "protein-endpoint-outside-grammar"},
        {"role": "idmapping", "record": 29, "owner": "uniprot:A0A024RBG1", "field": "HGNC", "position": 0,
         "raw": "HGNC:99999", "reason": "gene-endpoint-unknown"},
        {"role": "idmapping", "record": 30, "owner": "uniprot:A0A024RBG1", "field": "HGNC", "position": 0,
         "raw": "12766", "reason": "gene-endpoint-outside-grammar"},
        {"role": "idmapping", "record": 31, "owner": "uniprot:A0A024RBG1", "field": "Ensembl_PRO", "position": 0,
         "raw": "ensp-not-an-id", "reason": "cross-reference-outside-grammar"},
    ]


def test_every_source_record_is_counted_once(built_proteins):
    counts = manifest_of(built_proteins.root)["counts"]
    mapped = counts["idmapping"]
    assert mapped["records"] == len(IDMAPPING) == mapped["identity"] + sum(
        mapped[kind]["parsed"] for kind in ("Ensembl_PRO", "RefSeq", "HGNC")) + sum(mapped["unindexed"].values())
    assert mapped["unindexed"] == {"GeneID": 2}
    assert mapped["HGNC"] == {"parsed": 9, "indexed": 7, "duplicate": 0, "out_of_tier": 0, "excluded": 2}
    assert mapped["Ensembl_PRO"] == {"parsed": 9, "indexed": 8, "duplicate": 0, "out_of_tier": 0, "excluded": 1}
    assert counts["hgnc"] == {"uniprot_ids": {"parsed": 10, "indexed": 7, "duplicate": 0, "out_of_tier": 0,
                                              "excluded": 3}}
    assert (counts["rows"], counts["by_kind"], counts["links"], counts["exclusions"]) == (
        16, {"isoform": 4, "primary": 9, "secondary": 3}, 9, 6)


def test_a_valid_class_this_tier_leaves_out_is_counted_and_not_indexed(built_proteins):
    held = rows(built_proteins.root)
    assert [fact["key"] for fact in held["uniprot:V9HWD6"]["refseq"]] == ["refseq:NP_003395.1"]
    assert all(exclusion["raw"] != "XP_011527000.1" for exclusion in records_of(built_proteins.root, "exclusions"))


def test_equal_inputs_give_equal_bytes(build_synthetic_proteins):
    first, second = build_synthetic_proteins(), build_synthetic_proteins()
    assert first.address == second.address
    for name in ("manifest.json", "rows.jsonl", "links.jsonl", "exclusions.jsonl"):
        assert (first.root / "proteins" / name).read_bytes() == (second.root / "proteins" / name).read_bytes()


def test_the_order_of_the_source_records_does_not_change_the_rows(build_synthetic_proteins):
    # Record numbers are evidence, so a reordered source is another crosswalk, with the same identities.
    first = build_synthetic_proteins()
    second = build_synthetic_proteins(idmapping=(*IDMAPPING[8:], *IDMAPPING[:8]))
    assert list(rows(first.root)) == list(rows(second.root))
    assert first.address != second.address


def test_a_new_uniprot_release_leaves_the_gene_crosswalk_as_it_was(stage_proteins):
    first, first_pins = stage_proteins()
    second, second_pins = stage_proteins(idmapping=IDMAPPING[:8])
    assert first_pins["uniprot_dataset"] != second_pins["uniprot_dataset"]
    assert first_pins["gene_crosswalk"] == second_pins["gene_crosswalk"]


# --- the grammar gate ---------------------------------------------------------------------------

def test_the_isoforms_the_design_names_are_valid_under_the_pinned_grammar(built_proteins):
    registry = refs.Registry.default()
    held = rows(built_proteins.root)
    for isoform in ("A6NFY7-2", "A0A024RBG1-2"):
        assert f"uniprot.isoform:{isoform}" in held
        assert str(refs.parse(f"uniprot.isoform:{isoform}", registry)) == f"uniprot.isoform:{isoform}"
    with pytest.raises(refs.RefsError):
        refs.parse("uniprot.isoform:A6NFY7", registry)


def test_a_defective_isoform_grammar_blocks_the_build(stage_proteins, tmp_path):
    built = refs.Registry.default()
    defective = built.with_amendments({"uniprot.isoform": Amendment(DEFECTIVE_ISOFORM,
                                                                    built.scheme("uniprot.isoform").pattern, "test")})
    assert str(refs.parse("uniprot.isoform:A6NFY7", defective)) == "uniprot.isoform:A6NFY7"
    inputs, pins = stage_proteins()
    with pytest.raises(CrosswalkError) as caught:
        build_proteins(inputs, tmp_path / "out", registry=defective, **pins)
    assert (caught.value.code, caught.value.table, caught.value.key) == ("malformed-id", "idmapping", "A0A024RBG1-2")
    assert caught.value.positions == ({"role": "idmapping", "record": 32},)
    assert not (tmp_path / "out").exists()


# --- what stops a build -------------------------------------------------------------------------

def without(*records):
    return tuple(row for number, row in enumerate(IDMAPPING, start=1) if number not in records)


@pytest.mark.parametrize(("arguments", "code", "table", "key"), [
    ({"idmapping": without(23)}, "entry-name", "idmapping", "A6NFY7"),
    ({"idmapping": (*IDMAPPING, ("A6NFY7", "UniProtKB-ID", "OTHER_HUMAN"))}, "entry-name", "idmapping", "A6NFY7"),
    ({"idmapping": without(24)}, "taxon", "idmapping", "A6NFY7"),
    ({"idmapping": (*without(24), ("A6NFY7", "NCBI_TaxID", "10090"))}, "taxon", "idmapping", "A6NFY7"),
    ({"idmapping": (*IDMAPPING, ("A6NFY7", "NCBI_TaxID", "9606"))}, "taxon", "idmapping", "A6NFY7"),
    ({"idmapping": (*IDMAPPING, ("Q00001-2", "Ensembl_PRO", "ENSP00000000009.1"))}, "missing-parent", "idmapping",
     "Q00001-2"),
    ({"idmapping": (*IDMAPPING, ("A6NFY7-2", "UniProtKB-ID", "SDHF1_HUMAN"))}, "conflicting-state", "idmapping",
     "A6NFY7-2"),
    ({"idmapping": (*IDMAPPING, ("A6NFY7-2", "NCBI_TaxID", "9606"))}, "conflicting-state", "idmapping", "A6NFY7-2"),
    ({"idmapping": (*IDMAPPING, ("P6990", "UniProtKB-ID", "X_HUMAN"), ("P6990", "NCBI_TaxID", "9606"))},
     "malformed-id", "idmapping", "P6990"),
    ({"idmapping": (*IDMAPPING, ("P69905-x", "Ensembl_PRO", "ENSP00000000009.1"))}, "malformed-id", "idmapping",
     "P69905-x"),
    ({"idmapping": (*IDMAPPING, ("P69905-1-2", "Ensembl_PRO", "ENSP00000000009.1"))}, "malformed-id", "idmapping",
     "P69905-1-2"),
    ({"idmapping_bytes": synthetic_proteins.idmapping_bytes((*IDMAPPING, ("P69905", "RefSeq")))}, "malformed-table",
     "idmapping", "record 47"),
    ({"secondary": (*SECONDARY, ("P17861", "P69905"))}, "conflicting-state", "secondary", "P17861"),
    ({"secondary": (*SECONDARY, ("BAD", "P69905"))}, "malformed-id", "secondary", "BAD"),
    ({"secondary": (*SECONDARY, ("Q9ZZZ6", "P69905"), ("Q9ZZZ6", "BAD"))}, "malformed-id", "secondary", "Q9ZZZ6"),
    ({"secondary": (*SECONDARY, ("Q9ZZZ6", "P69905-1"))}, "malformed-list", "secondary", None),
    ({"secondary": (*SECONDARY, ("Q9ZZZ4", "Q9ZZZ1"), ("Q9ZZZ4", "P17861"))}, "conflicting-state", "secondary",
     "Q9ZZZ4"),
], ids=["an entry without a name", "an entry with two names", "an entry without a taxon", "an entry of another taxon",
        "an entry with two taxa", "an isoform without its entry", "an isoform with a name", "an isoform with a taxon",
        "an accession outside the grammar", "a suffix that is not a number", "two suffixes", "a short record",
        "a secondary that is an entry", "a kept secondary outside the grammar", "a primary outside the grammar",
        "an isoform as a primary", "a primary that is itself a kept secondary"])
def test_broken_identity_evidence_stops_the_build(stage_proteins, tmp_path, arguments, code, table, key):
    inputs, pins = stage_proteins(**arguments)
    with pytest.raises(CrosswalkError) as caught:
        build_proteins(inputs, tmp_path / "out", **pins)
    assert (caught.value.code, caught.value.table, caught.value.key) == (code, table, key)
    assert not (tmp_path / "out").exists()


def test_a_secondary_group_with_no_human_primary_is_not_validated(build_synthetic_proteins):
    # Only the groups P keeps are checked against the grammar: the global list is not this crosswalk's to vouch for.
    built = build_synthetic_proteins(secondary=(*SECONDARY, ("BAD", "Q8N0N0")))
    assert manifest_of(built.root)["counts"]["secondary"]["omitted_groups"] == 2


@pytest.mark.parametrize(("pin", "value", "code"), [
    ("uniprot_dataset", "dataset:sha256:" + "0" * 64, "input-identity"),
    ("uniprot_release", "2026_03", "release-mismatch"),
    ("gene_crosswalk", "dataset:sha256:" + "0" * 64, "identity"),
])
def test_a_pin_that_does_not_match_the_staged_inputs_stops_the_build(stage_proteins, tmp_path, pin, value, code):
    inputs, pins = stage_proteins()
    with pytest.raises(CrosswalkError) as caught:
        build_proteins(inputs, tmp_path / "out", **{**pins, pin: value})
    assert caught.value.code == code
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("stray", ["stray.txt", "genes/stray.txt", "deletions/delac_sp.txt", "proteins/rows.jsonl"])
def test_a_staged_file_no_pinned_package_lists_stops_the_build(stage_proteins, tmp_path, stray):
    inputs, pins = stage_proteins()
    (inputs / stray).parent.mkdir(exist_ok=True)
    (inputs / stray).write_text("x\n", encoding="utf-8")
    with pytest.raises(CrosswalkError) as caught:
        build_proteins(inputs, tmp_path / "out", **pins)
    assert (caught.value.code, caught.value.key) == ("unlisted-file", stray)


def test_an_unexplained_loss_stops_the_build(stage_proteins, tmp_path, monkeypatch):
    # A reader that drops a record it should have counted leaves the totals short.
    read = protein_build._read_entities

    def lossy(path):
        entities, records, unindexed = read(path)
        return entities, records + 1, unindexed

    monkeypatch.setattr(protein_build, "_read_entities", lossy)
    inputs, pins = stage_proteins()
    with pytest.raises(CrosswalkError) as caught:
        build_proteins(inputs, tmp_path / "out", **pins)
    assert caught.value.code == "unexplained-loss"
