import hashlib

import pytest

from beliefs.holdings.acquisition_log import log_summary, render_acquisition_log
from science.acquisition.bounds import AcquisitionBounds
from science.acquisition.journal import Journal, locked_directory
from science.refusal import Refused

RAW = b'{"title":"test","locator":"instrument:fixture","resources":[{"name":"ok","url":"https://host/a"},{"name":"b","url":"https://host/b"}]}'
DIGEST = "sha256:" + hashlib.sha256(b"hello").hexdigest()


def create(work):
    return Journal.create(work, RAW, AcquisitionBounds(), protected=())


def failure(j):
    j.append("attempt-open", seq=2, started_at="start")
    j.append("attempt-close", seq=2, completed_at="end", outcome="failed", failure="timeout")


@pytest.mark.parametrize("cut_open", [True, False])
def test_renewed_budget_and_exact_partial_history(certified_work, cut_open):
    j = create(certified_work)
    with locked_directory(j.path, "set-busy"):
        j.append("attempt-open", seq=1, started_at="start")
        j.append("attempt-close", seq=1, completed_at="end", outcome="fetched", digest=DIGEST, size=5)
        for _ in range(3):
            failure(j)
        assert j.requests[1].state == "failed"
        j.append("budget-renewed", seq=2)
        assert Journal.open(certified_work, j.path.name).requests[1].state == "pending"
        with pytest.raises(Refused):
            j.append("budget-renewed", seq=2)
        failure(j)
        if cut_open:
            j.append("attempt-open", seq=2, started_at="last")
    for _ in range(2):
        j = Journal.open(certified_work, j.path.name)
        assert j.requests[1].state == "pending"
    with locked_directory(j.path, "set-busy"):
        j.append("partial")
        j.append("abandoned", seq=2)
    log = j.acquisition_log()
    assert [a.outcome for a in log.lines[1].attempts] == ["failed"] * 4 + (["interrupted"] if cut_open else [])
    summary = log_summary(log)
    assert (summary.fetched, summary.abandoned, summary.failed) == (1, 1, 0)
    assert summary.log == "sha256:" + hashlib.sha256(render_acquisition_log(log)).hexdigest()


def test_torn_tail_and_committed_corruption(certified_work):
    j = create(certified_work)
    journal = j.path / "journal.v1"
    before = journal.read_bytes()
    with journal.open("ab") as handle:
        handle.write(b'{"event"')
    assert Journal.open(certified_work, j.path.name).requests[0].state == "pending"
    assert journal.read_bytes() != before
    with locked_directory(j.path, "set-busy"):
        Journal.open(certified_work, j.path.name, repair=True)
    assert journal.read_bytes() == before
    with journal.open("ab") as handle:
        handle.write(b'bad\n')
    with pytest.raises(Refused, match="line 4"):
        Journal.open(certified_work, j.path.name)


def test_busy_lock_and_tampered_inputs(certified_work):
    j = create(certified_work)
    with locked_directory(j.path, "set-busy"), pytest.raises(Refused, match="set-busy"):
        with locked_directory(j.path, "set-busy"):
            pass
    (j.path / "plan.json").write_bytes(RAW.replace(b'"test"', b'"changed"'))
    with pytest.raises(Refused, match="digest"):
        Journal.open(certified_work, j.path.name)


def test_invalid_set_and_overlap_refused_before_creation(certified_work):
    with pytest.raises(Refused, match="token"):
        Journal.open(certified_work, "../escape")
    with pytest.raises(Refused, match="overlap"):
        Journal.create(certified_work / "store" / "ops", RAW, AcquisitionBounds(), protected=(certified_work / "store",))
    assert not (certified_work / "store").exists()


def test_an_unmatched_open_during_seal_is_pending(certified_work):
    from science.acquisition.operator import _status
    j = create(certified_work)
    with locked_directory(j.path, "set-busy"):
        j.append("attempt-open", seq=1, started_at="lost")
    with locked_directory(j.path, "set-busy"):
        status = _status(certified_work, j.path.name)
        assert status["active"] == 0 and status["pending"] == 2


