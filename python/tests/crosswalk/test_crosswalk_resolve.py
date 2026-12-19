"""The pure gene-tier resolver: inputs it refuses and the decision order of its four outcomes."""
from __future__ import annotations

import pytest

from science_crosswalk import Refusal, resolve

from synthetic_release import APPROVED, RETIRED

RELEASE = "2025-09-05"


def ref(gene):
    return {"id": gene, "release": RELEASE}


def look(index, key, rule="literal", *, taxon=9606, tier="gene"):
    prefix, _, local = key.partition(":")
    return resolve(index, taxon, tier, prefix, local, rule)


def ids(entries):
    return [entry["reference"]["id"] for entry in entries]


# --- inputs -------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("key", "rule", "taxon", "tier", "code"),
    [
        ("hgnc:12766", "literal", None, "gene", "taxon"),
        ("hgnc:12766", "literal", 10090, "gene", "taxon"),
        ("hgnc:12766", "literal", 9606, "transcript", "tier"),
        ("hgnc:12766", "literal", 9606, "protein", "tier-unavailable"),
        ("refseq:NM_130786.4", "exact-version", 9606, "protein", "tier-unavailable"),
        ("HGNC:12766", "literal", 9606, "gene", "non-canonical-id"),
        ("NCBIGene:7468", "literal", 9606, "gene", "non-canonical-id"),
        ("hgnc:012766", "literal", 9606, "gene", "malformed-id"),
        ("ncbigene:0", "literal", 9606, "gene", "malformed-id"),
        ("hgnc.symbol:HBA2///HBA1", "literal", 9606, "gene", "malformed-id"),
        ("hgnc.symbol:", "literal", 9606, "gene", "malformed-id"),
        ("ensembl:ENST00000263100", "gene-stable", 9606, "gene", "wrong-tier"),
        ("ensembl:ENSP00000263100.3", "gene-stable", 9606, "gene", "wrong-tier"),
        ("ensembl:ENSG0000010968", "gene-stable", 9606, "gene", "wrong-tier"),
        ("ensembl:ENSG00000109685.0", "gene-stable", 9606, "gene", "wrong-tier"),
        ("uniprot:P69905", "literal", 9606, "gene", "unsupported-prefix"),
        ("nosuchprefix:1", "literal", 9606, "gene", "unsupported-prefix"),
        ("hgnc:12766", "nearest", 9606, "gene", "unknown-rule"),
        ("hgnc:12766", "gene-stable", 9606, "gene", "version-rule"),
        ("ensembl:ENSG00000109685", "literal", 9606, "gene", "version-rule"),
        ("hgnc.symbol:NSD2", "exact-version", 9606, "gene", "version-rule"),
    ],
)
def test_a_request_outside_the_contract_is_refused(gene_index, key, rule, taxon, tier, code):
    with pytest.raises(Refusal) as caught:
        look(gene_index, key, rule, taxon=taxon, tier=tier)
    assert caught.value.code == code


def test_the_class_of_an_identifier_is_never_guessed_from_its_value(gene_index):
    # A symbol-shaped value under the Entrez prefix is refused, not retried as a symbol.
    with pytest.raises(Refusal):
        look(gene_index, "ncbigene:NSD2")
    # A number is a valid symbol spelling, so it is looked up as a symbol and found nowhere.
    assert look(gene_index, "hgnc.symbol:7468")["outcome"] == "not-found"


# --- one active identity -------------------------------------------------------------------------


def test_a_direct_id_resolves_exactly(gene_index):
    part = look(gene_index, "hgnc:12766")
    assert part == {
        "key": "hgnc:12766", "lookup": "hgnc:12766", "operation": "literal", "version": None,
        "outcome": "resolved", "match": "exact", "status": "approved",
        "selected": ref("hgnc:12766"),
        "evidence": [{"role": "complete", "record": 1, "row_key": "hgnc:12766", "field": "hgnc_id"}],
        "candidates": [], "shadowed": [], "history": [], "replacements": [], "chain": [], "reasons": [],
    }


