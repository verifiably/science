"""Loading P: every structural check runs before the first lookup."""
from __future__ import annotations

import copy

import pytest

import refs
from refs.registry import Amendment, LocalScheme
from science_crosswalk import CrosswalkError, check_gene_endpoints, load_genes, load_proteins
from science_crosswalk.canonical import encode_line

from corruption import unlocated
from protein_package import address_of, edit, manifest_of, records_of, reseal, restate
from synthetic_proteins import RELEASE


def row(identity):
    return lambda record: record["id"] == identity


def link(protein, gene):
    return lambda record: (record["protein"], record["gene"]) == (protein, gene)


def refused(root, address=None):
    with pytest.raises(CrosswalkError) as caught:
        load_proteins(root, expected=address or address_of(root))
    return caught.value


# --- a sound crosswalk --------------------------------------------------------------------------

def test_a_built_crosswalk_loads_as_an_index(built_proteins, protein_index):
    index = protein_index
    assert index.address == built_proteins.address
    assert (index.rules, dict(index.releases)) == (2, {"uniprot": RELEASE, "uniprot_date": "04-Nov-2026"})
    assert index.genes["address"] == built_proteins.pins["gene_crosswalk"]
    assert index.registry_fingerprints == (refs.Registry.default().fingerprint,) * 2
    assert sorted(index.vocabularies) == ["hgnc", "uniprot", "uniprot.isoform"]
    assert len(index.rows) == 16
    # A cross-reference names exactly the entities that carry it, each with its field and records.
    assert index.keys["refseq:NP_003395.1"] == (("uniprot.isoform:P31946-1", "RefSeq", (17,)),
                                                ("uniprot:V9HWD6", "RefSeq", (20,)))
    assert index.keys["refseq:NP_005071.2"] == (("uniprot:P17861", "RefSeq", (41, 42)),)
    assert index.spellings["ensembl:ENSP00000368165"] == ("ensembl:ENSP00000368165.2",)
    assert [held["gene"] for held in index.links["uniprot:P69905"]] == ["hgnc:4823", "hgnc:4824"]


def test_a_valid_pair_of_distinct_targets_on_one_key_loads(protein_index):
    assert [target["id"] for target in protein_index.rows["uniprot:Q9ZZZ2"]["targets"]] == [
        "uniprot:P17861", "uniprot:P22314"]
    assert len(protein_index.keys["ensembl:ENSP00000000001.1"]) == 2


def test_the_index_cannot_be_changed(protein_index):
    with pytest.raises(TypeError):
        protein_index.rows["uniprot:P00001"] = {}
    with pytest.raises(TypeError):
        protein_index.rows["uniprot:P69905"]["kind"] = "secondary"
    with pytest.raises(TypeError):
        protein_index.links["uniprot:P69905"][0]["gene"] = "hgnc:1"
    with pytest.raises(TypeError):
        protein_index.keys["refseq:NP_003395.1"] = ()
    with pytest.raises(AttributeError):
        protein_index.address = "dataset:sha256:" + "0" * 64


# --- identity and digests -----------------------------------------------------------------------

def test_a_different_address_than_expected_is_refused(built_proteins):
    assert refused(built_proteins.root, "dataset:sha256:" + "0" * 64).code == "identity"


@pytest.mark.parametrize("name", ["rows.jsonl", "links.jsonl", "exclusions.jsonl"])
def test_a_changed_file_is_refused_even_under_its_new_address(built_proteins, name):
    path = built_proteins.root / "proteins" / name
    path.write_bytes(path.read_bytes().replace(b"P17861", b"P17862").replace(b"Q9ZZZ8", b"Q9ZZZ6"))
    error = refused(built_proteins.root)
    assert (error.code, error.table, error.key) == ("file-digest", "manifest", f"proteins/{name}")