def test_redirected_config_root_refuses_before_creating_set(certified_work, monkeypatch):
    from science.acquisition.operator import operate
    monkeypatch.setattr("science.acquisition.operator.retrieve_set", lambda *_: pytest.fail("entered retrieval"))
    from argparse import Namespace
    from test_config import write_config
    true_root = certified_work / "other"
    true_root.mkdir()
    alias = certified_work / "alias"
    alias.symlink_to(true_root)
    config = write_config(certified_work, operations_root=alias)
    plan = certified_work / "plan"
    plan.write_bytes(RAW)
    args = Namespace(command="acquire-start", config=config, plan=plan,
                     **dict.fromkeys(AcquisitionBounds.__dataclass_fields__))
    with pytest.raises(Refused, match="redirect"):
        operate(args)
    assert not (true_root / "acquisitions").exists()


@pytest.mark.parametrize("invalid", [
    "all-pending", "partial-pending", "failed-without-partial", "no-fetched",
    "log", "tree", "dataset", "origin", "title", "locator",
])
def test_reopen_refuses_invalid_sealing_row_at_its_position(certified_work, invalid):
    from beliefs.dataset import DatasetDeclaration, ResourceDeclaration, dataset_address
    from beliefs.identity import v1

    j = create(certified_work)
    if invalid not in ("all-pending", "no-fetched"):
        j.append("attempt-open", seq=1, started_at="start")
        j.append("attempt-close", seq=1, completed_at="end", outcome="fetched", digest=DIGEST, size=5)
    if invalid == "no-fetched":
        for seq in (1, 2):
            j.append("attempt-open", seq=seq, started_at="start")
            j.append("attempt-close", seq=seq, completed_at="refused", outcome="not-attempted", failure="scheme")
    elif invalid == "partial-pending":
        j.append("partial")
    elif invalid != "all-pending":
        for _ in range(3):
            failure(j)
        if invalid != "failed-without-partial":
            j.append("partial")
    row = dict(event="sealing", store="1" * 32, corpus="2" * 32, invocation="seal", session="3" * 32,
               log=DIGEST, tree="sha256-tree:" + "4" * 64, dataset="dataset:" + "5" * 64,
               origin="fetched", title="test", locator="instrument:fixture")
    if invalid in ("log", "tree", "dataset", "origin", "title", "locator", "failed-without-partial"):
        summary = log_summary(j.acquisition_log())
        row.update(log=summary.log, tree=summary.tree,
                   dataset=dataset_address(DatasetDeclaration((ResourceDeclaration("data", summary.tree),))))
        if invalid != "failed-without-partial":
            row[invalid] += "-changed"
    path = j.path / "journal.v1"
    with path.open("ab") as handle:
        handle.write(v1.encode(row) + b"\n")
    before = path.read_bytes()
    with pytest.raises(Refused, match=f"journal line {j.position + 1}:"):
        Journal.open(certified_work, j.path.name, repair=True)
    assert path.read_bytes() == before


def test_a_set_created_before_max_in_flight_reopens_with_one_in_flight(certified_work):
    import json
    from dataclasses import asdict
    from beliefs.identity import v1

    j = create(certified_work)
    policy = v1.encode({k: v for k, v in asdict(AcquisitionBounds()).items() if k != "max_in_flight"})
    (j.path / "bounds.json").write_bytes(policy)
    journal = j.path / "journal.v1"
    first, rest = journal.read_bytes().split(b"\n", 1)
    header = dict(json.loads(first), bounds="sha256:" + hashlib.sha256(policy).hexdigest())
    journal.write_bytes(v1.encode(header) + b"\n" + rest)
    assert Journal.open(certified_work, j.path.name).bounds.max_in_flight == 1


MIB = 1024**2


def partial(size, *, serial=1, **changes):
    return {"name": f"retrieve-20261227T000000000000-{serial}", "resource": DIGEST, "size": size, "digest": DIGEST,
            "validator": '"v1"'} | changes


def attempt(j, seq=2, **close):
    """One attempt whose row is a connection failure unless `close` says otherwise."""
    j.append("attempt-open", seq=seq, started_at="start")
    if close.get("outcome") == "interrupted":
        j.append("attempt-close", seq=seq, **close)
    else:
        j.append("attempt-close", seq=seq, completed_at="end", **{"outcome": "failed", "failure": "connection", **close})
    return Journal.open(j.path.parents[1], j.path.name).requests[seq - 1]


def held(request):
    return request.partial and (request.partial.name[-1], request.partial.size)