def test_an_entrez_id_resolves_through_the_held_cross_reference(gene_index):
    part = look(gene_index, "ncbigene:7468")
    assert (part["outcome"], part["match"], part["selected"]) == ("resolved", "exact", ref("hgnc:12766"))
    assert part["evidence"] == [{"role": "complete", "record": 1, "row_key": "hgnc:12766", "field": "entrez_id"}]


def test_a_versioned_ensembl_gene_is_found_by_its_base_and_keeps_its_version(gene_index):
    part = look(gene_index, "ensembl:ENSG00000109685.15", "gene-stable")
    assert part["key"] == "ensembl:ENSG00000109685.15"
    assert part["lookup"] == "ensembl:ENSG00000109685"
    assert (part["operation"], part["version"]) == ("gene-stable", "15")
    assert (part["outcome"], part["match"], part["selected"]) == ("resolved", "exact", ref("hgnc:12766"))
    plain = look(gene_index, "ensembl:ENSG00000109685", "gene-stable")
    assert (plain["operation"], plain["version"], plain["selected"]) == ("literal", None, ref("hgnc:12766"))


def test_symbols_match_exactly_and_case_sensitively_by_their_strongest_field(gene_index):
    assert look(gene_index, "hgnc.symbol:NSD2")["match"] == "exact"
    previous = look(gene_index, "hgnc.symbol:WHSC1")
    assert (previous["outcome"], previous["match"], previous["selected"]) == ("resolved", "previous",
                                                                              ref("hgnc:12766"))
    assert previous["evidence"] == [
        {"role": "complete", "record": 1, "row_key": "hgnc:12766", "field": "prev_symbol"}]
    alias = look(gene_index, "hgnc.symbol:MMSET")
    assert (alias["match"], alias["selected"]) == ("alias", ref("hgnc:12766"))
    assert look(gene_index, "hgnc.symbol:nsd2")["outcome"] == "not-found"


def test_a_label_in_two_fields_of_one_entry_matches_by_the_stronger(make_index):
    twice = ("HGNC:305", "TWICE", "holds one label as an alias and a previous symbol", "Approved", "BOTH", "BOTH",
             "", "", "")
    part = look(make_index(approved=(*APPROVED, twice)), "hgnc.symbol:BOTH")
    assert (part["outcome"], part["match"], part["selected"]) == ("resolved", "previous", ref("hgnc:305"))
    assert [found["field"] for found in part["evidence"]] == ["prev_symbol", "alias_symbol"]


# --- no hit ---------------------------------------------------------------------------------------


def test_a_missing_ensembl_base_is_not_found_with_its_full_key_kept(gene_index):
    part = look(gene_index, "ensembl:ENSG99999999999.15", "gene-stable")
    assert part == {
        "key": "ensembl:ENSG99999999999.15", "lookup": "ensembl:ENSG99999999999", "operation": "gene-stable",
        "version": "15", "outcome": "not-found", "match": None, "status": None, "selected": None,
        "evidence": [], "candidates": [], "shadowed": [], "history": [], "replacements": [], "chain": [],
        "reasons": ["no-hgnc-link"],
    }


@pytest.mark.parametrize(
    ("key", "reason"),
    [("hgnc:99999", "unknown-hgnc-id"), ("ncbigene:99999999", "no-hgnc-link"), ("hgnc.symbol:NOPE", "unknown-symbol")],
)
def test_a_miss_names_why(gene_index, key, reason):
    part = look(gene_index, key)
    assert (part["outcome"], part["reasons"], part["selected"]) == ("not-found", [reason], None)


def test_a_label_outside_the_grammar_is_never_a_lookup_key(gene_index):
    # `H4/n` is an alias in the source and `CCD#` a retired symbol; neither parses as a symbol.
    for key in ("hgnc.symbol:H4/n", "hgnc.symbol:CCD#"):
        with pytest.raises(Refusal) as caught:
            look(gene_index, key)
        assert caught.value.code == "malformed-id"


# --- history ---------------------------------------------------------------------------------------


