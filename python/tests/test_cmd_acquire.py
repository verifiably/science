import hashlib

import pytest

from helpers.world import build_belief_world, open_rig
from science.acquisition.bounds import AcquisitionBounds
from science.acquisition.journal import Journal, locked_directory
from science.refusal import Refused

RAW = b'{"title":"local","locator":"instrument:test","resources":[{"name":"good","url":"https://example.org/g"},{"name":"later","url":"https://example.org/l"}]}'


def ready(config):
    j = Journal.create(config.operations_root, RAW, AcquisitionBounds(), protected=(config.write_root, config.store_root))
    with locked_directory(j.path, "set-busy"):
        digest = hashlib.sha256(b"data").hexdigest()
        (j.path / "objects" / digest).write_bytes(b"data")
        j.append("attempt-open", seq=1, started_at="start")
        j.append("attempt-close", seq=1, completed_at="end", outcome="fetched", digest="sha256:" + digest, size=4)
        j.append("expanded", seq=1)
    return j


def test_partial_seal_and_lost_receipt_recover_one_report(certified_work):
    cfg = build_belief_world(certified_work)
    j = ready(cfg)
    with open_rig(cfg, ("acquire-seal",)) as (dispatcher, ctx):
        with locked_directory(j.path, "set-busy"), pytest.raises(Refused, match="set-busy"):
            dispatcher.invoke("acquire-seal", {"set": j.path.name, "accept_partial": True})
        with pytest.raises(Refused, match="partial"):
            dispatcher.invoke("acquire-seal", {"set": j.path.name})
        assert Journal.open(cfg.operations_root, j.path.name).requests[1].state == "pending"
        dispatcher.invoke("acquire-seal", {"set": j.path.name, "accept_partial": True}, invocation_id="first-seal")
        closed = Journal.open(cfg.operations_root, j.path.name)
        assert closed.receipt["report"].startswith("act-report:")
        assert ctx.write_view().holds(closed.receipt["report"])
        assert not list((j.path / "objects").iterdir())
        journal = j.path / "journal.v1"
        rows = journal.read_bytes().splitlines(keepends=True)
        assert b'"event":"sealed"' in rows[-1]
        journal.write_bytes(b"".join(rows[:-1]))
        with pytest.raises(Refused, match="already sealed"):
            dispatcher.invoke("acquire-seal", {"set": j.path.name, "accept_partial": True})
        assert Journal.open(cfg.operations_root, j.path.name).receipt == closed.receipt
        assert len([node for node in ctx.write_view().iter_stored() if node.kind == "act-report"]) == 1