def test_each_close_replaces_the_saved_partial(certified_work):
    j = create(certified_work)
    assert held(attempt(j, partial=partial(10, serial=1, total=99))) == ("1", 10)
    assert held(attempt(j, partial=partial(20, serial=2))) == ("2", 20)
    j.append("attempt-open", seq=2, started_at="cut short")
    assert held(Journal.open(certified_work, j.path.name).requests[1]) == ("2", 20)
    j.append("attempt-close", seq=2, completed_at="end", outcome="failed", failure="status", status=404)
    assert held(j.requests[1]) is None


def test_a_renewed_budget_keeps_the_partial_and_marks_progress_from_it(certified_work):
    j = create(certified_work)
    for _ in range(3):
        request = attempt(j, partial=partial(5))
    assert (request.state, request.stop, request.failures, request.mark) == ("failed", "attempts", 3, 0)
    j.append("budget-renewed", seq=2)
    request = Journal.open(certified_work, j.path.name).requests[1]
    assert (request.state, request.stop, request.failures, request.mark, held(request)) == ("pending", None, 0, 5, ("1", 5))
    request = attempt(j, partial=partial(MIB + 4))
    assert (request.failures, request.mark) == (1, 5)
    request = attempt(j, partial=partial(MIB + 5))
    assert (request.failures, request.mark) == (1, MIB + 5)


def test_fetching_or_abandoning_drops_the_partial(certified_work):
    j = create(certified_work)
    attempt(j, seq=1, partial=partial(5))
    j.append("attempt-open", seq=1, started_at="start")
    j.append("attempt-close", seq=1, completed_at="end", outcome="fetched", digest=DIGEST, size=5)
    assert j.requests[0].partial is None and j.requests[0].state == "fetched"
    attempt(j, partial=partial(5))
    j.append("partial")
    j.append("abandoned", seq=2)
    assert j.requests[1].partial is None


@pytest.mark.parametrize("sizes, failures", [
    ([MIB], [1]),
    ([MIB - 1], [1]),
    ([5, MIB + 5], [1, 1]),
    ([5, MIB - 1], [1, 2]),
    ([5, MIB], [1, 1]),
    ([400 * 1024, 800 * 1024, 1200 * 1024], [1, 2, 1]),
    ([MIB, 5, MIB + 5], [1, 2, 3]),
])
def test_only_a_mebibyte_past_the_mark_restarts_the_count(certified_work, sizes, failures):
    j = create(certified_work)
    assert [attempt(j, partial=partial(size)).failures for size in sizes] == failures


def test_a_gain_then_two_stalls_ends_a_budget_of_three(certified_work):
    j = create(certified_work)
    states = [attempt(j, partial=partial(size)).state for size in (10, 20, 20 + MIB, 20 + MIB)]
    assert states == ["pending"] * 4
    assert attempt(j, partial=partial(20 + MIB)).state == "failed"


def test_one_attempt_means_one_even_with_progress(certified_work):
    j = Journal.create(certified_work, RAW, AcquisitionBounds(attempts=1), protected=())
    request = attempt(j, partial=partial(5 * MIB))
    assert (request.state, request.stop, held(request)) == ("failed", "attempts", ("1", 5 * MIB))


def test_an_interrupted_close_is_not_a_failure(certified_work):
    j = create(certified_work)
    attempt(j)
    attempt(j, partial=partial(2 * MIB))
    before = attempt(j)
    with j.retrieving():
        j.append("attempt-open", seq=2, started_at="stopped")
        assert Journal.open(certified_work, j.path.name).live == {2}
        j.append("attempt-close", seq=2, outcome="interrupted", partial=partial(3 * MIB + 5))
        assert not Journal.open(certified_work, j.path.name).live
        assert (j.path / "active").read_bytes() == b""
    request = Journal.open(certified_work, j.path.name).requests[1]
    assert (request.failures, request.mark, request.state, request.opened) == (
        before.failures, before.mark, "pending", None)
    assert held(request) == ("1", 3 * MIB + 5)
    assert attempt(j, outcome="interrupted").partial is None
    last = request.history()[-1]
    assert (last.outcome, last.started_at, last.completed_at, last.failure) == ("interrupted", "stopped", None, None)


@pytest.mark.parametrize("extra", [{"completed_at": "end"}, {"failure": "connection"}, {"stop": "refused"},
                                   {"wait": {"host": "h", "until": "2026-12-27T00:00:00+00:00"}}, {"status": 200}])
def test_an_interrupted_close_carries_nothing_else(certified_work, extra):
    j = create(certified_work)
    with pytest.raises(Refused):
        attempt(j, outcome="interrupted", **extra)


