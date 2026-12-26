"""The payloads in the command reference mint, and the exposure guide's walk runs as printed."""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import threading
from pathlib import Path

import pytest
from beliefs import stored
from beliefs.reservation import assignment_changes_of, assignment_head, observed_at_bounds
from helpers.reservation import COHORT, COMMANDS, assignment_facet, event_facet, group, write_payload
from helpers.research import research_rig
from helpers.world import build_fixture_world, build_fixture_world_with_contract, write_config_for
from science.config import ReadContext
from science.refusal import Refused
from science.reservation.payload import EXPOSURE_EVENT, RESERVATION_ASSIGNMENT, read_payload

ROOT = Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"
A, B = "a" * 64, "b" * 64
OPEN_START = {"start": "open", "end": "2026-01-01T00:00:00Z"}
MIDDLE = {"start": "2026-01-01T00:00:00Z", "end": "2026-02-01T00:00:00Z"}
MIDDLE_LONGER = {"start": "2026-01-01T00:00:00Z", "end": "open"}

# Every list field of each payload, with entries in the order the reference documents.
EVENT_LISTS = {
    "subjects": [f"dataset:{B}", f"source:{A}"],
    "units": [{"sort": COHORT, "term": "Z"}, {"sort": COHORT, "term": "a"}],  # code points: upper case first
    "propositions": [f"proposition:{A}", f"proposition:{B}"],
    "evidence": ["log:visit-2", f"run:{A}"],
}
ASSIGNMENT_LISTS = {
    "events": [f"exposure-event:{A}", f"exposure-event:{B}"],
    "groups": [group("a", "z", role="reserved"), group("b")],
    "evidence": [f"exposure-event:{A}", "log:visit-2"],
    "flagged": [f"assessment:{A}", f"assessment:{B}"],
    "participants": ["agent/a", "agent/b"],
    "prior_runs": ["log:visit-2", f"run:{A}"],
}
ORDERED = [
    *((EXPOSURE_EVENT, field, entries) for field, entries in EVENT_LISTS.items()),
    (EXPOSURE_EVENT, "units", [{"sort": "testing/arm", "term": "z"}, {"sort": COHORT, "term": "a"}]),
    (EXPOSURE_EVENT, "units", [OPEN_START, MIDDLE]),
    (EXPOSURE_EVENT, "units", [MIDDLE, MIDDLE_LONGER]),
    (EXPOSURE_EVENT, "units", [{"record": f"dataset:{B}"}, {"record": f"source:{A}"}]),
    *((RESERVATION_ASSIGNMENT, field, entries) for field, entries in ASSIGNMENT_LISTS.items()),
]


def _facet(form, field: str, entries: list) -> dict:
    if form is RESERVATION_ASSIGNMENT:
        return assignment_facet(**{field: entries})
    return event_facet(channel="read" if field == "subjects" else "knowledge", **{field: entries})


def _section(document: str, heading: str) -> str:
    text = (DOCS / document).read_text()
    level = heading.split(" ", 1)[0]
    body = text.split(f"\n{heading}\n", 1)[1]
    return re.split(rf"\n{level} ", body, maxsplit=1)[0]


def _blocks(section: str, language: str) -> list[str]:
    return re.findall(rf"^```{language}\n(.*?)^```$", section, re.MULTILINE | re.DOTALL)


def test_exposure_event_points_to_the_guarded_claim():
    commands = (DOCS / "commands.md").read_text()
    entry = commands.split("\n- `exposure-event` ", 1)[1].split("\n- ", 1)[0]
    assert "[`project-claim`](#claiming-world-records)" in entry
    assert "--expected-revision" in entry and "#guarding-a-revision" not in entry
    assert "--target" in _section("commands.md", "### Claiming world records")


@pytest.mark.parametrize("form,field,entries", ORDERED, ids=lambda value: value if isinstance(value, str) else "")
def test_a_payload_list_is_accepted_only_sorted_and_distinct(tmp_path, form, field, entries):
    def read(order: list):
        return read_payload(Path(write_payload(tmp_path, _facet(form, field, order))), form, actor="agent/a")

    read(entries)
    for refused in (entries[::-1], [entries[0], entries[0]]):
        with pytest.raises(Refused, match="must be sorted and distinct"):
            read(refused)


def test_a_groups_units_are_accepted_only_sorted_and_distinct(tmp_path):
    for terms in (("z", "a"), ("a", "a")):
        path = Path(write_payload(tmp_path, assignment_facet(groups=[group(*terms)])))
        with pytest.raises(Refused, match="must be sorted and distinct"):
            read_payload(path, RESERVATION_ASSIGNMENT, actor="agent/a")