@pytest.mark.parametrize("tree_name", [None, "data", "provider/data"])
def test_import_preserves_original_journal_and_absent_attempt_fields(certified_work, tree_name):
    from beliefs.holdings.acquisition_log import AcquisitionLog, LogHeader, Recorded, RequestLine, render_acquisition_log
    from beliefs import stored
    cfg = build_belief_world(certified_work)
    inputs = certified_work / "external"
    members, journals = inputs / "files", inputs / "journals"
    members.mkdir(parents=True)
    journals.mkdir()
    original = b'{"file":"a"}\n'
    (journals / "original.jsonl").write_bytes(original)
    (members / "a").write_bytes(b"file")
    sha = lambda b: "sha256:" + hashlib.sha256(b).hexdigest()
    header = LogHeader("2" * 32, "imported", "recorded/v1", None, (("original.jsonl", sha(original)),))
    line = RequestLine(1, "https://example.org/a", None, None, (), "fetched", sha(b"file"), 4, "a", Recorded(0, 1, None))
    raw = render_acquisition_log(AcquisitionLog(header, (line,)))
    file = inputs / "log.jsonl"
    file.write_bytes(raw)
    args = dict(log=str(file), members=str(members), journals=str(journals), title="Imported", locator="instrument:original")
    if tree_name is not None:
        args["tree_name"] = tree_name
    with open_rig(cfg, ("acquire-import",)) as (dispatcher, ctx):
        (members / "extra").write_bytes(b"undeclared")
        with pytest.raises(Refused):
            dispatcher.invoke("acquire-import", args | {"title": "discarded"})
        assert not (cfg.operations_root / "acquisitions" / header.set).exists()
        (members / "extra").unlink()
        dispatcher.invoke("acquire-import", args)
        with pytest.raises(Refused, match="already sealed"):
            dispatcher.invoke("acquire-import", args)
        with pytest.raises(Refused, match="bound|collision|already declared"):
            dispatcher.invoke("acquire-import", args | {"title":"conflict"})
        from beliefs.identity import v1
        operation = cfg.operations_root / "acquisitions" / header.set
        receipt = v1.decode((operation / "receipt.json").read_bytes())
        declaration = stored.dataset_declaration(ctx.write_view().get(receipt["dataset"]))
        assert declaration.resources[0].name == (tree_name or "data")
        from dataclasses import replace
        second_header = replace(header, set="7" * 32)
        second_file = inputs / "second.jsonl"
        second_file.write_bytes(render_acquisition_log(AcquisitionLog(second_header, (line,))))
        second_args = args | {"log": str(second_file), "tree_name": "different"}
        with pytest.raises(Refused, match="already declared.*resource name"):
            dispatcher.invoke("acquire-import", second_args, invocation_id="different-name")
        assert not dispatcher._session.invocation_acts("different-name")
        assert not (cfg.operations_root / "acquisitions" / second_header.set).exists()
        dispatcher.invoke("acquire-import", second_args | {"tree_name": tree_name or "data"})
        (operation / "receipt.json").unlink()
        with pytest.raises(Refused, match="bound|collision|already declared"):
            dispatcher.invoke("acquire-import", args | {"tree_name": "different"})
        (members / "a").unlink()
        with pytest.raises(Refused, match="already sealed"):
            dispatcher.invoke("acquire-import", args)
        assert v1.decode((operation / "receipt.json").read_bytes()) == receipt
        reports = [stored.act_report_facet(n) for n in ctx.write_view().iter_stored() if n.kind == "act-report"]
        assert len(reports) == 2
        summary = next(e["outcome"] for report in reports for e in report["entries"]
                       if e["kind"] == "acquisition-set" and e["outcome"]["log"] == sha(raw))
        assert summary["log"] == sha(raw) and summary["fetched_by"] == "recorded/v1"
    assert (journals / "original.jsonl").read_bytes() == original


def test_bad_import_and_wrong_roots_are_structured_refusals(certified_work):
    cfg = build_belief_world(certified_work)
    log = certified_work / "bad"
    log.write_bytes(b'{}\n')
    with open_rig(cfg, ("acquire-import",)) as (dispatcher, _):
        with pytest.raises(Refused) as error:
            dispatcher.invoke("acquire-import", dict(log=str(log), members=str(certified_work),
                              journals=str(certified_work), title="t", locator="accession:x"), invocation_id="bad")
        assert error.value.refusal.code == "invalid-input" and not dispatcher._session.invocation_acts("bad")


def test_log_metadata_does_not_consume_member_budget(certified_work):
    from dataclasses import replace
    from beliefs.holdings.acquisition_log import AcquisitionLog, LogHeader, Recorded, RequestLine, render_acquisition_log
    cfg = replace(build_belief_world(certified_work), acquire=AcquisitionBounds(max_total_bytes=1))
    journal_dir = certified_work / "originals"
    source_dir = certified_work / "members"
    journal_dir.mkdir()
    source_dir.mkdir()
    journal_bytes = b"original journal line\n"
    (journal_dir / "original").write_bytes(journal_bytes)
    (source_dir / "a").write_bytes(b"a")
    sha = lambda data: "sha256:" + hashlib.sha256(data).hexdigest()
    header = LogHeader("3" * 32, "imported", "recorder", None, (("original", sha(journal_bytes)),))
    line = RequestLine(1, "https://example.org", None, None, (), "fetched", sha(b"a"), 1, "a", Recorded(0, 1, None))
    log = certified_work / "log.jsonl"
    log.write_bytes(render_acquisition_log(AcquisitionLog(header, (line,))))
    with open_rig(cfg, ("acquire-import",)) as (d, _):
        assert "act-report:" in d.invoke("acquire-import", dict(log=str(log), members=str(source_dir),
                    journals=str(journal_dir), title="one", locator="accession:a")).text


