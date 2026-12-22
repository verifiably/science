from types import SimpleNamespace as NS

import pytest
from beliefs import stored
from beliefs.lineage import Basis, LineageSnapshot, Route
from beliefs.reservation import Group, IntervalUnit, RecordUnit, TermUnit
from beliefs.restriction import TermRestriction, TimeIntervalRestriction, UnionRestriction
from beliefs.scope_graph import ScopeGraph
from helpers.reservation import COHORT, assignment_node, assignment_facet, group

from science.standing._lineage import Lineage
from science.standing._reservation import coverage, reservations


A, B, C, D, E = (f"2021-01-0{i}T00:00:00Z" for i in range(1, 6))


def assignment(**fields):
    return assignment_node(assignment_facet(**fields), actor="fixture")


def analysis(observed=(), **restrictions):
    return NS(address="spec", observed=observed,
              spec=NS(applicability=NS(restrictions=lambda: restrictions)))


def compare_chain(nodes, when, name="mm-roster"):
    view = NS(iter_stored=lambda: iter(nodes), resolve=str)
    def before(x, y):
        return x in when and y in when and when[x] < when[y]
    captured = NS(view=view, order=NS(before=before), arguments={"profile": NS(scope_graphs={})})
    example = NS(analysis=analysis(d=TermRestriction(COHORT, "a")))
    return reservations(captured, {"assessment:a": example, "assessment:b": example}, name)


def test_history_at_spec():
    root = assignment(groups=[group("a", role="reserved")])
    later = assignment(groups=[group("a")], predecessor=root.id, flagged=["assessment:a"],
                       evidence=["note:change"])
    nodes = [later, root]
    times = {root.id: 1, "spec": 2, later.id: 3}
    result = compare_chain(nodes, times)
    a, b = result.by_address.values()
    assert a.coverage.label == b.coverage.label == "reserved"
    assert a.assignment == stored.reservation_assignment_value(root)
    assert a.flags == (later.id,) and b.flags == ()
    after = compare_chain(nodes, times | {"spec": 4}).by_address["assessment:a"]
    assert after.coverage.label == "open" and after.assignment.id == later.id and after.flags == ()
    assert compare_chain(nodes, times | {"spec": 0}).by_address["assessment:a"].reason == "no assignment before the spec"
    for positions in (times | {"spec": 1}, {root.id: 1, "spec": 2}, {}):
        row = compare_chain(nodes, positions).by_address["assessment:a"]
        assert row.reason == "assignment order not established" and not row.assignment


def test_unknown_assignment_order_preserves_only_proven_later_flags():
    from science.standing._report import _reservation

    root = assignment(groups=[group("a", role="reserved")])
    later = assignment(groups=[group("a")], predecessor=root.id, flagged=["assessment:a"],
                       evidence=["note:change"])
    nodes = [later, root]
    unknown = "assignment order not established"
    a, b = compare_chain(nodes, {"spec": 2, later.id: 3}).by_address.values()
    assert a.assignment is b.assignment is None
    assert a.coverage is b.coverage is None
    assert _reservation(a) == f"{unknown} | flagged by {later.id}"
    assert _reservation(b) == unknown
    unresolved = compare_chain(nodes, {root.id: 1, "spec": 2}).by_address["assessment:a"]
    assert _reservation(unresolved) == unknown


def test_chain_failures():
    root = assignment()
    scoped = assignment(scope="proposition:p")
    for nodes in ([], [scoped]):
        assert compare_chain(nodes, {}).message == "no chain mm-roster in the view"
    first = assignment(predecessor=root.id, account="one")
    second = assignment(predecessor=root.id, account="two")
    for nodes, why in (([root, assignment(account="other")], "two roots"),
                       ([root, first, second], "two heads"), ([first], "missing predecessor"),
                       ([root, assignment(predecessor=root.id)], "assignment-unchanged")):
        result = compare_chain(nodes, {})
        assert not result.by_address
        assert "reservation standing unavailable" in result.message and why in result.message


def test_no_chain_no_lookup(monkeypatch):
    monkeypatch.setattr("science.standing._reservation.assignment_head", lambda *a, **kw: pytest.fail())
    assert compare_chain([], {}, None).message is None


def role(name, *units):
    return Group(units, name, None, None)


