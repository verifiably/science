"""Record units through science: minting with a cited source on a read mount, the fresh-write currency rule,
succession, placement and the statement across a source correction, and retention. This module is the
host qualification of docs/development.md, "Record units": it writes and reads back disposable fixtures only."""
from __future__ import annotations

import json
import re

import pytest
from beliefs import stored
from beliefs.reservation import GroupChange, RecordUnit, assignment_changes_of
from beliefs.source import source_address
from helpers.reservation import (
    COMMANDS, assignment_facet, assignment_node, event_facet, event_node, hold_record, no_writer_act, write_payload,
)
from helpers.research import correct_source, raw_write_node, research_rig
from helpers.snapshot import snapshot
from helpers.world import build_shared_world_with_evidence, mount_config
from science.commands.reservation_statement import write
from science.config import ReadContext
from science.dispatch import Dispatcher
from science.loader import production_tree, resolve_handlers
from science.refusal import Refused
from science.reservation import LiveRecords
from science.retention import dependency_closure
from test_retention import holder

CHAIN = "expression-variability-cohorts"


@pytest.fixture
def shared(certified_worker_work):
    snap = snapshot(certified_worker_work, "shared-with-evidence", build_shared_world_with_evidence)
    snap.restore()
    return snap.value[0]


def _doi(n: int) -> str:
    return f"10.1000/cohort-{n}"


def _address(n: int) -> str:
    return source_address({"doi": _doi(n)})


def _reordering() -> tuple[int, int, int]:
    """Three DOI numbers whose addresses order as `kept < old` and `new < kept`: a group holding `old` and
    `kept` lists `kept` first, and the same group respelled to `new` lists `new` first."""
    for n in range(1000):
        old, kept, new = 3 * n, 3 * n + 1, 3 * n + 2
        if _address(kept) < _address(old) and _address(new) < _address(kept):
            return old, kept, new
    raise AssertionError("no reordering triple among the candidates")


def _group(role: str, *refs: str, label: str | None = None) -> dict:
    return {"units": [{"record": ref} for ref in sorted(refs)], "role": role, **({"label": label} if label else {})}


def _groups(*groups: dict) -> list[dict]:
    return sorted(groups, key=lambda group: group["units"][0]["record"])


def _minted(text: str, kind: str) -> str:
    return re.search(kind + r":[0-9a-f]{64}", text)[0]


def _invoke(d, directory, kind: str, facet: dict, name: str) -> str:
    return _minted(d.invoke(kind, {"payload": write_payload(directory, facet, name=f"{name}.json")}).text, kind)


def _source(cfg, n: int) -> str:
    return hold_record(cfg.write_root, cfg.profile, stored.source_node(title=f"cohort {n}", identifiers={"doi": _doi(n)})).id


def _hold(cfg, node) -> str:
    return hold_record(cfg.write_root, cfg.profile, node).id


def _event(cfg, *refs: str, **changes) -> str:
    return _hold(cfg, event_node(event_facet(units=[{"record": ref} for ref in refs], **changes), actor="fixture"))


def _assignment(cfg, *groups: dict, **changes) -> str:
    return _hold(cfg, assignment_node(assignment_facet(chain=changes.pop("chain", CHAIN), groups=_groups(*groups),
                                                       **changes), actor="fixture"))


# --- minting and the currency rule -------------------------------------------------


def test_both_kinds_mint_record_units_naming_a_source_a_read_mount_holds(shared, tmp_path):
    mounted = mount_config(shared)
    source = hold_record(mounted.write_root, mounted.profile,
                         stored.source_node(title="GTEx v8", identifiers={"doi": _doi(1)})).id
    with research_rig(shared, COMMANDS) as (d, ctx):
        assert ctx.write_view().resolve(source) is None
        event = _invoke(d, tmp_path, "exposure-event", event_facet(units=[{"record": source}]), "event")
        root = _invoke(d, tmp_path, "reservation-assignment", assignment_facet(
            chain=CHAIN, events=[event], groups=[_group("reserved", source)]), "root")
        view = ctx.write_view()
        assert stored.exposure_event_value(view.get(event)).units == (RecordUnit(source),)
        assert stored.reservation_assignment_value(view.get(root)).groups[0].units == (RecordUnit(source),)
        assert source not in {relation.target for ref in (event, root) for relation in view.get(ref).relations}


@pytest.mark.parametrize("kind", ["exposure-event", "reservation-assignment"])
def test_preflight_refuses_a_superseded_spelling_and_names_the_live_address(shared, tmp_path, kind):
    old = _source(shared, 1)
    new = correct_source(shared, old, doi=_doi(2)).id
    facet = (event_facet(units=[{"record": old}]) if kind == "exposure-event"
             else assignment_facet(chain=CHAIN, groups=[_group("reserved", old)]))
    with research_rig(shared, COMMANDS) as (d, _), no_writer_act(), pytest.raises(Refused) as caught:
        d.invoke(kind, {"payload": write_payload(tmp_path, facet)})
    refusal = caught.value.refusal
    assert refusal.data["check"] == ("exposure" if kind == "exposure-event" else "assignment") + "-ref-unresolved"
    assert f"superseded address of {new!r}" in refusal.message
    assert refusal.data["live"] == {old: new}


# --- succession across a correction ----------------------------------------------