@pytest.mark.parametrize("unclosed", [False, True])
def test_seal_renewed_budget_digest_and_governed_counts(certified_work, unclosed):
    import json
    from beliefs import stored
    from beliefs.identity import v1
    from science.acquisition.operator import _status
    cfg = build_belief_world(certified_work)
    j = ready(cfg)
    with locked_directory(j.path, "set-busy"):
        for i in range(4):
            if i == 3:
                j.append("budget-renewed", seq=2)
            j.append("attempt-open", seq=2, started_at=f"start-{i}")
            j.append("attempt-close", seq=2, completed_at=f"end-{i}", outcome="failed", failure="timeout")
        if unclosed:
            j.append("attempt-open", seq=2, started_at="lost")
    assert _status(cfg.operations_root, j.path.name)["pending"] == 1
    with open_rig(cfg, ("acquire-seal",)) as (dispatcher, ctx):
        dispatcher.invoke("acquire-seal", {"set": j.path.name, "accept_partial": True})
        sealed = Journal.open(cfg.operations_root, j.path.name)
        report = stored.act_report_facet(ctx.write_view().get(sealed.receipt["report"]))
    summary = next(entry["outcome"] for entry in report["entries"] if entry["kind"] == "acquisition-set")
    assert (summary["fetched"], summary["failed"], summary["abandoned"]) == (1, 0, 1)
    attempts = [dict(started_at=f"start-{i}", completed_at=f"end-{i}", outcome="failed", failure="timeout") for i in range(4)]
    if unclosed:
        attempts.append(dict(started_at="lost", outcome="interrupted"))
    rows = [dict(format="science.acquisition-log.v1", set=j.path.name, origin="fetched",
                 fetched_by="science/acquire.v1 (beliefs transport)", plan=json.loads(RAW)),
            dict(seq=1, request=dict(method="GET", url="https://example.org/g"), result="fetched", member="good",
                 digest="sha256:" + hashlib.sha256(b"data").hexdigest(), size=4,
                 attempts=[dict(started_at="start", completed_at="end", outcome="fetched")]),
            dict(seq=2, request=dict(method="GET", url="https://example.org/l"), result="abandoned", attempts=attempts)]
    expected = b"".join(v1.encode(row) + b"\n" for row in rows)
    assert (j.path / "acquisition-log.jsonl").read_bytes() == expected
    assert summary["log"] == "sha256:" + hashlib.sha256(expected).hexdigest()


def test_identical_sets_get_separate_reports_with_shared_dataset(certified_work):
    cfg = build_belief_world(certified_work)
    sets = [ready(cfg), ready(cfg)]
    with open_rig(cfg, ("acquire-seal",)) as (dispatcher, _):
        for j in sets:
            dispatcher.invoke("acquire-seal", {"set": j.path.name, "accept_partial": True})
    receipts = [Journal.open(cfg.operations_root, j.path.name).receipt for j in sets]
    assert receipts[0]["report"] != receipts[1]["report"]
    assert receipts[0]["dataset"] == receipts[1]["dataset"]