@pytest.mark.parametrize("name", ["manifest.json", "rows.jsonl", "links.jsonl", "exclusions.jsonl"])
def test_a_missing_file_is_refused(built_proteins, name):
    (built_proteins.root / "proteins" / name).unlink()
    assert refused(built_proteins.root, built_proteins.address).code == "unreadable"


@pytest.mark.parametrize("name", ["rows.jsonl", "links.jsonl", "exclusions.jsonl"])
def test_a_line_that_is_not_canonical_is_refused(built_proteins, name):
    path = built_proteins.root / "proteins" / name
    first, rest = path.read_bytes().split(b"\n", 1)
    path.write_bytes(first.replace(b'":', b'": ', 1) + b"\n" + rest)
    error = refused(built_proteins.root, restate(built_proteins.root))
    assert (error.code, error.table) == ("non-canonical", name.removesuffix(".jsonl"))


# --- the manifest -------------------------------------------------------------------------------

@pytest.mark.parametrize("records", [0, 2])
def test_a_manifest_of_other_than_one_record_is_refused(built_proteins, records):
    path = built_proteins.root / "proteins/manifest.json"
    path.write_bytes(path.read_bytes() * records)
    error = refused(built_proteins.root, address_of(built_proteins.root))
    assert (error.code, error.table) == ("schema", "manifest")


@pytest.mark.parametrize(("change", "code"), [
    (lambda m: m.update(schema="science-crosswalk/proteins/2"), "schema"),
    (lambda m: m.update(rules=1), "rules-version"),
    (lambda m: m.update(taxon=10090), "taxon"),
    (lambda m: m.update(extra=1), "schema"),
    (lambda m: m["releases"].update(uniprot="2026_03"), "release-disagreement"),
    (lambda m: m["releases"].update(other="x"), "release-disagreement"),
    (lambda m: m["vocabularies"]["uniprot.isoform"].update(release="2026_03"), "release-disagreement"),
    (lambda m: m["vocabularies"].pop("uniprot.isoform"), "release-disagreement"),
    (lambda m: m["vocabularies"]["hgnc"].update(release="2025-09-04"), "release-disagreement"),
    (lambda m: m["source"]["files"][0].update(release="2026_03"), "release-disagreement"),
    (lambda m: m["inputs"].update(gene_crosswalk="dataset:sha256:" + "0" * 64), "release-disagreement"),
    (lambda m: m["registry"]["schemes"]["uniprot.isoform"].update(pattern="^.+$"), "registry-mismatch"),
    (lambda m: m["registry"]["schemes"].pop("refseq"), "registry-mismatch"),
    (lambda m: m["counts"].update(rows=m["counts"]["rows"] + 1), "count-mismatch"),
    (lambda m: m["counts"]["by_kind"].update(isoform=3, primary=10), "count-mismatch"),
    (lambda m: m["counts"].update(links=0), "count-mismatch"),
    (lambda m: m["counts"].update(exclusions=0), "count-mismatch"),
    (lambda m: m["files"].reverse(), "schema"),
    (lambda m: m["files"][2].update(records=1), "file-digest"),
])
def test_a_manifest_that_disagrees_with_itself_or_its_files_is_refused(built_proteins, change, code):
    error = refused(built_proteins.root, reseal(built_proteins.root, manifest=change))
    assert (error.code, error.table) == (code, "manifest")


def test_every_one_place_corruption_of_the_manifest_is_refused_by_name(built_proteins):
    root = built_proteins.root
    path = root / "proteins/manifest.json"

    def read(changed):
        path.write_bytes(encode_line(changed))
        return load_proteins(root, expected=address_of(root))

    bare, count = unlocated(manifest_of(root), read)
    assert bare == []
    assert count > 1000


def test_a_newer_registry_with_the_same_protein_schemes_loads_and_records_both_fingerprints(built_proteins):
    built = refs.Registry.default()
    newer = built.with_local([LocalScheme("zz-crosswalk-test", "A scheme no protein key uses", None, None, "test")])
    index = load_proteins(built_proteins.root, expected=built_proteins.address, registry=newer)
    assert index.registry_fingerprints == (built.fingerprint, newer.fingerprint)