@pytest.mark.parametrize("spans,expected,roles", [
    ((("reserved", A, E),), "reserved", ("reserved",)),
    ((("open", "open", C), ("reserved", C, "open")), "mixed", ("open", "reserved")),
    ((("reserved", B, C), ("withheld", D, E)), "partly covered", ("reserved",)),
    ((("reserved", A, B), ("withheld", D, E)), "not covered", ()),
])
def test_interval_coverage(spans, expected, roles):
    groups = [role(name, IntervalUnit(lo, hi)) for name, lo, hi in spans]
    result = coverage(analysis(t=TimeIntervalRestriction(B, D)), NS(shape="interval", groups=groups), None, None)
    assert (result.label, result.roles) == (expected, roles)
    assert result.total == 1 and result.full == int(expected in ("reserved", "mixed"))


def test_interval_union_and_gap():
    a = analysis(t=TimeIntervalRestriction(A, E))
    for start, expected in ((C, "unresolved"), (D, "partly covered")):
        g = role("unresolved", IntervalUnit(A, C), IntervalUnit(start, E))
        assert coverage(a, NS(shape="interval", groups=[g]), None, None).label == expected


def test_term_roles():
    lower, upper = (("term", COHORT, term) for term in ("a", "all"))
    p = NS(scope_graphs={"d": ScopeGraph("d", {}, {lower: {upper}}, {}, ())})
    a, b = (TermRestriction(COHORT, t) for t in ("a", "b"))
    groups = [role("reserved", TermUnit(COHORT, "all"))]
    chain = NS(shape="term", groups=groups)
    assert coverage(analysis(d=a), chain, None, p).label == "reserved"
    assert coverage(analysis(e=a), chain, None, p).label == "not covered"
    both = analysis(d=UnionRestriction((a, b)), z=TermRestriction("other/type", "x"))
    result = coverage(both, chain, None, p)
    assert (result.label, result.full, result.total) == ("partly covered", 1, 2)
    groups.append(role("open", TermUnit(COHORT, "b")))
    result = coverage(both, chain, None, p)
    assert (result.label, result.roles) == ("mixed", ("open", "reserved"))
    assert coverage(analysis(), chain, None, p).label == "not covered"


def test_record_roles():
    p, a, b, c = ("dataset:" + key for key in "pabc")
    bases = {x: Basis("single", (Route(x, "r", "r", y, y, (y,)),)) for x, y in ((a, p), (b, p), (c, a))}
    paths = Lineage(LineageSnapshot((), bases, {}))
    groups = [role("open", RecordUnit(a)), role("reserved", RecordUnit(b))]
    chain = NS(shape="record", groups=groups)
    parent = coverage(analysis((p,)), chain, paths, None)
    assert (parent.label, parent.contains) == ("not covered", ("open", "reserved"))
    groups.append(role("open", RecordUnit(p)))
    parent = coverage(analysis((p,)), chain, paths, None)
    assert (parent.label, parent.contains) == ("open", ("reserved",))
    assert coverage(analysis((b,)), chain, paths, None).label == "reserved"
    assert coverage(analysis((c, b)), chain, paths, None).label == "mixed"
    partial = coverage(analysis((p, "dataset:x")), chain, paths, None)
    assert (partial.label, partial.contains, partial.full, partial.total) == ("partly covered", ("reserved",), 1, 2)


def test_record_assignment_uses_captured_lineage(certified_work):
    from beliefs.corpus import ReadView
    from helpers.reservation import hold_record
    from helpers.world import build_belief_world, hold_fixture_dataset

    cfg = build_belief_world(certified_work)
    dataset = hold_fixture_dataset(cfg, "matrix", b"held", "Held")
    root = assignment(groups=[{"units": [{"record": dataset}], "role": "reserved"}])
    hold_record(cfg.write_root, cfg.profile, root)
    captured = NS(view=ReadView.opened_at(cfg.write_root).captured(),
                  order=NS(before=lambda x, y: (x, y) == (root.id, "spec")),
                  arguments={"profile": cfg.profile})
    evidence = {"assessment:a": NS(analysis=analysis((dataset,)))}
    result = reservations(captured, evidence, "mm-roster")
    assert result.message is None
    assert result.by_address["assessment:a"].coverage.label == "reserved"
