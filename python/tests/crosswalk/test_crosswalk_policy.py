"""What a workflow may use: the strict default and the two independent, default-off permissions."""
from __future__ import annotations

import itertools
from typing import Any

import pytest

from science_crosswalk import CrosswalkError, Policy, decide, resolve


def part_for(index, key, rule="literal"):
    prefix, _, local = key.partition(":")
    return resolve(index, 9606, "gene", prefix, local, rule)


def test_the_default_policy_is_strict():
    assert Policy().record() == {"allow": ["exact"], "versions": ["literal"],
                                 "allow_current_with_shadows": False, "allow_single_secondary": False}


def test_a_policy_is_read_from_explicit_string_parameters():
    policy = Policy.from_parameters({
        "allow": "previous,exact", "versions": "literal,gene-stable", "allow_current_with_shadows": "true",
        "allow_single_secondary": "false", "gene_crosswalk": "dataset:sha256:" + "0" * 64,
    })
    assert policy.record() == {"allow": ["exact", "previous"], "versions": ["gene-stable", "literal"],
                               "allow_current_with_shadows": True, "allow_single_secondary": False}
    assert Policy.from_parameters({}) == Policy()


@pytest.mark.parametrize(
    "parameters",
    [
        {"allow": "exact,secondary"},
        {"allow": "exact,fuzzy"},
        {"allow": "exact,exact"},
        {"allow": ""},
        {"versions": "nearest"},
        {"allow_current_with_shadows": "yes"},
        {"allow_single_secondary": "True"},
    ],
)
def test_an_invalid_policy_aborts_the_job(parameters):
    with pytest.raises(CrosswalkError) as caught:
        Policy.from_parameters(parameters)
    assert caught.value.code == "policy"


@pytest.mark.parametrize("name", ["allow_current_with_shadows", "allow_single_secondary"])
def test_a_permission_is_a_boolean_and_never_its_spelling(name):
    flags: dict[str, Any] = {name: "false"}
    with pytest.raises(CrosswalkError) as caught:
        Policy(**flags)
    assert caught.value.code == "policy"


def test_strict_mode_accepts_an_unshadowed_exact_match_only(gene_index):
    strict = Policy()
    accepted = decide(part_for(gene_index, "hgnc.symbol:NSD2"), strict)
    assert (accepted.accepted, accepted.reasons, accepted.override) == (True, (), None)
    assert decide(part_for(gene_index, "hgnc.symbol:WHSC1"), strict).reasons == ("previous-not-allowed",)
    assert decide(part_for(gene_index, "hgnc.symbol:MMSET"), strict).reasons == ("alias-not-allowed",)
    collapsed = decide(part_for(gene_index, "ensembl:ENSG00000109685.15", "gene-stable"), strict)
    assert (collapsed.accepted, collapsed.reasons) == (False, ("version-collapse-not-allowed",))
    assert decide(part_for(gene_index, "ensembl:ENSG00000109685", "gene-stable"), strict).accepted


def test_each_match_type_and_the_version_collapse_need_their_own_permission(gene_index):
    whsc1 = part_for(gene_index, "hgnc.symbol:WHSC1")
    mmset = part_for(gene_index, "hgnc.symbol:MMSET")
    previous = Policy(allow=("exact", "previous"))
    assert decide(whsc1, previous).accepted
    # MMSET is an alias on the same entry: the previous-symbol permission does not cover it.
    assert decide(mmset, previous).reasons == ("alias-not-allowed",)
    assert decide(mmset, Policy(allow=("alias", "exact"))).accepted
    versioned = part_for(gene_index, "ensembl:ENSG00000109685.15", "gene-stable")
    assert decide(versioned, Policy(versions=("gene-stable", "literal"))).accepted


def test_a_previous_match_with_agreeing_history_needs_only_the_previous_permission(gene_index):
    part = part_for(gene_index, "hgnc.symbol:A1S9T")
    assert decide(part, Policy()).reasons == ("previous-not-allowed",)
    decision = decide(part, Policy(allow=("exact", "previous")))
    assert (decision.accepted, decision.override) == (True, None)


@pytest.mark.parametrize(("shadows", "secondary"), list(itertools.product([False, True], repeat=2)))
def test_only_the_shadow_permission_changes_a_shadowed_current_symbol(gene_index, shadows, secondary):
    part = part_for(gene_index, "hgnc.symbol:XBP1")
    before = repr(part)
    decision = decide(part, Policy(allow_current_with_shadows=shadows, allow_single_secondary=secondary))
    assert decision.accepted is shadows
    if shadows:
        assert decision.reasons == ()
        assert decision.override == {"permission": "allow_current_with_shadows",
                                     "strict_reason": "current-symbol-shadowed"}
    else:
        assert decision.reasons == ("current-symbol-shadowed",)
        assert decision.override is None
    # Enabling a permission changes neither the lookup evidence nor any other requirement.
    assert repr(part) == before


def test_the_shadow_permission_still_needs_exact_to_be_allowed(gene_index):
    part = part_for(gene_index, "hgnc.symbol:XBP1")
    decision = decide(part, Policy(allow=("previous",), allow_current_with_shadows=True))
    assert (decision.accepted, decision.override) == (False, None)
    assert decision.reasons == ("current-symbol-shadowed", "exact-not-allowed")


def test_a_permission_that_changed_nothing_is_not_recorded(gene_index):
    decision = decide(part_for(gene_index, "hgnc.symbol:NSD2"),
                      Policy(allow_current_with_shadows=True, allow_single_secondary=True))
    assert (decision.accepted, decision.override) == (True, None)


@pytest.mark.parametrize(
    ("key", "rule", "reason"),
    [
        ("hgnc.symbol:OLDX", "literal", "multiple-identities"),
        ("hgnc.symbol:SPLT", "literal", "split-history"),
        ("hgnc.symbol:DIVG", "literal", "conflicting-history"),
        ("hgnc:6", "literal", "retired-entry"),
        ("hgnc.symbol:NOPE", "literal", "unknown-symbol"),
        ("ensembl:ENSG99999999999.15", "gene-stable", "no-hgnc-link"),
    ],
)
def test_no_permission_accepts_an_unresolved_result(gene_index, key, rule, reason):
    everything = Policy(allow=("alias", "exact", "isoform", "previous"), versions=("gene-stable", "literal"),
                        allow_current_with_shadows=True, allow_single_secondary=True)
    decision = decide(part_for(gene_index, key, rule), everything)
    assert (decision.accepted, decision.reasons, decision.override) == (False, (reason,), None)