@pytest.mark.parametrize("scheme", ["uniprot", "uniprot.isoform", "refseq", "hgnc"])
def test_a_registry_that_parses_protein_keys_differently_is_refused(built_proteins, scheme):
    built = refs.Registry.default()
    changed = built.with_amendments({scheme: Amendment("^[A-Za-z0-9_.]+$", built.scheme(scheme).pattern, "test")})
    with pytest.raises(CrosswalkError) as caught:
        load_proteins(built_proteins.root, expected=built_proteins.address, registry=changed)
    assert (caught.value.code, caught.value.table) == ("registry-mismatch", "manifest")


# --- rows ---------------------------------------------------------------------------------------

@pytest.mark.parametrize(("identity", "change", "code"), [
    # A key.
    ("uniprot:O96028", lambda r: r["ensembl"][0].update(key="ensembl:ENST00000372347.4"), "non-canonical-key"),
    ("uniprot:O96028", lambda r: r["ensembl"][0].update(key="ensembl:ENSG00000372347"), "non-canonical-key"),
    ("uniprot:O96028", lambda r: r["ensembl"][0].update(key="ENSP00000372347.4"), "non-canonical-key"),
    ("uniprot:P69905", lambda r: r["refseq"][0].update(key="refseq:NM_000508.1"), "non-canonical-key"),
    ("uniprot:P69905", lambda r: r["refseq"][1].update(key="refseq:XP_000549.1"), "non-canonical-key"),
    ("uniprot:P69905", lambda r: r["refseq"].reverse(), "unsorted"),
    ("uniprot:P69905", lambda r: r["refseq"].append(copy.deepcopy(r["refseq"][-1])), "unsorted"),
    ("uniprot:P17861", lambda r: r["refseq"][0].update(records=[42, 41]), "row-fields"),
    ("uniprot:P17861", lambda r: r["refseq"][0].update(records=[]), "row-fields"),
    ("uniprot:P17861", lambda r: r["refseq"][0].update(records=[0]), "row-fields"),
    # A status: the kind of a row, and what a row of that kind may carry.
    ("uniprot:P69905", lambda r: r.update(kind="obsolete"), "unknown-status"),
    ("uniprot:P69905", lambda r: r.update(kind="secondary"), "row-fields"),
    ("uniprot:P69905", lambda r: r.update(kind="isoform"), "malformed-id"),
    ("uniprot:P69905", lambda r: r.update(name=None), "conflicting-state"),
    ("uniprot:P69905", lambda r: r.update(name=""), "conflicting-state"),
    ("uniprot:P69905", lambda r: r.update(parent="uniprot:P22314"), "conflicting-state"),
    ("uniprot:P69905", lambda r: r.update(targets=[{"id": "uniprot:P22314", "scope": "human-index", "records": [1]}]),
     "conflicting-state"),
    ("uniprot:P69905", lambda r: r.update(taxon=10090), "taxon"),
    ("uniprot:P69905", lambda r: r.update(id="uniprot:P6990"), "malformed-id"),
    ("uniprot:P69905", lambda r: r.update(id="UniProt:P69905"), "malformed-id"),
    ("uniprot:P69905", lambda r: r.update(id="uniprot:P00001"), "unsorted"),
    ("uniprot:P69905", lambda r: r.update(id="uniprot:P60484"), "duplicate-key"),
    ("uniprot:P69905", lambda r: r["source"].update(role="secondary"), "row-fields"),
    ("uniprot.isoform:A6NFY7-2", lambda r: r.update(name="SDHF1_HUMAN"), "conflicting-state"),
    ("uniprot.isoform:A6NFY7-2", lambda r: r.update(id="uniprot.isoform:A6NFY7"), "malformed-id"),
    ("uniprot.isoform:A6NFY7-2", lambda r: r.update(id="uniprot:A6NFY7-2"), "malformed-id"),
    # A parent.
    ("uniprot.isoform:A6NFY7-2", lambda r: r.update(parent="uniprot:P69905"), "conflicting-state"),
    ("uniprot.isoform:A6NFY7-2", lambda r: r.update(parent=None), "conflicting-state"),
    ("uniprot.isoform:A6NFY7-2", lambda r: r.update(parent="uniprot.isoform:A6NFY7-2"), "conflicting-state"),
    # A secondary and its targets.
    ("uniprot:Q9ZZZ1", lambda r: r.update(targets=[]), "conflicting-state"),
    ("uniprot:Q9ZZZ1", lambda r: r["targets"][0].update(scope="outside-human-index"), "conflicting-state"),
    ("uniprot:Q9ZZZ1", lambda r: r["targets"][0].update(scope="mouse-index"), "conflicting-state"),
    ("uniprot:Q9ZZZ1", lambda r: r["targets"][0].update(id="uniprot:P00001"), "conflicting-state"),
    ("uniprot:Q9ZZZ1", lambda r: r["targets"][0].update(id="uniprot:Q9ZZZ1"), "conflicting-state"),
    ("uniprot:Q9ZZZ1", lambda r: r["targets"][0].update(id="uniprot:Q9ZZZ2"), "conflicting-state"),
    ("uniprot:Q9ZZZ1", lambda r: r["targets"][0].update(id="uniprot.isoform:P31946-1"), "malformed-id"),
    ("uniprot:Q9ZZZ1", lambda r: r["targets"][0].update(id="uniprot:P6990"), "malformed-id"),
    ("uniprot:Q9ZZZ1", lambda r: r["ensembl"].append({"key": "ensembl:ENSP00000000009.1", "records": [1]}),
     "conflicting-state"),
    ("uniprot:O00633", lambda r: r["targets"].reverse(), "unsorted"),
    ("uniprot:O00633", lambda r: r["targets"][0].update(scope="human-index"), "conflicting-state"),
    ("uniprot:O00633", lambda r: r["targets"][0].update(scope="mouse-index"), "conflicting-state"),
    ("uniprot:O00633", lambda r: r["targets"].pop(1), "conflicting-state"),
    ("uniprot:O00633", lambda r: r["source"].update(role="idmapping"), "row-fields"),
])
def test_a_corrupt_row_is_refused_before_the_first_lookup(built_proteins, identity, change, code):
    error = refused(built_proteins.root, edit(built_proteins.root, "rows", row(identity), change))
    assert (error.code, error.table) == (code, "rows")
    assert error.positions