def test_the_reference_and_prompts_state_the_list_order():
    section = _section("commands.md", "### Exposure and reservation payloads")
    (rule,) = (part for part in section.split("\n\n") if "must be sorted and distinct" in part)
    assert "code-point order" in rule and "ASCII upper case comes before lower case" in " ".join(rule.split())
    for field in {*EVENT_LISTS, *ASSIGNMENT_LISTS}:
        assert f"`{field}`" in rule
    for command, lists in (("exposure-event", EVENT_LISTS), ("reservation-assignment", ASSIGNMENT_LISTS)):
        prompt = (ROOT / "commands" / command / "prompt.md").read_text()
        (line,) = (line for line in prompt.splitlines() if "sorted and distinct" in line)
        for field in {*lists, "units"}:
            assert f"`{field}`" in line, (command, field)
    guide = _section("exposure-and-reservation.md", "## Recording what was seen and what is held back")
    assert "Addresses in a payload are sorted." not in guide
    assert "commands.md#exposure-and-reservation-payloads" in guide


def test_the_reference_payloads_mint_in_a_world_with_no_prerequisites(certified_work, tmp_path):
    event, assignment = (json.loads(block) for block in _blocks(
        _section("commands.md", "### Exposure and reservation payloads"), "json"))
    with research_rig(build_fixture_world(certified_work), COMMANDS) as (d, ctx):
        for command, document in (("exposure-event", event), ("reservation-assignment", assignment)):
            payload = write_payload(tmp_path, document["facet"], title=document["title"])
            assert json.loads(Path(payload).read_text()) == document
            assert f"[{command}] {command}:" in d.invoke(command, {"payload": payload}).text


def test_the_guides_walk_runs_as_printed(certified_work, short_tmp, tmp_path):
    from science.config import load_config
    from science.serve import serve

    (script,) = _blocks(_section("exposure-and-reservation.md", "## Recording what was seen and what is held back"), "sh")
    cfg = build_fixture_world_with_contract(certified_work)
    config = write_config_for(cfg, service_socket=short_tmp / "service.sock")
    loaded = load_config(config)
    tools, home, cwd = (tmp_path / name for name in ("bin", "home", "cwd"))
    for directory in (tools, home, cwd):
        directory.mkdir()
    shim = tools / "science"
    shim.write_text(f"#!/bin/sh\nexec {shlex.quote(sys.executable)} -m science.cli \"$@\"\n")
    shim.chmod(0o755)
    environment = {"PATH": f"{tools}:{os.environ['PATH']}", "HOME": str(home), "PYTHONDONTWRITEBYTECODE": "1",
                   "SCIENCE_CONFIG": str(config)}
    server = serve(loaded, loaded.service_socket)
    runner = threading.Thread(target=server.serve_forever)
    runner.start()
    try:
        walked = subprocess.run(["bash", "-euo", "pipefail", "-c", script], cwd=cwd, env=environment, text=True,
                                capture_output=True, timeout=120)
    finally:
        server.shutdown()
        runner.join()
        server.server_close()
    assert walked.returncode == 0, walked.stderr
    view = ReadContext.open(cfg).write_view()
    events = [n for n in view.iter_stored() if n.kind == "exposure-event"]
    head = assignment_head(view, "epochs")
    assert len(events) == 3 and head.predecessor is not None
    assert all(definitely_before(stored.exposure_event_value(view.get(ref)).observed_at, head.assigned_at)
               for ref in head.events)
    (change,) = assignment_changes_of(view, head.id)
    assert change.suspended and head.flagged == ()
    (unconsidered,) = {n.id for n in events} - set(head.events)
    # The walk ends with the statement's check, whose last block is the second look, in an epoch now open.
    assert walked.stdout.rstrip().splitlines()[-10:-7] == [f"{unconsidered}:", "  whose: program", "  falls: open"]
    assert sorted(path.name for path in (cwd / "reservation").iterdir()) == ["epochs.json", "epochs.md"]
    assert stored.exposure_event_value(view.get(unconsidered)).channel == "read"


def definitely_before(observed_at: str, instant: str) -> bool:
    """The look's latest possible second is strictly earlier: the claim a listing order cannot make."""
    return observed_at_bounds(observed_at)[1] < instant


def possibly_before(observed_at: str, instant: str) -> bool:
    return observed_at_bounds(observed_at)[0] < instant


@pytest.mark.parametrize("observed_at,definitely,possibly", [
    ("2026-11-06", False, True),
    ("2026-11-06T11:59:59Z", True, True),
    ("2026-11-06T12:00:00Z", False, False),
    ("2026-11-05", True, True),
    ("2026-11-07", False, False),
])
def test_a_day_look_against_a_same_day_noon_cutoff(observed_at, definitely, possibly):
    noon = "2026-11-06T12:00:00Z"
    assert (definitely_before(observed_at, noon), possibly_before(observed_at, noon)) == (definitely, possibly)
    assert sorted(["2026-11-06", noon])[0] == "2026-11-06"  # the listing order, which proves neither


def test_worked_read_explains_both_standings():
    guide = (DOCS / "exposure-and-reservation.md").read_text()
    assert "reads neither" not in guide and "neither is an input to `belief`" not in guide
    assert "science belief --proposition" in guide and "--chain worked-case" in guide
    for label in ("after recorded exposure", "order not established", "overlap not established",
                  "no exposure recorded before", "flagged by"):
        assert label in guide
