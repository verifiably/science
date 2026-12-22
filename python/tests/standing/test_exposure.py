from types import SimpleNamespace as NS

import pytest
from beliefs.errors import MalformedRecord
from beliefs.reservation import TermUnit
from beliefs.restriction import TermRestriction
from helpers.analysis import assess_target
from helpers.world import build_belief_world

from science.config import ReadContext
from science.standing import capture, rows, Unavailable
from science.standing._exposure import exposure, later_readout, reduce_events, Witness, RunCoverage


def before(x, y):
    return int(x[-1]) < int(y[-1])


def test_readout_coverage():
    term = TermUnit("a/b", "c")
    event = NS(id="e8", units=(term,))
    cover = RunCoverage({"d"}, {"t": TermRestriction(term.sort, term.term)})
    other = RunCoverage({"x"}, {})
    def read(runs, refs=("d",), record="r3"):
        return later_readout(record, event, refs, runs, before, NS(scope_graphs={}))
    assert read({"r3": cover}) and read({"r4": cover, "r5": other}, ("d", "x"))
    assert not read({"r2": other, "r5": cover}) and not read({"r5": cover}, ("d", "x"))
    assert not read({}) and not read({"r4": other}, ())
    assert not read({"q3": cover}) and not read({"r8": cover}, record="r8")
    assert read({"r5": cover}, ())  # source subject, explicit unit


def test_reduction_retains_possible_and_truncates():
    witnesses = [Witness(NS(id=f"e{i}"), "after recorded exposure", ()) for i in range(7)]
    possible = Witness(NS(id="a"), "overlap not established", ("unknown",))
    assert reduce_events([possible], False).label == "overlap not established"
    assert reduce_events([possible], True).label == "order not established"
    result = reduce_events([*reversed(witnesses), possible], True)
    assert result.label == "after recorded exposure" and result.total == 8
    assert [w.event.id for w in result.witnesses] == ["a", "e0", "e1", "e2", "e3"]


def test_frozen_spec_and_events(certified_work, monkeypatch):
    cfg = build_belief_world(certified_work)
    address, value = assess_target(cfg, certified_work)
    captured = capture(ReadContext.open(cfg), "proposition:p1")
    selected = rows(captured, value.key())
    result = exposure(captured, selected)
    item = result.by_address[address]
    assert item.spec.label == item.run.label == "no exposure recorded before"
    assert result.unrelated == result.outside == 0

    def broken(view):
        raise MalformedRecord("bad event")
    monkeypatch.setattr("science.standing._exposure.exposure_events", broken)
    with pytest.raises(Unavailable, match="bad event"):
        exposure(captured, selected)


def test_event_inventory(certified_work, monkeypatch):
    from beliefs.reservation import ExposureEvent, RecordUnit, IntervalUnit
    cfg = build_belief_world(certified_work)
    address, value = assess_target(cfg, certified_work)
    captured = capture(ReadContext.open(cfg), "proposition:p1")
    selected = rows(captured, value.key())
    observed, = exposure(captured, selected).by_address[address].analysis.observed
    run = "run:" + value.run
    actor = "session:" + "a" * 32
    interval = IntervalUnit("open", "2021-01-01T00:00:00Z")

    def event(subjects, units, runs=(), effect="exposing"):
        return ExposureEvent("read" if subjects else "knowledge", subjects, units, effect, "look", (), "seen",
                             actor, actor, "2026-11-10", ("proposition:other",), runs)

    matched = event((observed,), (interval,), (run,))
    missed = event((), (interval,))
    unknown = event((), (TermUnit("other/sort", "x"), TermUnit("other/sort", "y")))
    late = event((), (RecordUnit(observed),), (run,))
    ignored = event((observed,), (), effect="non-exposing")
    missing = event((observed,), (), ("run:absent",))
    events = [matched, missed, missed, unknown, late, ignored, missing]
    monkeypatch.setattr("science.standing._exposure.exposure_events", lambda _: events)
    positions = {"analysis-spec:" + value.spec: 1, run: 2, **{e.id: 3 for e in events}}
    monkeypatch.setattr(captured.order, "before", lambda x, y: positions[x] < positions[y])
    result = exposure(captured, selected)
    assert result.unrelated == result.outside == 2
    assert result.outside_counts == {"intervals": 1, "other/sort": 1}
    item = result.by_address[address]
    for standing in (item.spec, item.run):
        assert standing.label == "order not established"
        assert {w.event.id for w in standing.witnesses} == {matched.id, missing.id}
    positions[late.id] = 0
    assert exposure(captured, selected).by_address[address].spec.label == "after recorded exposure"


def test_later_readout_uses_the_live_run_for_both_spellings(certified_work, monkeypatch):
    from dataclasses import replace
    from beliefs.reservation import ExposureEvent

    cfg = build_belief_world(certified_work)
    address, value = assess_target(cfg, certified_work)
    captured = capture(ReadContext.open(cfg), "proposition:p1")
    row, = rows(captured, value.key())
    observed, = exposure(captured, (row,)).by_address[address].analysis.observed
    live = "run:" + value.run
    resolve = captured.view.resolve
    monkeypatch.setattr(captured.view, "resolve", lambda ref: live if ref == "run:old" else resolve(ref))
    actor = "session:" + "a" * 32
    for citation in (live, "run:old"):
        event = ExposureEvent("read", (observed,), (), "exposing", "look", (), "seen",
                              actor, actor, "2026-11-10", (), (citation,))
        positions = {"analysis-spec:" + value.spec: 1, live: 2, event.id: 3}
        monkeypatch.setattr("science.standing._exposure.exposure_events", lambda _: [event])
        def position(ref):
            return positions[captured.view.resolve(ref) or ref]

        monkeypatch.setattr(captured.order, "before", lambda x, y: position(x) < position(y))
        for run in (value.run, "old"):
            selected = replace(row, assessment=replace(row.assessment, run=run))
            item = exposure(captured, (selected,)).by_address[address]
            assert item.spec.label == item.run.label == "no exposure recorded before"
