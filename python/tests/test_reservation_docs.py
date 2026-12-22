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
from helpers.reservation import COMMANDS, write_payload
from helpers.research import research_rig
from helpers.world import build_fixture_world, build_fixture_world_with_contract, write_config_for
from science.config import ReadContext

DOCS = Path(__file__).resolve().parents[2] / "docs"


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
