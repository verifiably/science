"""The pure protein-tier lookups: one identifier to a UniProt identity, one identity to its gene links."""
from __future__ import annotations

import itertools

import pytest

from science_crosswalk import Policy, Refusal, decide, links, resolve

from synthetic_proteins import RELEASE

EVERYTHING = Policy(allow=("alias", "exact", "isoform", "previous"), versions=("gene-stable", "literal"),
                    allow_current_with_shadows=True, allow_single_secondary=True)


def ref(identity, release=RELEASE):
    return {"id": identity, "release": release}


def look(index, key, rule=None, *, taxon=9606, tier="protein"):
    prefix, _, local = key.partition(":")
    if rule is None:
        rule = "exact-version" if prefix in ("ensembl", "refseq") else "literal"
    return resolve(index, taxon, tier, prefix, local, rule)


def ids(entries):
    return [entry["reference"]["id"] for entry in entries]


# --- inputs -------------------------------------------------------------------------------------

@pytest.mark.parametrize(
    ("key", "rule", "taxon", "tier", "code"),
    [
        ("uniprot:P69905", "literal", None, "protein", "taxon"),
        ("uniprot:P69905", "literal", 10090, "protein", "taxon"),
        ("uniprot:P69905", "literal", 9606, "transcript", "tier"),
        ("uniprot:P69905", "literal", 9606, "gene", "tier-unavailable"),
        ("hgnc:12766", "literal", 9606, "gene", "tier-unavailable"),
        ("uniprot:P69905", "nearest", 9606, "protein", "unknown-rule"),
        ("uniprot:P69905", "exact-version", 9606, "protein", "version-rule"),
        ("uniprot.isoform:P31946-1", "exact-version", 9606, "protein", "version-rule"),
        ("ensembl:ENSP00000361930.3", "literal", 9606, "protein", "version-rule"),
        ("ensembl:ENSP00000361930.3", "gene-stable", 9606, "protein", "version-rule"),
        ("refseq:NP_003395.1", "literal", 9606, "protein", "version-rule"),
        # A class of identifier the protein tier does not take, even where refs accepts its syntax.
        ("refseq:NM_130786.4", "exact-version", 9606, "protein", "wrong-tier"),
        ("refseq:XP_011527000.1", "exact-version", 9606, "protein", "wrong-tier"),
        ("refseq:NP_003395.0", "exact-version", 9606, "protein", "wrong-tier"),
        ("ensembl:ENST00000263100.3", "exact-version", 9606, "protein", "wrong-tier"),
        ("ensembl:ENSG00000109685", "exact-version", 9606, "protein", "wrong-tier"),
        ("ensembl:ENSP0000036193.3", "exact-version", 9606, "protein", "wrong-tier"),
        ("ensembl:ENSP00000361930.0", "exact-version", 9606, "protein", "wrong-tier"),
        # A bare accession is not an isoform, and an isoform is not an entry.
        ("uniprot.isoform:A6NFY7", "literal", 9606, "protein", "malformed-id"),
        ("uniprot:A6NFY7-2", "literal", 9606, "protein", "malformed-id"),
        ("uniprot.isoform:A6NFY7-", "literal", 9606, "protein", "malformed-id"),
        ("uniprot:p69905", "literal", 9606, "protein", "malformed-id"),
        ("uniprot:", "literal", 9606, "protein", "malformed-id"),
        ("uniprot:P69905 ", "literal", 9606, "protein", "malformed-id"),
        ("UniProt:P69905", "literal", 9606, "protein", "non-canonical-id"),
        ("hgnc:12766", "literal", 9606, "protein", "unsupported-prefix"),
        ("hgnc.symbol:NSD2", "literal", 9606, "protein", "unsupported-prefix"),
        ("ncbigene:7468", "literal", 9606, "protein", "unsupported-prefix"),
        ("nosuchprefix:1", "literal", 9606, "protein", "unsupported-prefix"),
    ],
)
def test_a_request_outside_the_contract_is_refused(protein_index, key, rule, taxon, tier, code):
    with pytest.raises(Refusal) as caught:
        look(protein_index, key, rule, taxon=taxon, tier=tier)
    assert caught.value.code == code


