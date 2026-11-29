"""§6.3's pair rule against the accepted rule-case table (sci-0aa659 rule-cases.txt)."""
import itertools

import pytest

from science.placement import SAMPLE_SIZE, Refusal, Side, decide, inclusion_of
from test_shared_views_walk import placement_oracle

# The accepted table, copied from rule-cases.txt as the independent expectation:
# (overlap, effect, shows) for every combination the three rules allow.
ACCEPTED = {
    ("no", "in effect", "yes"),
    ("no", "lapsed", "no"),
    ("no", "none", "no"),
    ("no", "none (target unresolved)", "no"),
    ("no", "undetermined (incomplete)", "undetermined"),
    ("no", "undetermined (tip refused)", "undetermined"),
    ("undetermined", "lapsed", "undetermined"),
    ("undetermined", "none", "undetermined"),
    ("undetermined", "undetermined (tip refused)", "undetermined"),
    ("yes", "lapsed", "yes"),
    ("yes", "none", "yes"),
}
EFFECT = {
    "none": "none", "target-unresolved": "none (target unresolved)", "lapsed": "lapsed",
    "undetermined-refused": "undetermined (tip refused)", "in-effect": "in effect",
    "undetermined-incomplete": "undetermined (incomplete)",
}
P_STATES = ["evaluates,nonempty", "evaluates,empty", "partly refused,nonempty", "partly refused,empty",
            "no tip evaluates"]
V_STATES = ["no standing tip", *P_STATES]
INSIDE, OUTSIDE = "dataset:inside", "dataset:outside"


def side(state, name, *, selects):
    """A Side in `state`; its nonempty selection is `selects`."""
    if state == "no standing tip":
        return Side((), {}, ())
    first, second = f"{name}1".ljust(32, "0"), f"{name}2".ljust(32, "0")
    picked = frozenset(selects) if state.endswith("nonempty") else frozenset()
    if state.startswith("evaluates"):
        return Side((first,), {first: picked}, ())
    if state.startswith("partly refused"):
        return Side((first, second), {first: picked}, (Refusal(second, "address-unknown", ("dataset:x",)),))
    return Side((first,), {}, (Refusal(first, "record-malformed", ()),))


def cases():
    for p, v, complete, included in itertools.product(P_STATES, V_STATES, (True, False), (True, False)):
        both = p.endswith("nonempty") and v.endswith("nonempty")
        for witness in ((False, True) if both else (False,)):
            yield p, v, complete, included, witness


def outcome(p, v, complete, included, witness):
    project = side(p, "a", selects={INSIDE})
    view = side(v, "b", selects={INSIDE if witness else OUTSIDE})
    inclusion = "included" if included else None
    pair = decide(project, view, inclusion=inclusion, complete=complete)
    expected = placement_oracle(project.tips, project.selected, project.refusals,
                                view.tips, view.selected, view.refusals, inclusion, complete)
    return pair, expected


def test_every_combination_is_an_accepted_row_and_every_accepted_row_is_reached():
    reached = set()
    for case in cases():
        pair, _ = outcome(*case)
        reached.add((pair.overlap, EFFECT[pair.effect], pair.shows))
    assert reached == ACCEPTED
    assert len(reached) == 11


@pytest.mark.parametrize("case", list(cases()), ids=lambda case: "/".join(map(str, case)))
def test_each_state_matches_the_accepted_rule(case):
    pair, expected = outcome(*case)
    assert (pair.overlap, pair.effect, pair.shows) == expected
    assert not (pair.overlap == "yes" and pair.effect == "in-effect")  # F4


def test_reviewer_case_one_a_refused_project_still_includes_an_empty_view():
    project = side("no tip evaluates", "a", selects=())
    view = side("evaluates,empty", "b", selects=())
    pair = decide(project, view, inclusion="included", complete=True)
    assert (pair.overlap, pair.effect, pair.shows) == ("no", "in-effect", "yes")


def test_reviewer_case_two_a_fork_outside_the_region_lapses_and_stays_undetermined():
    project = side("evaluates,nonempty", "a", selects={INSIDE})
    view = side("partly refused,nonempty", "b", selects={OUTSIDE})
    pair = decide(project, view, inclusion="included", complete=True)
    assert (pair.overlap, pair.effect, pair.shows) == ("undetermined", "lapsed", "undetermined")


def test_overlap_not_containment_a_view_reaching_outside_the_region_shows():
    """Predecessor question 0167: part of its subject lies outside the project's region."""
    project = Side(("a" * 32,), {"a" * 32: frozenset({INSIDE})}, ())
    view = Side(("b" * 32,), {"b" * 32: frozenset({INSIDE, OUTSIDE})}, ())
    assert decide(project, view, inclusion=None, complete=True).shows == "yes"


def test_an_affirmative_witness_survives_a_refused_sibling_tip():
    project = Side(("a" * 32,), {"a" * 32: frozenset({INSIDE})}, ())
    view = side("partly refused,nonempty", "b", selects={INSIDE})
    pair = decide(project, view, inclusion=None, complete=False)
    assert (pair.overlap, pair.shows, pair.witnesses) == ("yes", "yes", (INSIDE,))


def test_a_row_reports_the_full_witness_count_and_the_first_sorted_addresses():
    shared = {f"dataset:d{index}" for index in range(5)}
    project = Side(("a" * 32,), {"a" * 32: frozenset(shared | {"dataset:p-only"})}, ())
    view = Side(("b" * 32, "c" * 32), {"b" * 32: frozenset(shared), "c" * 32: frozenset({"dataset:v-only"})}, ())
    pair = decide(project, view, inclusion=None, complete=True)
    assert len(pair.witnesses) == 5 and pair.sample == tuple(sorted(shared))[:SAMPLE_SIZE]


@pytest.mark.parametrize("statuses, expected", [
    ((), None), (("withdrawn",), "withdrawn"), (("included",), "included"),
    (("withdrawn", "included"), "included"), (("withdrawn", "withdrawn"), "withdrawn"),
])
def test_an_inclusion_counts_as_included_when_any_tip_says_so(statuses, expected):
    assert inclusion_of(statuses) == expected


def test_a_side_answers_each_tip_exactly_once():
    with pytest.raises(ValueError):
        Side(("a" * 32,), {}, ())
    with pytest.raises(ValueError):
        Side(("a" * 32,), {"a" * 32: frozenset()}, (Refusal("a" * 32, "address-unknown", ()),))
