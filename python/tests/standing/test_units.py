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


def test_disjoint_time_veto_overrides_matching_dataset(certified_work, monkeypatch):
    from beliefs.reservation import ExposureEvent
    from helpers.analysis import assess_target
    from helpers.world import build_belief_world
    from science.config import ReadContext
    from science.standing import capture, rows
    from science.standing._exposure import Analysis, exposure

    cfg = build_belief_world(certified_work)
    address, value = assess_target(cfg, certified_work)
    pair = capture(ReadContext.open(cfg), "proposition:p1")
    selected = rows(pair, value.key())
    dataset, = exposure(pair, selected).by_address[address].analysis.observed
    contract = profile(dimension("t", None))
    contract.operator = lambda _: NS(term="op")
    spec = NS(estimand=NS(operator="op"),
              applicability=NS(restrictions=lambda: {"t": TimeIntervalRestriction(B, D)}))
    monkeypatch.setattr("science.standing._exposure._analysis",
                        lambda *_: Analysis("analysis-spec:s", spec, (dataset,)))
    actor = "session:" + "a" * 32

    def event(start, end):
        return ExposureEvent("read", (dataset,), (IntervalUnit(start, end),), "exposing", "look", (), "seen",
                             actor, actor, "2026-11-10", (), ())

    disjoint, overlap = event(A, B), event(A, C)
    monkeypatch.setattr("science.standing._exposure.exposure_events", lambda _: [disjoint, overlap])
    order = NS(before=lambda x, y: x in (disjoint.id, overlap.id))
    captured = NS(view=pair.view, order=order, arguments={"profile": contract})
    result = exposure(captured, selected)
    assert result.unrelated == 1
    item = result.by_address[address]
    for standing in (item.spec, item.run):
        assert standing.label == "after recorded exposure"
        assert [w.event.id for w in standing.witnesses] == [overlap.id]