def test_an_isoform_whose_parent_row_is_gone_is_refused(built_proteins):
    rows = [record for record in records_of(built_proteins.root, "rows") if record["id"] != "uniprot:A6NFY7"]
    error = refused(built_proteins.root, reseal(built_proteins.root, rows=rows))
    assert (error.code, error.table, error.key) == ("missing-parent", "rows", "uniprot.isoform:A6NFY7-2")
    assert error.positions == ({"role": "idmapping", "record": 26},)


@pytest.mark.parametrize("identity", ["uniprot:P69905", "uniprot.isoform:P31946-1", "uniprot:O00633"])
def test_every_one_place_corruption_of_a_row_is_refused_by_name(built_proteins, identity):
    root = built_proteins.root
    rows = records_of(root, "rows")
    place = next(number for number, record in enumerate(rows) if record["id"] == identity)

    def read(changed):
        return load_proteins(root, expected=reseal(root, rows=[*rows[:place], changed, *rows[place + 1:]]))

    bare, count = unlocated(rows[place], read)
    assert bare == []
    assert count > 100


# --- links --------------------------------------------------------------------------------------

@pytest.mark.parametrize(("protein", "gene", "change", "code"), [
    # An endpoint.
    ("uniprot:P17861", "hgnc:12801", lambda r: r.update(protein="uniprot:Q9ZZZ1"), "link-endpoint"),
    ("uniprot:P17861", "hgnc:12801", lambda r: r.update(protein="uniprot:P00001"), "link-endpoint"),
    ("uniprot:P17861", "hgnc:12801", lambda r: r.update(protein="uniprot:P60483"), "link-endpoint"),
    ("uniprot:P17861", "hgnc:12801", lambda r: r.update(gene="HGNC:12801"), "link-endpoint"),
    ("uniprot:P17861", "hgnc:12801", lambda r: r.update(gene="hgnc:012801"), "link-endpoint"),
    ("uniprot:P17861", "hgnc:12801", lambda r: r.update(gene="hgnc.symbol:XBP1"), "link-endpoint"),
    ("uniprot:P17861", "hgnc:12801", lambda r: r.update(gene="ncbigene:7494"), "link-endpoint"),
    # A status.
    ("uniprot:P17861", "hgnc:12801", lambda r: r.update(status="retired"), "unknown-status"),
    ("uniprot:P17861", "hgnc:12801", lambda r: r.update(symbol=""), "link-fields"),
    # One gene endpoint, recorded two ways.
    ("uniprot:P22314", "hgnc:12469", lambda r: r.update(gene="hgnc:12801", symbol="XBP2"), "conflicting-state"),
    ("uniprot:P22314", "hgnc:12469", lambda r: r.update(gene="hgnc:12801", status="withdrawn"), "conflicting-state"),
    ("uniprot:P22314", "hgnc:12469", lambda r: r.update(gene="hgnc:12801", gene_source={"role": "complete",
                                                                                      "record": 9}), "conflicting-state"),
    # Evidence.
    ("uniprot:P17861", "hgnc:12801", lambda r: r.update(uniprot=[], hgnc=[]), "link-fields"),
    ("uniprot:P17861", "hgnc:12801", lambda r: r.update(uniprot=[39, 39]), "link-fields"),
    ("uniprot:P17861", "hgnc:12801", lambda r: r.update(hgnc=[{"record": 4, "position": 0}] * 2), "link-fields"),
    ("uniprot:P17861", "hgnc:12801", lambda r: r.update(hgnc=[{"record": 4, "position": -1}]), "link-fields"),
    # Order: links are sorted by their endpoints, each pair once.
    ("uniprot:P69905", "hgnc:4824", lambda r: r.update(gene="hgnc:4823"), "conflicting-state"),
    ("uniprot:P69905", "hgnc:4824", lambda r: r.update(gene="hgnc:4823", symbol="HBA1", gene_source={
        "role": "complete", "record": 2}), "unsorted"),
    ("uniprot:V9HWD6", "hgnc:303", lambda r: r.update(protein="uniprot:A6NFY7"), "unsorted"),
])
def test_a_corrupt_link_is_refused_before_the_first_lookup(built_proteins, protein, gene, change, code):
    error = refused(built_proteins.root, edit(built_proteins.root, "links", link(protein, gene), change))
    assert (error.code, error.table) == (code, "links")