def test_a_gene_crosswalk_does_not_answer_for_the_protein_tier(gene_index):
    with pytest.raises(Refusal) as caught:
        look(gene_index, "uniprot:P69905")
    assert caught.value.code == "tier-unavailable"


# --- one active identity ------------------------------------------------------------------------

def test_a_primary_accession_resolves_exactly(protein_index):
    assert look(protein_index, "uniprot:P69905") == {
        "key": "uniprot:P69905", "lookup": "uniprot:P69905", "operation": "literal", "version": None,
        "outcome": "resolved", "match": "exact", "status": "primary",
        "selected": ref("uniprot:P69905"),
        "evidence": [{"role": "idmapping", "record": 1, "row_key": "uniprot:P69905", "field": "accession"}],
        "candidates": [], "shadowed": [], "history": [], "replacements": [], "chain": [], "available": [],
        "reasons": [],
    }


def test_a_listed_isoform_resolves_to_itself_with_the_isoform_match(protein_index):
    part = look(protein_index, "uniprot.isoform:A0A024RBG1-2")
    assert (part["outcome"], part["match"], part["status"], part["selected"]) == (
        "resolved", "isoform", "isoform", ref("uniprot.isoform:A0A024RBG1-2"))
    assert look(protein_index, "uniprot.isoform:A6NFY7-2")["selected"] == ref("uniprot.isoform:A6NFY7-2")


def test_an_ensembl_protein_that_names_only_an_isoform_is_an_isoform_match(protein_index):
    part = look(protein_index, "ensembl:ENSP00000361930.3")
    assert (part["outcome"], part["match"], part["status"]) == ("resolved", "isoform", "isoform")
    assert part["selected"] == ref("uniprot.isoform:P31946-1")
    # The external field and spelling stay in the evidence, apart from the identity selected.
    assert part["evidence"] == [{"role": "idmapping", "record": 16, "row_key": "uniprot.isoform:P31946-1",
                                 "field": "Ensembl_PRO", "raw": "ENSP00000361930.3"}]
    assert (part["operation"], part["version"]) == ("literal", None)
    # Strict policy rejects it; the isoform permission, and nothing else, accepts it.
    assert decide(part, Policy()).reasons == ("isoform-not-allowed",)
    assert decide(part, Policy(allow_current_with_shadows=True, allow_single_secondary=True)).reasons == (
        "isoform-not-allowed",)
    accepted = decide(part, Policy(allow=("exact", "isoform")))
    assert (accepted.accepted, accepted.override) == (True, None)


def test_a_cross_reference_on_one_entry_resolves_exactly_with_every_record(protein_index):
    part = look(protein_index, "refseq:NP_005071.2")
    assert (part["outcome"], part["match"], part["selected"]) == ("resolved", "exact", ref("uniprot:P17861"))
    assert [evidence["record"] for evidence in part["evidence"]] == [41, 42]
    assert decide(part, Policy()).accepted


# --- no hit -------------------------------------------------------------------------------------

def test_a_missed_bare_accession_says_the_deletion_lists_were_not_read(protein_index):
    part = look(protein_index, "uniprot:Q9ZZZ9")
    assert (part["outcome"], part["reasons"], part["selected"], part["candidates"]) == (
        "not-found", ["deletion-not-consulted"], None, [])
    assert decide(part, EVERYTHING).reasons == ("deletion-not-consulted",)


def test_an_unknown_isoform_suffix_is_not_found_and_its_parent_is_not_substituted(protein_index):
    part = look(protein_index, "uniprot.isoform:P69905-9")
    assert (part["outcome"], part["reasons"], part["selected"], part["candidates"]) == (
        "not-found", ["unknown-isoform"], None, [])
    # Nor is an isoform of an entry that is not in the index a deletion question.
    assert look(protein_index, "uniprot.isoform:Q9ZZZ9-2")["reasons"] == ["unknown-isoform"]


