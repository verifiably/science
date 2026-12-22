from types import SimpleNamespace as NS

import pytest
from beliefs.reservation import TermUnit, IntervalUnit
from beliefs.restriction import TermRestriction, TimeIntervalRestriction, UnionRestriction
from beliefs.scope_graph import ScopeGraph

from science.standing._units import compare_units, covers


SORT = "example/cohort"
A, B, C, D, E = (f"2020-01-0{i}T00:00:00Z" for i in range(1, 6))


def dimension(term, sort=SORT, applies=True):
    form = NS(form="term" if sort else "time-interval", sort=sort)
    return NS(term=term, placement="applicability", restriction=NS(form="union", of=form),
              applies_to={"op"} if applies else set())


def profile(*dims):
    lower, upper = (("term", SORT, t) for t in ("a", "all"))
    graph = ScopeGraph("d", {}, {lower: frozenset({upper})}, {}, ())
    return NS(dimensions={d.term: d for d in dims}, scope_graphs={"d": graph}, sorts={SORT})


def test_terms():
    a, b = (TermRestriction(SORT, t) for t in ("a", "b"))
    p = profile(dimension("d"), dimension("e"), dimension("f", applies=False))
    units = (TermUnit(SORT, "all"),)
    result = compare_units(p, "op", {"d": UnionRestriction((a, b))}, units)
    assert result.demonstrated
    assert [(x.dimension, x.reason) for x in result.pairs] == [
        ("d", "broader"), ("d", "unknown"), ("e", f"spec unrestricted on {SORT}"),
        ("f", f"no applicable {SORT} dimension for this claim")]
    assert not covers(units[0], {"d": a}, p)
    assert covers(TermUnit(SORT, "a"), {"d": UnionRestriction((a, b))}, p)
    unknown = compare_units(p, "op", {"d": b}, units)
    assert not unknown.demonstrated and unknown.possible
    assert compare_units(profile(), "op", {}, units).pairs[0].reason == f"contract has no {SORT} dimension"
    assert compare_units(p, "op", {}, (TermUnit("other/sort", "x"),)).outside == {"other/sort"}


@pytest.mark.parametrize("span,expected", [
    ((A, B), "disjoint"), ((A, C), "overlapping"), ((B, D), "equal"),
    ((B, C), "narrower"), ((A, E), "broader"), ((D, E), "disjoint")])
def test_time_veto(span, expected):
    p = profile(dimension("t", None))
    restriction = {"t": TimeIntervalRestriction(B, D)}
    unit = IntervalUnit(*span)
    result = compare_units(p, "op", restriction, (unit,))
    assert result.pairs[0].reason == expected
    assert result.veto == (expected == "disjoint")
    assert result.demonstrated != result.veto
    assert covers(unit, restriction, p) == (expected in ("equal", "narrower"))
    assert not compare_units(p, "op", restriction, (unit, IntervalUnit(B, C))).veto
    assert not compare_units(p, "op", {}, (unit,)).veto
    outside = compare_units(profile(), "op", {}, (unit,))
    assert outside.outside == {"intervals"} and not outside.veto and not outside.possible