def test_a_symbol_whose_retired_entry_merged_into_its_approved_hit_resolves_on_that_hit(gene_index):
    part = look(gene_index, "hgnc.symbol:A1S9T")
    assert (part["outcome"], part["match"], part["status"], part["selected"]) == (
        "resolved", "previous", "approved", ref("hgnc:12469"))
    assert part["evidence"] == [{"role": "complete", "record": 6, "row_key": "hgnc:12469", "field": "prev_symbol"}]
    assert part["history"] == [{
        "reference": ref("hgnc:6"), "match": "retired", "status": "merged",
        "evidence": [{"role": "withdrawn", "record": 1, "row_key": "hgnc:6", "field": "withdrawn_symbol",
                      "date": "2025-09-02"}],
        "edges": [{"from": "hgnc:6", "to": "hgnc:12469"}],
    }]
    assert part["candidates"] == [] and part["shadowed"] == [] and part["reasons"] == []


def test_a_retired_id_is_withdrawn_with_its_replacement_and_no_selected_id(gene_index):
    part = look(gene_index, "hgnc:6")
    assert (part["outcome"], part["match"], part["status"], part["selected"]) == ("withdrawn", None, "merged", None)
    assert part["replacements"] == [{"reference": ref("hgnc:12469"), "symbol": "UBA1", "status": "approved"}]
    assert part["chain"] == [{"from": "hgnc:6", "to": "hgnc:12469", "status": "approved"}]
    assert part["reasons"] == ["retired-entry"]
    assert part["evidence"] == [{"role": "withdrawn", "record": 1, "row_key": "hgnc:6", "field": "hgnc_id",
                                 "date": "2025-09-02"}]


def test_a_merge_chain_is_recorded_without_following_it(gene_index):
    part = look(gene_index, "hgnc:101")
    assert (part["outcome"], part["selected"]) == ("withdrawn", None)
    assert part["replacements"] == [{"reference": ref("hgnc:102"), "symbol": "CONVB", "status": "merged"}]
    assert part["chain"] == [{"from": "hgnc:101", "to": "hgnc:102", "status": "merged"},
                             {"from": "hgnc:102", "to": "hgnc:200", "status": "approved"}]
    dead_end = look(gene_index, "hgnc:141")
    assert dead_end["chain"] == [{"from": "hgnc:141", "to": "hgnc:142", "status": "withdrawn"}]
    plain = look(gene_index, "hgnc:121")
    assert (plain["outcome"], plain["status"], plain["replacements"], plain["chain"]) == (
        "withdrawn", "withdrawn", [], [])


def test_convergent_merges_resolve_on_the_approved_entrys_own_field(gene_index):
    part = look(gene_index, "hgnc.symbol:CONV")
    assert (part["outcome"], part["match"], part["selected"]) == ("resolved", "previous", ref("hgnc:200"))
    assert ids(part["history"]) == ["hgnc:101"]
    assert part["history"][0]["edges"] == [{"from": "hgnc:101", "to": "hgnc:102"},
                                           {"from": "hgnc:102", "to": "hgnc:200"}]


def test_a_retired_hit_that_merged_elsewhere_stays_ambiguous(gene_index):
    part = look(gene_index, "hgnc.symbol:DIVG")
    assert (part["outcome"], part["selected"], part["reasons"]) == ("ambiguous", None, ["conflicting-history"])
    assert [(c["reference"]["id"], c["match"], c["status"]) for c in part["candidates"]] == [
        ("hgnc:111", "retired", "merged"), ("hgnc:301", "alias", "approved")]


def test_one_agreeing_merge_does_not_outvote_a_retired_hit_that_merged_elsewhere(make_index):
    index = make_index(retired=(*RETIRED, ("HGNC:7", "Merged/Split", "A1S9T", "HGNC:300|OTHER|Approved")))
    part = look(index, "hgnc.symbol:A1S9T")
    assert (part["outcome"], part["selected"], part["reasons"]) == ("ambiguous", None, ["conflicting-history"])
    assert [(c["reference"]["id"], c["match"]) for c in part["candidates"]] == [
        ("hgnc:12469", "previous"), ("hgnc:6", "retired"), ("hgnc:7", "retired")]