@pytest.mark.parametrize(("key", "available"), [
    ("ensembl:ENSP00000368165.1", ["ensembl:ENSP00000368165.2"]),
    ("ensembl:ENSP00000368165", ["ensembl:ENSP00000368165.2"]),
    ("refseq:NP_003395.2", ["refseq:NP_003395.1"]),
    ("refseq:NP_003395", ["refseq:NP_003395.1"]),
])
def test_another_version_of_a_held_base_is_a_version_mismatch_with_the_spellings_held(protein_index, key, available):
    part = look(protein_index, key)
    assert (part["outcome"], part["reasons"], part["available"], part["selected"]) == (
        "not-found", ["version-mismatch"], available, None)
    assert decide(part, EVERYTHING).accepted is False


def test_a_base_held_at_no_version_has_no_uniprot_link(protein_index):
    for key in ("ensembl:ENSP00000999999.1", "refseq:NP_999999.1"):
        part = look(protein_index, key)
        assert (part["outcome"], part["reasons"], part["available"]) == ("not-found", ["no-uniprot-link"], [])


# --- several identities -------------------------------------------------------------------------

def test_a_refseq_protein_on_an_isoform_and_another_entry_is_ambiguous(protein_index):
    part = look(protein_index, "refseq:NP_003395.1")
    assert (part["outcome"], part["reasons"], part["selected"]) == ("ambiguous", ["multiple-identities"], None)
    assert part["candidates"] == [
        {"reference": ref("uniprot.isoform:P31946-1"), "match": "isoform", "status": "isoform",
         "evidence": [{"role": "idmapping", "record": 17, "row_key": "uniprot.isoform:P31946-1", "field": "RefSeq",
                       "raw": "NP_003395.1"}]},
        {"reference": ref("uniprot:V9HWD6"), "match": "exact", "status": "primary",
         "evidence": [{"role": "idmapping", "record": 20, "row_key": "uniprot:V9HWD6", "field": "RefSeq",
                       "raw": "NP_003395.1"}]},
    ]
    assert decide(part, EVERYTHING).reasons == ("multiple-identities",)


def test_an_ensembl_protein_shared_by_two_entries_is_ambiguous(protein_index):
    part = look(protein_index, "ensembl:ENSP00000000001.1")
    assert (part["outcome"], ids(part["candidates"])) == ("ambiguous", ["uniprot:P17861", "uniprot:P22314"])


def test_an_isoform_beside_its_own_parent_keeps_both_targets(protein_index):
    part = look(protein_index, "ensembl:ENSP00000372347.4")
    assert (part["outcome"], part["reasons"]) == ("ambiguous", ["multiple-identities"])
    assert ids(part["candidates"]) == ["uniprot.isoform:O96028-2", "uniprot:O96028"]
    assert [entry["match"] for entry in part["candidates"]] == ["isoform", "exact"]


# --- secondary accessions -----------------------------------------------------------------------

def test_a_secondary_with_one_primary_resolves_as_a_secondary_match(protein_index):
    part = look(protein_index, "uniprot:Q9ZZZ1")
    assert part == {
        "key": "uniprot:Q9ZZZ1", "lookup": "uniprot:Q9ZZZ1", "operation": "literal", "version": None,
        "outcome": "resolved", "match": "secondary", "status": "secondary",
        "selected": ref("uniprot:P69905"),
        # The original accession, the source pair and where the primary stands.
        "evidence": [{"role": "secondary", "record": 3, "row_key": "uniprot:Q9ZZZ1", "field": "primary",
                      "target": "uniprot:P69905", "scope": "human-index"}],
        "candidates": [], "shadowed": [], "history": [], "replacements": [], "chain": [], "available": [],
        "reasons": [],
    }


@pytest.mark.parametrize(("shadows", "secondary"), list(itertools.product([False, True], repeat=2)))
def test_only_the_secondary_permission_changes_a_single_secondary(protein_index, shadows, secondary):
    part = look(protein_index, "uniprot:Q9ZZZ1")
    before = repr(part)
    decision = decide(part, Policy(allow_current_with_shadows=shadows, allow_single_secondary=secondary))
    assert decision.accepted is secondary
    if secondary:
        assert decision.reasons == ()
        assert decision.override == {"permission": "allow_single_secondary", "strict_reason": "secondary-accession"}
    else:
        assert decision.reasons == ("secondary-accession",)
        assert decision.override is None
    assert repr(part) == before


