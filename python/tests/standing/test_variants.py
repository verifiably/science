"""Changes to one cause at a time. The outside-input case lives in test_mount_citations."""

from dataclasses import replace
from functools import partial

import pytest
from beliefs import stored
from beliefs.root import init_corpus_root, open_corpus, open_world
from beliefs.spec import SpecInput
from beliefs.world import Fresh
from helpers.analysis import refreeze_spec
from helpers.snapshot import Derived, Root
from helpers.world import FIXTURE_AUTHORITY, pins_for

from science.commands import belief, record
from science.config import ReadContext
from science.refusal import Refused
from science.world_belief import publish_session_epoch
from ._worked import CHAIN, NONE, PRIOR, UNKNOWN, check, finish, group, read, restore, session, start, tables


# These cases depend on order and membership, independent of the execution policy.
SPLIT = Root("variant-tables", partial(tables, portable=True))
ROOTED = Derived("variant-root", SPLIT, partial(start, portable=True))
ALL_ROWS = Derived("variant-all", ROOTED, partial(finish, portable=True))
NAMES = ("a1", "a2", "a2b", "a3", "a4")


def test_two_frozen(certified_worker_work):
    w = restore(certified_worker_work, ROOTED)
    with session(w, portable=True) as t:
        t.claim()
        first = t.spec("held", reads=True)
        second = t.spec("held", reads=True, parameters=["alpha=0.1"])
        _, one = t.assess("one", "held", spec=first)
        seen = t.event(w["held"], runs=[one])
        _, two = t.assess("two", "held", spec=second)
        t.event(w["held"], runs=[two])
    rows = read(w, "one", "two")
    check(rows[w["one"]], (NONE,))
    check(rows[w["two"]], (NONE,), (PRIOR, seen))


@pytest.mark.parametrize("case", ["knowledge", "sibling", "third", "late", "mixed", "unrelated"])
def test_event_variants(certified_worker_work, case):
    w = restore(certified_worker_work, ROOTED)
    with session(w, portable=True) as t:
        t.claim()
        discovery = w["discovery"]
        unit = {"record": discovery}
        if case == "knowledge":
            event = t.event(units=[{"record": w["held"]}])
            t.assess("a2", "held", reads=True)
            check(read(w, "a2")[w["a2"]], (PRIOR, event))
        elif case == "sibling":
            source = t.mint("source", title="Data", doi="10.1000/test")
            t.event(source, units=[unit])
            t.assess("a2", "held", reads=True)
            check(read(w, "a2")[w["a2"]], (NONE,))
        elif case == "third":
            event = t.event(discovery, w["third"], units=[unit])
            t.assess("a4", "third")
            check(read(w, "a4")[w["a4"]], (PRIOR, event))
        else:
            spec = t.spec("discovery", reads=True)
            if case == "late":
                event = t.event(discovery, units=[unit])
            _, run = t.assess("a1", "discovery", spec=spec)
            if case == "mixed":
                event = t.event(discovery, runs=[w["characterize"], run])
            else:
                t.event(discovery, runs=[run])
                if case == "unrelated":
                    other = t.execute("third", t.spec("third"))
                    event = t.event(discovery, runs=[other])
            check(read(w, "a1")[w["a1"]], (UNKNOWN, event),
                  (PRIOR if case == "late" else UNKNOWN, event))


def _mount(w):
    cfg = w["cfg"]
    root = w["work"] / "another"
    init_corpus_root(root, authority=FIXTURE_AUTHORITY)
    writer = open_corpus(root, authority=FIXTURE_AUTHORITY, profile=cfg.profile)
    writer.adopt_manifest(profile=pins_for(cfg.profile))
    world = replace(cfg.world, corpus_roots=(cfg.write_root, root))
    open_world(world, authority=FIXTURE_AUTHORITY).admit(root, provenance=Fresh())
    w["cfg"] = replace(cfg, world=world)
    return root, writer


def test_import(certified_worker_work):
    w = restore(certified_worker_work, ALL_ROWS)
    source = ReadContext.open(w["cfg"]).write_view()
    members = tuple(n for n in source.iter_stored() if n.kind not in ("act-report", "holdings-observation"))
    root, writer = _mount(w)
    writer.import_bundle(members, observer="fixture", instrument="fixture", opened_at="T0", closed_at="T1")
    cfg = w["cfg"]
    w["cfg"] = replace(cfg, write_root=root, world=replace(cfg.world, corpus_roots=(root,)))
    rows = read(w, *NAMES)
    for name in NAMES:
        row = rows[w[name]]
        assert "reservation: assignment order not established" in row
        if name == "a4":
            check(row, (NONE,))
        elif name == "a1":
            check(row, (UNKNOWN, w["e3"], w["first"]))
        else:
            check(row, (UNKNOWN, w["e5"]))