@pytest.mark.parametrize("stop", ["refused", "retry-time"])
def test_a_recorded_stop_fails_the_request_at_once(certified_work, stop):
    request = attempt(create(certified_work), failure="status", status=503, stop=stop, partial=partial(5))
    assert (request.state, request.stop, request.failures, held(request)) == ("failed", stop, 1, ("1", 5))


UNTIL = "2026-12-27T00:00:00+00:00"


@pytest.mark.parametrize("close", [
    {"stop": "attempts"},
    {"stop": ["refused"]},
    {"partial": partial(0)},
    {"partial": partial(5, name="../escape")},
    {"partial": partial(5, extra=1)},
    {"partial": {"name": "retrieve-20261227T000000000000-1"}},
    {"partial": [1]},
    {"wait": {"host": "h", "until": UNTIL}},
    {"failure": "status", "status": 429, "wait": {"host": "h", "until": UNTIL[:19]}},
    {"failure": "status", "status": 429, "wait": {"host": "h", "until": "soon"}},
    {"failure": "status", "status": 429, "wait": {"host": "", "until": UNTIL}},
    {"failure": "status", "status": 429, "wait": {"host": "h"}},
    {"failure": "status", "status": 429, "wait": {"host": "h", "until": UNTIL, "more": 1}},
    {"failure": "status", "status": 429, "wait": "h"},
])
def test_a_malformed_close_refuses_at_its_line(certified_work, close):
    from beliefs.identity import v1
    j = create(certified_work)
    j.append("attempt-open", seq=2, started_at="start")
    row = {"event": "attempt-close", "seq": 2, "completed_at": "end", "outcome": "failed", "failure": "connection", **close}
    with (j.path / "journal.v1").open("ab") as handle:
        handle.write(v1.encode(row) + b"\n")
    with pytest.raises(Refused, match=f"journal line {j.position + 1}:"):
        Journal.open(certified_work, j.path.name)


@pytest.mark.parametrize("field", [{"partial": partial(5)}, {"stop": "refused"}])
def test_a_fetched_close_carries_no_partial_or_stop(certified_work, field):
    j = create(certified_work)
    j.append("attempt-open", seq=1, started_at="start")
    with pytest.raises(Refused):
        j.append("attempt-close", seq=1, completed_at="end", outcome="fetched", digest=DIGEST, size=5, **field)


def test_waits_keep_the_latest_time_for_each_host(certified_work):
    from datetime import UTC, datetime
    j = Journal.create(certified_work, RAW, AcquisitionBounds(attempts=9), protected=())
    for host, until in (("a.org", "2026-12-27T05:00:00+00:00"), ("a.org", "2026-12-27T05:30:00+01:00"),
                        ("b.org", "2026-12-27T01:00:00+00:00"), ("b.org", "2026-12-27T02:00:00+00:00")):
        attempt(j, failure="status", status=429, wait={"host": host, "until": until})
    waits = Journal.open(certified_work, j.path.name).waits
    assert waits == j.waits == {"a.org": datetime(2026, 12, 27, 5, tzinfo=UTC), "b.org": datetime(2026, 12, 27, 2, tzinfo=UTC)}


def test_no_row_follows_a_failed_append(certified_work, monkeypatch):
    import errno
    from science.acquisition import journal as module
    j = create(certified_work)
    path = j.path / "journal.v1"
    before = path.read_bytes()

    def disk_full(descriptor):
        path.write_bytes(path.read_bytes()[:-9])
        raise OSError(errno.ENOSPC, "no space left")

    with monkeypatch.context() as patch:
        patch.setattr(module.os, "fsync", disk_full)
        with pytest.raises(OSError, match="no space"):
            j.append("attempt-open", seq=1, started_at="start")
    torn = path.read_bytes()
    assert torn != before and not torn.endswith(b"\n")
    with pytest.raises(Refused, match="earlier journal write"):
        j.append("attempt-open", seq=2, started_at="start")
    assert path.read_bytes() == torn
    reopened = Journal.open(certified_work, j.path.name, repair=True)
    assert path.read_bytes() == before
    attempt(reopened)


def test_a_refused_row_does_not_block_the_next(certified_work):
    j = create(certified_work)
    with pytest.raises(Refused):
        j.append("budget-renewed", seq=1)
    assert attempt(j).failures == 1