def test_every_one_place_corruption_of_a_link_is_refused_by_name(built_proteins):
    root = built_proteins.root
    links = records_of(root, "links")

    def read(changed):
        return load_proteins(root, expected=reseal(root, links=[changed, *links[1:]]))

    bare, count = unlocated(links[0], read)
    assert bare == []
    assert count > 100


# --- exclusions ---------------------------------------------------------------------------------

@pytest.mark.parametrize(("raw", "change", "code"), [
    ("Q9ZZZ8", lambda e: e.update(reason="protein-endpoint-secondary"), "exclusion-parses"),
    ("Q9ZZZ8", lambda e: e.update(reason="protein-endpoint-outside-grammar"), "exclusion-parses"),
    ("Q9ZZZ8", lambda e: e.update(raw="P69905"), "exclusion-parses"),
    ("Q9ZZZ1", lambda e: e.update(reason="protein-endpoint-unknown"), "exclusion-parses"),
    ("P6990", lambda e: e.update(reason="protein-endpoint-unknown"), "exclusion-parses"),
    ("Q9ZZZ8", lambda e: e.update(reason="gene-endpoint-unknown"), "exclusion-fields"),
    ("Q9ZZZ8", lambda e: e.update(reason="looked-wrong"), "exclusion-fields"),
    ("Q9ZZZ8", lambda e: e.update(role="idmapping"), "exclusion-fields"),
    ("Q9ZZZ8", lambda e: e.update(owner="uniprot:P69905"), "exclusion-owner"),
    ("Q9ZZZ8", lambda e: e.update(owner="hgnc:0401"), "exclusion-owner"),
    ("HGNC:99999", lambda e: e.update(raw="HGNC:12766"), "exclusion-parses"),
    ("HGNC:99999", lambda e: e.update(reason="gene-endpoint-outside-grammar"), "exclusion-parses"),
    ("HGNC:99999", lambda e: e.update(owner="uniprot:Q9ZZZ1"), "exclusion-owner"),
    ("HGNC:99999", lambda e: e.update(owner="uniprot:P00001"), "exclusion-owner"),
    ("12766", lambda e: e.update(reason="gene-endpoint-unknown"), "exclusion-parses"),
    ("12766", lambda e: e.update(raw="HGNC:99998"), "exclusion-parses"),
    ("ensp-not-an-id", lambda e: e.update(raw="ENSP00000000009.1"), "exclusion-parses"),
    ("ensp-not-an-id", lambda e: e.update(field="HGNC"), "exclusion-fields"),
    ("ensp-not-an-id", lambda e: e.update(record=1), "unsorted"),
])
def test_a_corrupt_exclusion_is_refused(built_proteins, raw, change, code):
    error = refused(built_proteins.root, edit(built_proteins.root, "exclusions", lambda e: e["raw"] == raw, change))
    assert (error.code, error.table) == (code, "exclusions")


