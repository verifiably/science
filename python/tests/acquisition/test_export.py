"""Per-file rows and the export of verified files from a set no world has accepted."""
import hashlib
import json
import shutil
from pathlib import Path

import pytest

from beliefs.holdings.acquisition_log import render_acquisition_log
from beliefs.identity import v1
from science import local_export
from science.acquisition.bounds import AcquisitionBounds
from science.acquisition.export import export_set
from science.acquisition.journal import Journal, locked_directory
from science.acquisition.operator import _status
from science.cli import main
from science.config import load_config
from science.refusal import Refused
from test_config import write_config
from test_traversal import CHILD, fetched as fetched_listing

FIXTURE = Path(__file__).parents[1] / "fixtures" / "acquisition" / "before-partials"
BODIES = {"a": b"alpha", "deep/b": b"beta"}


def sha(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


@pytest.fixture
def config(certified_work):
    return load_config(write_config(certified_work))


def create(config, *names, bounds=AcquisitionBounds()):
    plan = {"title": "t", "locator": "accession:x",
            "resources": [{"name": name, "url": f"https://x.org/{name}"} for name in names]}
    operations, protected = config.acquisition_roots()
    return Journal.create(operations, json.dumps(plan).encode(), bounds, protected=protected)


def fetch(journal, seq, data):
    (journal.path / "objects" / sha(data)[7:]).write_bytes(data)
    journal.append("attempt-open", seq=seq, started_at="start")
    journal.append("attempt-close", seq=seq, completed_at=f"end-{seq}", outcome="fetched", digest=sha(data),
                   size=len(data), status=200)
    journal.append("expanded", seq=seq)


def fail(journal, seq, times=1, **close):
    for _ in range(times):
        journal.append("attempt-open", seq=seq, started_at="start")
        journal.append("attempt-close", seq=seq, completed_at="end", **{"outcome": "failed", **close})


def complete(config):
    journal = create(config, *BODIES)
    for seq, data in enumerate(BODIES.values(), 1):
        fetch(journal, seq, data)
    return journal


def incomplete(config):
    journal = create(config, "a", "gone", "reset", "later")
    fetch(journal, 1, b"alpha")
    fail(journal, 2, 3, failure="status", status=404)
    fail(journal, 3, 3, failure="connection")
    return journal


def tree(root):
    return {path.relative_to(root).as_posix(): (path.read_bytes(), path.stat().st_ino, path.stat().st_mtime_ns)
            for path in root.rglob("*") if path.is_file()}


def refused(config, journal, destination, code="invalid-input", **options):
    parent = destination.parent
    before = sorted(entry.name for entry in parent.iterdir())
    with pytest.raises(Refused) as caught:
        export_set(config, journal.path.name, destination, **{"allow_missing": False, **options})
    assert caught.value.refusal.code == code, caught.value.refusal
    assert sorted(entry.name for entry in parent.iterdir()) == before
    return caught.value.refusal


def test_a_complete_set_exports_every_member_and_changes_nothing(config, tmp_path, certified_work):
    journal = complete(config)
    before = tree(certified_work)
    destination = tmp_path / "out"
    report = export_set(config, journal.path.name, destination, allow_missing=False)
    assert {name: (destination / name).read_bytes() for name in BODIES} == BODIES
    assert len([path for path in destination.rglob("*") if path.is_file()]) == 2
    assert report.keys() == {"set", "destination", "complete", "files", "missing"}
    assert (report["set"], report["destination"], report["complete"], report["missing"]) == (
        journal.path.name, str(destination), True, [])
    assert report["files"][1] == {"seq": 2, "member": "deep/b", "url": "https://x.org/deep/b", "state": "fetched",
                                  "attempts": 1, "size": 4, "digest": sha(b"beta"), "completed_at": "end-2"}
    export_set(config, journal.path.name, tmp_path / "again", allow_missing=False)
    assert tree(certified_work) == before


def test_an_incomplete_set_needs_the_flag_and_lists_the_rest(config, tmp_path):
    journal = incomplete(config)
    refusal = refused(config, journal, tmp_path / "out")
    assert "status" in refusal.message and "--files" in refusal.message and "--allow-missing" in refusal.message
    assert refusal.data["fetched"] == 1 and refusal.data["failed"] == 2 and refusal.data["pending"] == 1
    report = export_set(config, journal.path.name, tmp_path / "out", allow_missing=True)
    assert not report["complete"] and [row["member"] for row in report["files"]] == ["a"]
    assert [row["member"] for row in report["missing"]] == ["gone", "reset", "later"]
    assert (tmp_path / "out" / "a").read_bytes() == b"alpha"


def test_an_unexpanded_response_makes_a_traversal_incomplete(config, tmp_path):
    operations, _ = config.acquisition_roots()
    operations.mkdir(exist_ok=True)
    journal = fetched_listing(operations)
    refusal = refused(config, journal, tmp_path / "out")
    assert refusal.data["unexpanded"] == 1 and "1 " in refusal.message and "expan" in refusal.message
    report = export_set(config, journal.path.name, tmp_path / "out", allow_missing=True)
    assert (report["complete"], report["unexpanded"], report["missing"]) == (False, 1, [])
    journal.append("planned", seq=2, parent=1, **CHILD)
    journal.append("expanded", seq=1)
    fetch(journal, 2, b"data")
    assert export_set(config, journal.path.name, tmp_path / "all", allow_missing=False)["unexpanded"] == 0


def test_a_set_with_no_fetched_file_refuses_with_the_flag(config, tmp_path):
    refusal = refused(config, create(config, "a"), tmp_path / "out", allow_missing=True)
    assert refusal.message == "the set has no fetched file to export"


def test_a_set_in_use_refuses_and_another_set_does_not_block_it(config, tmp_path):
    journal, other = complete(config), complete(config)
    with locked_directory(journal.path, "set-busy"):
        refused(config, journal, tmp_path / "out", code="set-busy")
        with locked_directory(journal.path.parent, "retrieval-busy"):
            export_set(config, other.path.name, tmp_path / "other", allow_missing=False)


def test_sets_whose_acceptance_began_and_imported_sets_refuse(config, tmp_path):
    begun = incomplete(config)
    begun.append("partial")
    refused(config, begun, tmp_path / "out", allow_missing=True)
    imported = config.operations_root / "acquisitions" / ("9" * 32)
    imported.mkdir()
    (imported / "import.json").write_bytes(b"{}")
    refused(config, type("Set", (), {"path": imported}), tmp_path / "out")


def test_an_unusable_destination_refuses(config, tmp_path, certified_work):
    journal = complete(config)
    (tmp_path / "out").mkdir()
    assert refused(config, journal, tmp_path / "out").data["reason"] == "destination-exists"
    refused(config, journal, config.operations_root / "out")


def test_a_corrupt_object_refuses_and_leaves_nothing(config, tmp_path):
    journal = complete(config)
    (journal.path / "objects" / sha(b"beta")[7:]).write_bytes(b"zeta")
    assert refused(config, journal, tmp_path / "out", code="read-unavailable").data["reason"] == "digest-mismatch"


def test_a_failure_after_the_rename_reports_an_unknown_outcome(config, tmp_path, monkeypatch):
    check = local_export._require_current_parent

    def fail_once_installed(destination, parent_fd, *, installed):
        if installed:
            raise OSError("finishing failed")
        check(destination, parent_fd, installed=installed)

    monkeypatch.setattr(local_export, "_require_current_parent", fail_once_installed)
    with pytest.raises(Refused) as caught:
        export_set(config, complete(config).path.name, tmp_path / "out", allow_missing=False)
    assert caught.value.refusal.code == "outcome-unknown"


def test_an_exported_set_still_seals_and_then_refuses_export(certified_work, tmp_path):
    from helpers.world import build_belief_world, open_rig
    config = build_belief_world(certified_work)
    journal = complete(config)
    world = tree(certified_work)
    export_set(config, journal.path.name, tmp_path / "out", allow_missing=False)
    assert tree(certified_work) == world
    with open_rig(config, ("acquire-seal",)) as (dispatcher, _):
        dispatcher.invoke("acquire-seal", {"set": journal.path.name})
    assert Journal.open(config.operations_root, journal.path.name).receipt
    assert "export-dataset" in refused(config, journal, tmp_path / "sealed").message


def test_status_files_names_each_request(config):
    journal = create(config, "a", "gone", "reset", "refused", "later", "active")
    fetch(journal, 1, b"alpha")
    fail(journal, 2, 3, failure="status", status=404)
    fail(journal, 3, 3, failure="connection")
    fail(journal, 4, failure="redirect-refused", redirect_refusal="scheme")
    fail(journal, 5, failure="status", status=503)
    counts = _status(config.operations_root, journal.path.name)
    assert "files" not in counts
    with journal.retrieving():
        journal.append("attempt-open", seq=6, started_at="now")
        listed = _status(config.operations_root, journal.path.name, files=True)
    rows = listed.pop("files")
    assert listed == counts | {"active": 1, "pending": 1}
    assert [row["seq"] for row in rows] == [1, 2, 3, 4, 5, 6]
    told = {row["member"]: {key: value for key, value in row.items() if key not in ("seq", "member", "url")}
            for row in rows}
    assert told == {
        "a": {"state": "fetched", "attempts": 1, "size": 5, "digest": sha(b"alpha"), "completed_at": "end-1"},
        "gone": {"state": "failed", "attempts": 3, "failure": "status", "status": 404, "stopped": "attempts"},
        "reset": {"state": "failed", "attempts": 3, "failure": "connection", "stopped": "attempts"},
        "refused": {"state": "failed", "attempts": 1, "failure": "redirect-refused", "stopped": "refused"},
        "later": {"state": "pending", "attempts": 1, "failure": "status", "status": 503},
        "active": {"state": "active", "attempts": 1},
    }


def test_status_files_reports_saved_bytes_stops_and_unexpired_waits(config, monkeypatch):
    from datetime import UTC, datetime, timedelta
    from test_journal import partial
    journal = create(config, "refused", "slow", "cut")
    long_past, ahead = (datetime.now(UTC) + timedelta(hours=hours) for hours in (-1, 5))
    fail(journal, 1, failure="status", status=403, stop="refused")
    fail(journal, 2, failure="status", status=503, stop="retry-time", partial=partial(9),
         wait={"host": "x.org", "until": ahead.isoformat()})
    fail(journal, 3, failure="status", status=503, wait={"host": "past.org", "until": long_past.isoformat()})
    journal.append("attempt-open", seq=3, started_at="start")
    journal.append("attempt-close", seq=3, outcome="interrupted", partial=partial(7))
    listed = _status(config.operations_root, journal.path.name, files=True)
    assert listed["waiting"] == {"x.org": ahead.isoformat()}
    assert [(row["state"], row.get("stopped"), row.get("saved_bytes"), row["attempts"]) for row in listed["files"]] == [
        ("failed", "refused", None, 1), ("failed", "retry-time", 9, 1), ("pending", None, 7, 2)]
    assert listed["files"][2]["status"] == 503  # the last attempt that failed, not the interrupted one
    assert "waiting" not in _status(config.operations_root, journal.path.name)
    quiet = create(config, "a")
    assert "waiting" not in _status(config.operations_root, quiet.path.name, files=True)


def test_status_files_refuses_an_imported_set(config):
    imported = config.operations_root / "acquisitions" / ("9" * 32)
    imported.mkdir(parents=True)
    (imported / "import.json").write_bytes(v1.encode({"fetched": 1, "failed": 0, "abandoned": 0, "bytes": 1}))
    assert _status(config.operations_root, imported.name)["fetched"] == 1
    with pytest.raises(Refused, match="imported"):
        _status(config.operations_root, imported.name, files=True)


def test_the_command_prints_the_report_and_its_refusals(config, tmp_path, certified_work, capsys):
    journal = incomplete(config)
    arguments = ["acquire", "export", "--config", str(certified_work / "science.toml"), "--set", journal.path.name,
                 "--to", str(tmp_path / "out")]
    assert main(arguments) == 3
    assert json.loads(capsys.readouterr().err)["refusal"]["code"] == "invalid-input"
    assert main([*arguments, "--allow-missing"]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["destination"] == str(tmp_path / "out") and len(printed["missing"]) == 3
    assert main(["acquire", "status", "--config", str(certified_work / "science.toml"), "--set", journal.path.name,
                 "--files"]) == 0
    assert json.loads(capsys.readouterr().out)["files"] == printed["files"] + printed["missing"]


def before_partials(work):
    """The set the version before saved partials wrote, as it would stand on this host."""
    path = work / "acquisitions" / json.loads((FIXTURE / "journal.v1").read_bytes().splitlines()[0])["set"]
    shutil.copytree(FIXTURE, path, ignore=shutil.ignore_patterns("producer.txt", "fold.json", "log.jsonl"))
    (path / "scratch").mkdir()
    (path / "active").write_bytes(b"")
    return path.name


def test_a_set_from_before_the_new_settings_opens_with_their_defaults(certified_work):
    journal = Journal.open(certified_work, before_partials(certified_work))
    assert (journal.bounds.max_retry_seconds, journal.bounds.timeout_seconds) == (1800, 60)
    rows = _status(certified_work, journal.path.name, files=True)["files"]
    assert [(row["state"], row.get("stopped")) for row in rows] == [
        ("fetched", None), ("failed", "attempts"), ("failed", "refused"), ("pending", None)]


def test_a_journal_from_before_folds_unchanged(certified_work):
    token = before_partials(certified_work)
    row_bytes = (certified_work / "acquisitions" / token / "journal.v1").read_bytes()
    journal = Journal.open(certified_work, token, repair=True)
    fold = [{"member": r.seed.name, "state": r.state, "failures": r.failures, "size": r.size, "digest": r.digest,
             "expanded": r.expanded, "opened": r.opened,
             "attempts": [[a.started_at, a.completed_at, a.outcome, a.status, a.failure] for a in r.history()]}
            for r in journal.requests]
    assert fold == json.loads((FIXTURE / "fold.json").read_bytes())
    assert (journal.path / "journal.v1").read_bytes() == row_bytes and journal.waits == {}
    journal.append("partial")
    journal.append("abandoned", seq=4)
    assert render_acquisition_log(journal.acquisition_log()) == (FIXTURE / "log.jsonl").read_bytes()


def test_a_stop_signal_during_the_copy_leaves_no_staging_directory(config, tmp_path, certified_work, monkeypatch):
    import os
    import signal
    journal = complete(config)
    copy = local_export._copy_target

    def copy_then_stop(target, name, expected):
        copy(target, name, expected)
        os.kill(os.getpid(), signal.SIGTERM)

    monkeypatch.setattr(local_export, "_copy_target", copy_then_stop)
    before = signal.signal(signal.SIGTERM, lambda *_: pytest.fail("the command left SIGTERM to its caller"))
    try:
        with pytest.raises(SystemExit) as caught:
            main(["acquire", "export", "--config", str(certified_work / "science.toml"), "--set", journal.path.name,
                  "--to", str(tmp_path / "out")])
    finally:
        signal.signal(signal.SIGTERM, before)
    assert caught.value.code == 128 + signal.SIGTERM and not list(tmp_path.iterdir())