@pytest.mark.parametrize("directory,name", [
    ("scratch", "retrieve-20261123T120000000000-1234"),
    ("objects", hashlib.sha256(b"uncommitted").hexdigest()),
])
def test_partial_seal_cleans_interrupted_download(certified_work, directory, name):
    cfg = build_belief_world(certified_work)
    journal = ready(cfg)
    journal.append("attempt-open", seq=2, started_at="interrupted")
    private = journal.path / directory
    orphan = private / name
    orphan.write_bytes(b"uncommitted")
    other = private / "operator-notes"
    other.write_bytes(b"keep")
    link = journal.path / "objects" / ("f" * 64)
    link.symlink_to(other)
    with open_rig(cfg, ("acquire-seal",)) as (dispatcher, _):
        args = {"set": journal.path.name, "accept_partial": True}
        dispatcher.invoke("acquire-seal", args)
        assert not orphan.exists()
        assert link.is_symlink() and other.read_bytes() == b"keep"
        orphan.write_bytes(b"cleanup interrupted")
        with pytest.raises(Refused, match="already sealed"):
            dispatcher.invoke("acquire-seal", args)
        assert not orphan.exists()


@pytest.mark.parametrize("allowance", ["below-log", "below-total", "exact"])
def test_import_evidence_admission(certified_work, allowance):
    from dataclasses import replace
    from beliefs.holdings.acquisition_log import AcquisitionLog, LogHeader, Recorded, RequestLine, render_acquisition_log

    originals = certified_work / "journals"
    members = certified_work / "members"
    originals.mkdir()
    members.mkdir()
    (members / "a").write_bytes(b"a")
    def sha(data):
        return "sha256:" + hashlib.sha256(data).hexdigest()
    sources = []
    for name in ("first", "second"):
        (originals / name).write_bytes(b"journal")
        sources.append((name, sha(b"journal")))
    header = LogHeader("4" * 32, "imported", "recorder", None, tuple(sources))
    line = RequestLine(1, "https://example.org", None, None, (), "fetched", sha(b"a"), 1, "a", Recorded(0, 1, None))
    raw = render_acquisition_log(AcquisitionLog(header, (line,)))
    log = certified_work / "log.jsonl"
    log.write_bytes(raw)
    limit = len(raw) + {"below-log": -1, "below-total": 13, "exact": 14}[allowance]
    cfg = replace(build_belief_world(certified_work), max_import_evidence_bytes=limit,
                  acquire=AcquisitionBounds(max_total_bytes=1))
    args = dict(log=str(log), members=str(members), journals=str(originals), title="one", locator="accession:a")
    with open_rig(cfg, ("acquire-import",)) as (dispatcher, _):
        if allowance == "exact":
            assert "act-report:" in dispatcher.invoke("acquire-import", args).text
        else:
            with pytest.raises(Refused, match="max_import_evidence_bytes"):
                dispatcher.invoke("acquire-import", args, invocation_id="over-limit")
            assert not dispatcher._session.invocation_acts("over-limit")
            assert not (cfg.operations_root / "acquisitions" / header.set).exists()


@pytest.mark.parametrize("name", ["", "/absolute", "../outside", "a/../b", "a//b", "a/", ".#~scratch", "a\\b", "cafe\u0301"])
def test_import_refuses_unsafe_tree_name_before_reading_files(certified_work, name):
    cfg = build_belief_world(certified_work)
    with open_rig(cfg, ("acquire-import",)) as (dispatcher, _):
        with pytest.raises(Refused) as error:
            dispatcher.invoke("acquire-import", dict(log="/missing", members="/missing", journals="/missing",
                title="test", locator="accession:test", tree_name=name), invocation_id="unsafe")
        assert error.value.refusal.code == "invalid-input"
        assert "store relative path" in error.value.refusal.message
        assert not dispatcher._session.invocation_acts("unsafe")
        assert not (cfg.operations_root / "acquisitions").exists()