def test_no_allowed_match_type_enables_a_secondary(protein_index):
    part = look(protein_index, "uniprot:Q9ZZZ1")
    wide = Policy(allow=("alias", "exact", "isoform", "previous"), versions=("gene-stable", "literal"),
                  allow_current_with_shadows=True)
    assert decide(part, wide).reasons == ("secondary-accession",)
    # The permission is the only way to the secondary match type, whatever else is allowed.
    assert decide(part, Policy(allow=("previous",), allow_single_secondary=True)).accepted


def test_a_secondary_with_a_primary_outside_the_index_stays_ambiguous_under_every_policy(protein_index):
    part = look(protein_index, "uniprot:O00633")
    assert (part["outcome"], part["reasons"], part["selected"]) == ("ambiguous", ["several-primaries"], None)
    assert part["candidates"] == [
        {"reference": ref("uniprot:P60483"), "match": "secondary", "status": "outside-human-index",
         "evidence": [{"role": "secondary", "record": 1, "row_key": "uniprot:O00633", "field": "primary",
                       "target": "uniprot:P60483", "scope": "outside-human-index"}]},
        {"reference": ref("uniprot:P60484"), "match": "secondary", "status": "primary",
         "evidence": [{"role": "secondary", "record": 2, "row_key": "uniprot:O00633", "field": "primary",
                       "target": "uniprot:P60484", "scope": "human-index"}]},
    ]
    for shadows, secondary in itertools.product([False, True], repeat=2):
        decision = decide(part, Policy(allow_current_with_shadows=shadows, allow_single_secondary=secondary))
        assert (decision.accepted, decision.reasons, decision.override) == (False, ("several-primaries",), None)
    assert decide(part, EVERYTHING).accepted is False
    # The primary outside the index is evidence of this relation only: it is no entry of the crosswalk.
    assert look(protein_index, "uniprot:P60483")["outcome"] == "not-found"


def test_a_secondary_with_two_human_primaries_is_ambiguous(protein_index):
    part = look(protein_index, "uniprot:Q9ZZZ2")
    assert (part["outcome"], part["reasons"], ids(part["candidates"])) == (
        "ambiguous", ["several-primaries"], ["uniprot:P17861", "uniprot:P22314"])
    assert decide(part, EVERYTHING).accepted is False


def test_a_lookup_does_not_depend_on_earlier_lookups(protein_index):
    first = look(protein_index, "refseq:NP_003395.1")
    look(protein_index, "uniprot:O00633")
    first["candidates"].clear()
    assert len(look(protein_index, "refseq:NP_003395.1")["candidates"]) == 2


# --- gene links ---------------------------------------------------------------------------------

def test_a_protein_with_one_link_both_authorities_state(protein_index):
    assert links(protein_index, 9606, ref("uniprot:P17861")) == {
        "protein": ref("uniprot:P17861"), "cardinality": "one", "gene": ref("hgnc:12801", "2025-09-05"),
        "pairs": [{
            "gene": ref("hgnc:12801", "2025-09-05"), "status": "approved", "symbol": "XBP1",
            "sources": ["hgnc", "uniprot"],
            "evidence": [
                {"role": "idmapping", "record": 39, "row_key": "uniprot:P17861", "field": "HGNC"},
                {"role": "complete", "record": 4, "row_key": "hgnc:12801", "field": "uniprot_ids", "position": 0},
            ],
        }],
        "parent": None, "reasons": [],
    }


def test_both_gene_links_of_one_protein_leave_the_gene_choice_empty(protein_index):
    result = links(protein_index, 9606, ref("uniprot:P69905"))
    assert (result["cardinality"], result["gene"], result["reasons"]) == ("ambiguous", None, ["several-genes"])
    assert [pair["gene"]["id"] for pair in result["pairs"]] == ["hgnc:4823", "hgnc:4824"]
    assert all(pair["sources"] == ["hgnc", "uniprot"] for pair in result["pairs"])