def test_an_unrelated_retired_hit_stays_ambiguous(gene_index):
    part = look(gene_index, "hgnc.symbol:UNREL")
    assert (part["outcome"], part["reasons"]) == ("ambiguous", ["conflicting-history"])
    assert ids(part["candidates"]) == ["hgnc:121", "hgnc:302"]


def test_a_retired_symbol_alone_is_withdrawn(gene_index):
    part = look(gene_index, "hgnc.symbol:CHN")
    assert (part["outcome"], part["status"], part["selected"]) == ("withdrawn", "merged", None)
    assert part["evidence"][0]["field"] == "withdrawn_symbol"


@pytest.mark.parametrize("key", ["hgnc.symbol:SPLT", "hgnc:131"])
def test_a_split_is_ambiguous_by_symbol_and_by_its_own_id(gene_index, key):
    part = look(gene_index, key)
    assert (part["outcome"], part["selected"], part["reasons"]) == ("ambiguous", None, ["split-history"])
    assert [(c["reference"]["id"], c["match"]) for c in part["candidates"]] == [
        ("hgnc:131", "retired" if key.startswith("hgnc.symbol") else "exact"),
        ("hgnc:4823", "successor"), ("hgnc:4824", "successor")]
    assert ids(part["replacements"]) == ["hgnc:4823", "hgnc:4824"]


def test_two_splits_of_one_symbol_name_a_shared_successor_once(make_index):
    second = ("HGNC:132", "Merged/Split", "SPLT", "HGNC:4824|HBA2|Approved, HGNC:300|OTHER|Approved")
    part = look(make_index(retired=(*RETIRED, second)), "hgnc.symbol:SPLT")
    assert (part["outcome"], part["reasons"]) == ("ambiguous", ["split-history"])
    assert ids(part["replacements"]) == ["hgnc:300", "hgnc:4823", "hgnc:4824"]
    assert ids(part["candidates"]) == ["hgnc:131", "hgnc:132", "hgnc:300", "hgnc:4823", "hgnc:4824"]


# --- several approved entries ------------------------------------------------------------------------


def test_a_current_symbol_with_historical_uses_resolves_and_lists_what_it_shadows(gene_index):
    part = look(gene_index, "hgnc.symbol:XBP1")
    assert (part["outcome"], part["match"], part["status"], part["selected"]) == (
        "resolved", "exact", "approved", ref("hgnc:12801"))
    assert part["evidence"] == [{"role": "complete", "record": 4, "row_key": "hgnc:12801", "field": "symbol"}]
    assert part["shadowed"] == [{
        "reference": ref("hgnc:12802"), "match": "previous", "status": "approved",
        "evidence": [{"role": "complete", "record": 5, "row_key": "hgnc:12802", "field": "prev_symbol"}],
    }]
    assert part["candidates"] == [] and part["history"] == [] and part["reasons"] == []


def test_two_previous_only_hits_stay_ambiguous(gene_index):
    part = look(gene_index, "hgnc.symbol:OLDX")
    assert (part["outcome"], part["selected"], part["reasons"]) == ("ambiguous", None, ["multiple-identities"])
    assert [(c["reference"]["id"], c["match"]) for c in part["candidates"]] == [
        ("hgnc:303", "previous"), ("hgnc:304", "previous")]
    assert part["shadowed"] == []


def test_a_shared_ensembl_gene_is_ambiguous(gene_index):
    part = look(gene_index, "ensembl:ENSG00000000303", "gene-stable")
    assert (part["outcome"], part["reasons"]) == ("ambiguous", ["multiple-identities"])
    assert ids(part["candidates"]) == ["hgnc:303", "hgnc:304"]


def test_a_lookup_does_not_depend_on_earlier_lookups(gene_index):
    first = look(gene_index, "hgnc.symbol:XBP1")
    look(gene_index, "hgnc.symbol:A1S9T")
    first["shadowed"].clear()
    assert look(gene_index, "hgnc.symbol:XBP1")["shadowed"] != []