def test_named_imports_stage_together(certified_work):
    from beliefs.boundary import _stage_inputs
    from beliefs.holdings.acquisition_log import AcquisitionLog, LogHeader, Recorded, RequestLine, render_acquisition_log
    from beliefs.identity import v1
    from science.execution import check_staged_collisions

    cfg = build_belief_world(certified_work)
    held = {}
    with open_rig(cfg, ("acquire-import",)) as (dispatcher, ctx):
        for number, name, content in ((5, "left", b"left bytes"), (6, "right", b"right bytes")):
            source = certified_work / name
            members, journals = source / "members", source / "journals"
            members.mkdir(parents=True)
            journals.mkdir()
            (members / "a").write_bytes(content)
            (journals / "original").write_bytes(b"journal")
            digest = lambda data: "sha256:" + hashlib.sha256(data).hexdigest()
            header = LogHeader(str(number) * 32, "imported", "recorder", None, (("original", digest(b"journal")),))
            line = RequestLine(1, "https://example.org/a", None, None, (), "fetched", digest(content),
                               len(content), "a", Recorded(0, 1, None))
            log = source / "log.jsonl"
            log.write_bytes(render_acquisition_log(AcquisitionLog(header, (line,))))
            dispatcher.invoke("acquire-import", dict(log=str(log), members=str(members), journals=str(journals),
                              title=name, locator="accession:" + name, tree_name=name))
            receipt = v1.decode((cfg.operations_root / "acquisitions" / header.set / "receipt.json").read_bytes())
            from science.config import ReadContext
            from science.acquisition.check import check_report
            assert check_report(ReadContext.open_detached(cfg), receipt["report"])["checked"] == "unavailable-import"
            held[receipt["dataset"]] = ctx.held_resources(receipt["dataset"])
        check_staged_collisions(held)
        scratch = certified_work / "staged"
        scratch.mkdir()
        _stage_inputs(tuple(held), held, scratch, staged_trees=[])
        assert (scratch / "inputs/left/a").read_bytes() == b"left bytes"
        assert (scratch / "inputs/right/a").read_bytes() == b"right bytes"


def test_check_uses_selected_seal_when_two_logs_bind_the_same_tree(certified_work):
    from science.config import ReadContext
    from science.acquisition.check import check_report
    from beliefs.tree import object_path

    cfg = build_belief_world(certified_work)
    reports = []
    with open_rig(cfg, ("acquire-seal",)) as (dispatcher, ctx):
        for _ in range(2):
            j = ready(cfg)
            dispatcher.invoke("acquire-seal", {"set": j.path.name, "accept_partial": True})
            receipt = Journal.open(cfg.operations_root, j.path.name).receipt
            reports.append(receipt["report"])
    first, second = (check_report(ReadContext.open_detached(cfg), ref) for ref in reports)
    assert first["tree"] == second["tree"] and first["log"] != second["log"]
    assert first["checked"] == second["checked"] == "recorded-seeds"
    member = cfg.store_root / object_path("sha256:" + hashlib.sha256(b"data").hexdigest())
    member.chmod(0o600)
    member.write_bytes(b"edit")
    with pytest.raises(Refused, match="member good"):
        check_report(ReadContext.open_detached(cfg), reports[0])
    from beliefs.holdings.seal import LOG_NAME
    log = cfg.store_root / first["log"].split(":")[1] / LOG_NAME
    log.chmod(0o600)
    log.write_bytes(log.read_bytes() + b" ")
    with pytest.raises(Refused, match="log digest"):
        check_report(ReadContext.open_detached(cfg), reports[0])


def test_check_verifies_expected_digest_in_sealed_evidence(certified_work, monkeypatch):
    from dataclasses import replace
    from science.acquisition.check import check_report
    from science.config import ReadContext
    cfg = build_belief_world(certified_work)
    j = ready(cfg)
    original = Journal.acquisition_log
    expectation = "sha256:" + hashlib.sha256(b"different").hexdigest()

    def inconsistent_log(journal):
        log = original(journal)
        first, second = log.lines
        plan = dict(log.header.plan)
        resource, later = plan["resources"]
        plan["resources"] = [dict(resource, expected=expectation), later]
        return replace(log, header=replace(log.header, plan=plan), lines=(replace(first, expected=expectation), second))

    monkeypatch.setattr(Journal, "acquisition_log", inconsistent_log)
    with open_rig(cfg, ("acquire-seal",)) as (dispatcher, _):
        dispatcher.invoke("acquire-seal", {"set": j.path.name, "accept_partial": True})
        receipt = Journal.open(cfg.operations_root, j.path.name).receipt
    with pytest.raises(Refused, match="expected digest"):
        check_report(ReadContext.open_detached(cfg), receipt["report"])