def test_a_link_only_one_authority_states_is_kept_with_its_source(protein_index):
    by_uniprot = links(protein_index, 9606, ref("uniprot:V9HWD6"))
    assert (by_uniprot["cardinality"], by_uniprot["gene"]) == ("one", ref("hgnc:303", "2025-09-05"))
    assert by_uniprot["pairs"][0]["sources"] == ["uniprot"]
    by_hgnc = links(protein_index, 9606, ref("uniprot:P31946"))
    assert (by_hgnc["cardinality"], by_hgnc["pairs"][0]["sources"]) == ("one", ["hgnc"])
    assert by_hgnc["pairs"][0]["evidence"] == [
        {"role": "complete", "record": 13, "row_key": "hgnc:400", "field": "uniprot_ids", "position": 0}]
    # Two genes, one of them stated by HGNC alone: still two links, and no choice between them.
    assert links(protein_index, 9606, ref("uniprot:P22314"))["cardinality"] == "ambiguous"


def test_a_link_to_a_retired_entry_is_a_relation_and_selects_no_gene(protein_index):
    result = links(protein_index, 9606, ref("uniprot:P60484"))
    assert (result["cardinality"], result["gene"], result["reasons"]) == ("one", None, ["retired-gene-endpoint"])
    assert (result["pairs"][0]["gene"], result["pairs"][0]["status"]) == (ref("hgnc:121", "2025-09-05"), "withdrawn")
    assert result["pairs"][0]["evidence"] == [
        {"role": "idmapping", "record": 45, "row_key": "uniprot:P60484", "field": "HGNC"}]


def test_an_unlinked_primary_has_no_direct_link(protein_index):
    assert links(protein_index, 9606, ref("uniprot:A6NFY7")) == {
        "protein": ref("uniprot:A6NFY7"), "cardinality": "none", "gene": None, "pairs": [], "parent": None,
        "reasons": ["no-direct-link"]}
    # An assertion that could not be linked stays an exclusion: it is not a link.
    assert links(protein_index, 9606, ref("uniprot:A0A024RBG1"))["reasons"] == ["no-direct-link"]


def test_an_isoform_without_a_link_names_its_parent_and_does_not_borrow_its_links(protein_index):
    assert links(protein_index, 9606, ref("uniprot.isoform:O96028-2")) == {
        "protein": ref("uniprot.isoform:O96028-2"), "cardinality": "none", "gene": None, "pairs": [],
        "parent": ref("uniprot:O96028"), "reasons": ["parent-not-expanded"]}
    assert links(protein_index, 9606, ref("uniprot:O96028"))["gene"] == ref("hgnc:12766", "2025-09-05")


@pytest.mark.parametrize(("taxon", "reference", "code"), [
    (10090, {"id": "uniprot:P69905", "release": RELEASE}, "taxon"),
    (None, {"id": "uniprot:P69905", "release": RELEASE}, "taxon"),
    (9606, {"id": "uniprot:P69905"}, "malformed-reference"),
    (9606, {"id": "uniprot:P69905", "release": RELEASE, "label": "HBA"}, "malformed-reference"),
    (9606, {"id": "uniprot:P69905", "release": 2026}, "malformed-reference"),
    (9606, "uniprot:P69905", "malformed-reference"),
    (9606, {"id": "uniprot:P69905", "release": "2026_03"}, "reference-release"),
    (9606, {"id": "uniprot:P69905", "release": "2025-09-05"}, "reference-release"),
    (9606, {"id": "UniProt:P69905", "release": RELEASE}, "reference-release"),
    (9606, {"id": "uniprot:P6990", "release": RELEASE}, "reference-release"),
    (9606, {"id": "hgnc:12766", "release": "2025-09-05"}, "reference-release"),
    (9606, {"id": "ensembl:ENSP00000361930.3", "release": RELEASE}, "reference-release"),
    # Only an active identity has links: a secondary, a missed accession and an unknown isoform have none.
    (9606, {"id": "uniprot:Q9ZZZ1", "release": RELEASE}, "not-active"),
    (9606, {"id": "uniprot:Q9ZZZ9", "release": RELEASE}, "not-active"),
    (9606, {"id": "uniprot:P60483", "release": RELEASE}, "not-active"),
    (9606, {"id": "uniprot.isoform:P69905-9", "release": RELEASE}, "not-active"),
])
def test_links_are_given_only_for_a_release_checked_active_identity(protein_index, taxon, reference, code):
    with pytest.raises(Refusal) as caught:
        links(protein_index, taxon, reference)
    assert caught.value.code == code