@pytest.mark.parametrize("case", ["late root", "held only", "ancestor", "parent"])
def test_reservation_variants(certified_worker_work, case):
    w = restore(certified_worker_work, SPLIT)
    with session(w, portable=True) as t:
        groups = [group("reserved", w["held"])]
        if case != "held only":
            groups.append(group("open", w["measurements" if case == "ancestor" else "discovery"]))
        if case != "late root":
            t.root(*groups)
        w["characterize"] = t.split("discovery", "summary", "str(len(rows))")
        t.characterize_event()
        t.claim()
        t.assess("a1", "discovery", reads=True)
        t.assess("a2", "held", reads=True)
        if case == "late root":
            t.root(*groups)
        if case in ("ancestor", "parent"):
            t.assess("whole", "measurements")
    rows = read(w, "a1", "a2", *(["whole"] if "whole" in w else []))
    check(rows[w["a1"]], (PRIOR, w["e3"]))
    check(rows[w["a2"]], (NONE,))
    if case == "late root":
        assert "no assignment before the spec" in rows[w["a2"]]
        return
    assert "reserved under " + w["root"] in rows[w["a2"]]
    role = "not covered" if case == "held only" else "open"
    assert f"reservation: {role} under " + w["root"] in rows[w["a1"]]
    if "whole" in w:
        check(rows[w["whole"]], (PRIOR, w["e3"]))
        expected = "open, contains reserved" if case == "ancestor" else "not covered, contains open, reserved"
        assert f"reservation: {expected} under " + w["root"] in rows[w["whole"]]


def test_multiple_observed_inputs(certified_worker_work):
    w = restore(certified_worker_work, ROOTED)
    cfg = w["cfg"]
    with session(w, portable=True) as t:
        t.characterize_event()
        t.claim()
        spec = t.spec("held")
    writer = open_corpus(cfg.write_root, authority=FIXTURE_AUTHORITY, profile=cfg.profile)
    base = stored.analysis_spec_value(writer.read_view.get(spec), profile=cfg.profile)
    inputs = (base.input_roles[0], SpecInput("observes", w["discovery"], "observation"))
    frozen = refreeze_spec(cfg, base, input_roles=inputs)
    writer.add(stored.analysis_spec_node(frozen))
    run = writer.add(stored.run_node("both", title="Both", spec=frozen.identity, observes=[w["held"], w["discovery"]]))
    w["both"] = writer.add(stored.assessment_node(
        "both", title="Both", spec=frozen.identity, run=run.id, proposition=w["prop"], outcome="supported",
        interpretation_rule=frozen.interpretation_rule, target=frozen.assessed_target)).id
    row = read(w, "both")[w["both"]]
    check(row, (PRIOR, w["e3"]))
    assert "mixed (open, reserved, 2/2 covered) under " + w["root"] in row


def test_fork(certified_worker_work):
    from helpers.reservation import assignment_facet, assignment_node, digest, hold_record

    w = restore(certified_worker_work, ALL_ROWS)
    groups = sorted((group("open", w["discovery"]), group("reserved", w["held"])),
                    key=lambda g: g["units"][0]["record"])
    fork = assignment_facet(chain=CHAIN, groups=groups, inputs={"roster.yaml": digest("fork")},
                            events=[w["cut"]], predecessor=w["root"])
    # Each holder succeeds the same root exactly once, so neither local
    # chain is damaged. Only the combined view sees two candidate heads.
    view = ReadContext.open(w["cfg"]).write_view()
    members = tuple(n for n in view.iter_stored() if n.kind == "dataset"
                    or (n.kind == "run" and not stored.run_spec(n)) or n.id in (w["root"], w["cut"]))
    root, writer = _mount(w)
    writer.import_bundle(members, observer="fixture", instrument="fixture", opened_at="T0", closed_at="T1")
    hold_record(root, w["cfg"].profile, assignment_node(fork, actor="fixture"))
    publish_session_epoch(w["cfg"])
    rows = read(w, *NAMES)
    assert "reservation standing unavailable" in rows["reservation"]
    check(rows[w["a1"]], (PRIOR, w["e3"]))


def test_local_other_holder(certified_worker_work):
    w = restore(certified_worker_work, ALL_ROWS)
    root, _ = _mount(w)
    w["cfg"] = replace(w["cfg"], write_root=root, coordination=None)
    check(read(w, *NAMES)[w["a1"]], (PRIOR, w["e3"]))


def test_second_root_event(certified_worker_work):
    w = restore(certified_worker_work, ALL_ROWS)
    other, _ = _mount(w)
    with session(dict(w, cfg=replace(w["cfg"], write_root=other))) as t:
        event = t.event(w["third"])
    publish_session_epoch(w["cfg"])
    row = read(w, *NAMES)[w["a4"]]
    check(row, (UNKNOWN, event))
    fields = dict(record.handle(ReadContext.open(w["cfg"]), address=w["a4"])[0].pairs)
    assert f"spec: {fields['spec']} | run: {fields['run']}" in row


def test_new_successor_after_epoch(certified_worker_work):
    w = restore(certified_worker_work, ALL_ROWS)
    _mount(w)
    cfg = w["cfg"]
    publish_session_epoch(cfg)
    with session(w) as t:
        t.assign(group("open", w["discovery"], w["held"]), group("unresolved", w["third"]),
                 predecessor=w["next"], events=sorted([w["cut"], w["e3"], w["first"], w["e5"]]),
                 evidence=[w["e5"]])
    for chain in (None, CHAIN):
        with pytest.raises(Refused, match="epoch-stale"):
            belief.handle(ReadContext.open(cfg), proposition=w["prop"], chain=chain)
    stale = dict(record.handle(ReadContext.open(cfg), address=w["a2"])[0].pairs)
    assert stale["address"] == w["a2"] and "epoch-stale" in stale["standing unavailable"]
    publish_session_epoch(cfg)
    row = read(w, *NAMES)[w["a2"]]
    check(row, (NONE,))
    assert "flagged by " + w["next"] in row
    fresh = dict(record.handle(ReadContext.open(cfg), address=w["a2"])[0].pairs)
    assert f"spec: {fresh['spec']} | run: {fresh['run']}" in row