def test_the_command_admits_an_ordinary_successor_and_one_respelling_a_reserved_cohort(shared, tmp_path):
    """The second successor's reserved group holds two sources; the correction moves which one is first."""
    old_n, kept_n, new_n = _reordering()
    old, kept, other = (_source(shared, n) for n in (old_n, kept_n, 9999))
    cohort = _group("reserved", old, kept, label="cohort")
    with research_rig(shared, COMMANDS) as (d, ctx):
        first = _invoke(d, tmp_path, "exposure-event", event_facet(units=[{"record": kept}]), "first")
        root = _invoke(d, tmp_path, "reservation-assignment", assignment_facet(
            chain=CHAIN, groups=_groups(cohort, _group("open", other, label="other"))), "root")
        ordinary = _invoke(d, tmp_path, "reservation-assignment", assignment_facet(
            chain=CHAIN, events=[first], predecessor=root, groups=_groups(cohort, _group("open", other, label="other")),
            assigned_at="2026-11-06T14:00:00Z"), "ordinary")
    new = correct_source(shared, old, doi=_doi(new_n)).id
    assert new == _address(new_n) and new < kept < old
    with research_rig(shared, COMMANDS) as (d, ctx):
        second = _invoke(d, tmp_path, "exposure-event", event_facet(
            units=[{"record": other}], observed_at="2026-11-06T15:00:00Z"), "second")
        respelled = _invoke(d, tmp_path, "reservation-assignment", assignment_facet(
            chain=CHAIN, events=sorted([first, second]), predecessor=ordinary, evidence=[second],
            groups=_groups(_group("reserved", new, kept, label="cohort"), _group("withheld", other, label="other")),
            assigned_at="2026-11-06T16:00:00Z"), "respelled")
        records = LiveRecords.capture(ctx, "reservation-assignment")
        assert assignment_changes_of(records, respelled, canonical=records.live_address) == (
            GroupChange(RecordUnit(other), "changed", "open", False),)


def test_the_statement_lists_a_respelling_as_groups_and_derives_no_change(shared, tmp_path):
    old_n, kept_n, new_n = _reordering()
    old, kept = (_source(shared, n) for n in (old_n, kept_n))
    cohort = _group("reserved", old, kept, label="cohort")
    root = _assignment(shared, cohort)
    new = correct_source(shared, old, doi=_doi(new_n)).id
    respelled = _group("reserved", new, kept, label="cohort")
    head = _assignment(shared, respelled, predecessor=root, assigned_at="2026-11-06T14:00:00Z")
    out = tmp_path / "reservation"
    write(ReadContext.open(shared), chain=CHAIN, directory=out)
    content = json.loads((out / f"{CHAIN}.json").read_bytes())
    assert [entry["address"] for entry in content["history"]] == [root, head]
    entry = content["history"][1]
    assert (entry["changes"], entry["groups_removed"], entry["groups_added"]) == ([], [cohort], [respelled])
    page = (out / f"{CHAIN}.md").read_text()
    assert f"record `{new}`" in page and f"record `{old}`" in page


def test_a_root_naming_a_record_no_corpus_holds_refuses_the_statement(shared, tmp_path):
    missing = "source:" + "0" * 64
    raw_write_node(shared.write_root, assignment_node(
        assignment_facet(chain=CHAIN, groups=[_group("reserved", missing)]), actor="fixture"))
    with pytest.raises(Refused) as caught:
        write(ReadContext.open(shared), chain=CHAIN, directory=tmp_path / "reservation")
    assert caught.value.refusal.code == "kernel-refused" and caught.value.refusal.data == {"kind": "RefError"}
    assert not (tmp_path / "reservation").exists()


# --- placement -------------------------------------------------------------------


def _falls(cfg, out, chain: str) -> dict[str, str]:
    """Each unconsidered event and where the head places it, from the production `--check`."""
    write(ReadContext.open(cfg), chain=chain, directory=out)
    decls = tuple(decl for decl in production_tree() if decl.name == "reservation-statement")
    text = Dispatcher(decls, resolve_handlers(decls), ReadContext.open(cfg)).invoke(
        "reservation-statement", {"chain": chain, "check": str(out)}).text
    return dict(re.findall(r"^(exposure-event:[0-9a-f]{64}):\n  whose: \S+\n  falls: (.+)$", text, re.MULTILINE))


def test_the_gate_places_an_event_across_a_correction_in_both_directions(shared, tmp_path):
    corrected, held, stranger = (_source(shared, n) for n in (1, 2, 3))
    _assignment(shared, _group("reserved", corrected), chain="written-before")
    before = _event(shared, corrected, observed_at="2026-11-06T10:00:00Z")
    live = correct_source(shared, corrected, doi=_doi(4)).id
    _assignment(shared, _group("reserved", live), _group("open", held), chain="written-after")
    after = _event(shared, live, observed_at="2026-11-06T11:00:00Z")
    unmatched = _event(shared, stranger, observed_at="2026-11-06T12:00:00Z")
    assert _falls(shared, tmp_path / "after", "written-after") == {
        before: "reserved", after: "reserved", unmatched: "outside"}
    assert _falls(shared, tmp_path / "before", "written-before") == {
        before: "reserved", after: "reserved", unmatched: "outside"}


# --- retention -------------------------------------------------------------------


@pytest.mark.parametrize("kind", ["exposure-event", "reservation-assignment"])
def test_retention_reaches_a_source_named_only_by_a_record_unit(certified_work, kind):
    source = stored.source_node(title="cohort", identifiers={"doi": _doi(1)})
    units = [{"record": source.id}]
    node = (event_node(event_facet(units=units), actor="fixture") if kind == "exposure-event" else
            assignment_node(assignment_facet(groups=[_group("reserved", source.id)]), actor="fixture"))
    assert source.id not in {relation.target for relation in node.relations}
    write = holder(certified_work / "write", node)
    other = holder(certified_work / "other", source)
    assert dependency_closure(write, (other,), observations={}).addresses == frozenset({node.id, source.id})