def test_every_one_place_corruption_of_an_exclusion_is_refused_by_name(built_proteins):
    root = built_proteins.root
    exclusions = records_of(root, "exclusions")

    def read(changed):
        return load_proteins(root, expected=reseal(root, exclusions=[*exclusions[:-1], changed]))

    bare, count = unlocated(exclusions[-1], read)
    assert bare == []
    assert count > 50


# --- the gene crosswalk P was built against -----------------------------------------------------

def test_the_gene_crosswalk_of_the_build_agrees_with_every_link(built_proteins, protein_index):
    genes = load_genes(built_proteins.inputs, expected=built_proteins.pins["gene_crosswalk"])
    check_gene_endpoints(protein_index, genes)


def test_another_gene_crosswalk_is_refused(protein_index, gene_index):
    with pytest.raises(CrosswalkError) as caught:
        check_gene_endpoints(protein_index, gene_index)
    assert (caught.value.code, caught.value.table) == ("gene-crosswalk-mismatch", "manifest")


@pytest.mark.parametrize("change", [
    lambda r: r.update(symbol="XBP2"),
    lambda r: r.update(status="withdrawn"),
    lambda r: r.update(gene_source={"role": "complete", "record": 5}),
    lambda r: r.update(gene="hgnc:99998"),
])
def test_a_link_that_misstates_its_gene_endpoint_is_refused_against_the_gene_crosswalk(built_proteins, change):
    address = edit(built_proteins.root, "links", link("uniprot:P17861", "hgnc:12801"), change)
    index = load_proteins(built_proteins.root, expected=address)
    genes = load_genes(built_proteins.inputs, expected=built_proteins.pins["gene_crosswalk"])
    with pytest.raises(CrosswalkError) as caught:
        check_gene_endpoints(index, genes)
    assert (caught.value.code, caught.value.table, caught.value.key) == ("link-endpoint", "links", "uniprot:P17861")