def test_a_set_fetched_in_pieces_checks_like_one_fetched_whole(certified_work, monkeypatch):
    """A drop, a range, an interrupt and a resume, then export, seal and check."""
    import os
    import signal
    import time

    from beliefs.holdings.transport import UrlSeam
    from helpers.framed_http import Connection, Origin
    from science.acquisition import retrieve
    from science.acquisition.check import check_report
    from science.acquisition.export import export_set
    from science.config import ReadContext

    cfg = build_belief_world(certified_work)
    kib = 1024
    body = b"".join(number.to_bytes(4, "big") for number in range(75 * kib))  # no two words alike
    bounds = AcquisitionBounds(min_interval_ms=0, backoff_ms=0)
    runs, run = [], retrieve._Run.retrieve
    monkeypatch.setattr(retrieve._Run, "retrieve", lambda self: (runs.append(self), run(self))[1])

    def fetch(journal, good, later):
        def connect(hop, timeout):
            return Connection({"/g": good, "/l": later}[hop.target])
        with locked_directory(journal.path, "set-busy"):
            retrieve.retrieve_set(journal, seam=UrlSeam(lambda host, port: ["1.1.1.1"], connect))

    def interrupted_after_one_read(headers):
        answer = origin(headers)
        read = answer.read

        def once(amount):
            chunk = read(amount)
            os.kill(os.getpid(), signal.SIGINT)
            limit = time.monotonic() + 10
            while not runs[-1].stop.is_set() and time.monotonic() < limit:
                time.sleep(0.001)
            return chunk

        answer.read = once
        return answer

    pieces, whole = (Journal.create(cfg.operations_root, RAW, bounds, protected=(cfg.write_root, cfg.store_root))
                     for _ in range(2))
    origin, contacts = Origin(body, [100 * kib]), iter([lambda headers: origin(headers), interrupted_after_one_read])
    with pytest.raises(KeyboardInterrupt):
        fetch(pieces, lambda headers: next(contacts)(headers), Origin(b"later"))
    pieces = Journal.open(cfg.operations_root, pieces.path.name, repair=True)
    assert pieces.requests[0].partial.size == 128 * kib
    fetch(pieces, origin, Origin(b"later"))
    assert origin.asked == [0, 64 * kib, 128 * kib]
    assert [attempt.outcome for attempt in pieces.requests[0].attempts] == ["failed", "interrupted", "fetched"]
    fetch(whole, Origin(body), Origin(b"later"))

    exported = export_set(cfg, pieces.path.name, certified_work / "copy", allow_missing=False)
    assert exported["complete"] and (certified_work / "copy" / "good").read_bytes() == body
    assert (certified_work / "copy" / "later").read_bytes() == b"later"

    with open_rig(cfg, ("acquire-seal",)) as (dispatcher, _):
        for journal in (pieces, whole):
            dispatcher.invoke("acquire-seal", {"set": journal.path.name})
    receipts = [Journal.open(cfg.operations_root, journal.path.name).receipt for journal in (pieces, whole)]
    assert receipts[0]["dataset"] == receipts[1]["dataset"]
    assert not list((pieces.path / "scratch").iterdir())
    with pytest.raises(Refused, match=f"sealed as {receipts[0]['dataset']}; use science export-dataset"):
        export_set(cfg, pieces.path.name, certified_work / "late", allow_missing=False)
    in_pieces, in_one = (check_report(ReadContext.open_detached(cfg), receipt["report"]) for receipt in receipts)
    assert in_pieces["log"] != in_one["log"]
    assert {**in_pieces, "log": None, "report": None} == {**in_one, "log": None, "report": None}
