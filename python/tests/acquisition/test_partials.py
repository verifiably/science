"""Bytes saved from a dropped transfer continue the next attempt, in this run or a later one."""
import hashlib
import json
import os
import ssl
from http.client import IncompleteRead
from pathlib import Path

import pytest

from beliefs.holdings.transport import UrlSeam
from helpers.framed_http import Connection, FramedResponse, Origin
from science.acquisition import retrieve as module
from science.acquisition.bounds import AcquisitionBounds
from science.acquisition.journal import Journal, locked_directory
from science.acquisition.retrieve import clean_work_files, retrieve_set
from test_retrieve import Clock, plan

KIB = 1024
BODY = bytes(range(251)) * 1200  # about 294 KiB, so no two 64 KiB reads are alike
READ = 64 * KIB


def create(work, *names, **bounds):
    bounds = {"min_interval_ms": 0, "backoff_ms": 0, **bounds}
    return Journal.create(work, plan(*(f"https://{name}.org/{name}" for name in names)), AcquisitionBounds(**bounds),
                          protected=())


def serve(journal, answers, clock=None, **options):
    """`scripted_run`, under the set lock."""
    with locked_directory(journal.path, "set-busy"):
        return scripted_run(journal, answers, clock, **options)


def scripted_run(journal, answers, clock=None, resolve=lambda host, port: ["1.1.1.1"], **options):
    """Retrieve with `answers[name]` giving each connection to that host; returns the hosts contacted."""
    clock = clock or Clock()
    contacts = []

    def connect(hop, timeout):
        name = hop.host.split(".")[0]
        contacts.append(name)
        answer = answers[name]
        if isinstance(answer, list):
            answer = answer.pop(0)
        if isinstance(answer, OSError):
            raise answer
        return Connection(answer)

    retrieve_set(journal, seam=UrlSeam(resolve, connect), monotonic=lambda: clock.t,
                 sleep=clock.sleep, stamp=lambda: "t", **options)
    return contacts


def reopened(journal):
    return Journal.open(journal.path.parents[1], journal.path.name, repair=True)


def scratch(journal):
    return sorted(entry.name for entry in (journal.path / "scratch").iterdir())


def stored(journal, seq=1):
    request = journal.requests[seq - 1]
    data = (journal.path / "objects" / request.digest.removeprefix("sha256:")).read_bytes()
    assert request.digest == "sha256:" + hashlib.sha256(data).hexdigest()
    return data


def closes(journal):
    lines = (json.loads(line) for line in (journal.path / "journal.v1").read_bytes().splitlines())
    return [row for row in lines if row["event"] == "attempt-close"]


def dropped(work, *cuts, **bounds):
    """A set whose one file was cut on its only attempt, so it stopped holding a partial."""
    journal = create(work, "a", attempts=1, **bounds)
    serve(journal, {"a": Origin(BODY, cuts or (READ,))})
    return journal


@pytest.mark.parametrize("restart", [False, True])
def test_a_dropped_transfer_continues_from_its_saved_bytes(certified_work, restart):
    origin = Origin(BODY, [READ, READ + 5])
    journal = create(certified_work, "a", attempts=1 if restart else 3)
    for _ in range(3 if restart else 1):
        serve(journal, {"a": origin})
        journal = reopened(journal)
    assert origin.asked == [0, READ, 2 * READ]
    assert stored(journal) == BODY and scratch(journal) == []
    assert [attempt.status for attempt in journal.requests[0].attempts] == [200, 206, 206]
    assert [row.get("partial", {}).get("size") for row in closes(journal)] == [READ, 2 * READ, None]


@pytest.mark.parametrize("damage", [Path.unlink, lambda path: path.write_bytes(b"x" * READ), lambda path: path.write_bytes(b"x")],
                         ids=["missing", "altered", "shortened"])
def test_a_damaged_partial_restarts_from_zero(certified_work, damage):
    journal = dropped(certified_work)
    name, = scratch(journal)
    damage(journal.path / "scratch" / name)
    origin = Origin(BODY)
    serve(reopened(journal), {"a": origin})
    journal = reopened(journal)
    assert origin.asked == [0] and stored(journal) == BODY and scratch(journal) == []


def test_statusless_failure_keeps_the_partial(certified_work):
    journal = dropped(certified_work)
    held = journal.requests[0].partial
    serve(journal, {"a": ssl.SSLEOFError()})
    assert journal.requests[0].partial == held and scratch(journal) == [held.name]
    assert journal.requests[0].attempts[-1].failure == "tls"
    serve(journal, {"a": lambda headers: FramedResponse(425)})
    assert journal.requests[0].partial is None and scratch(journal) == []


def test_a_failed_name_lookup_keeps_the_partial(certified_work):
    journal = dropped(certified_work)
    held = journal.requests[0].partial

    def offline(host, port):
        raise OSError("no resolver")

    assert serve(journal, {}, resolve=offline) == []
    assert journal.requests[0].attempts[-1].failure == "unresolvable"
    assert journal.requests[0].partial == held and scratch(journal) == [held.name]


def test_a_response_without_a_validator_saves_nothing(certified_work):
    journal = create(certified_work, "a", attempts=1)
    serve(journal, {"a": Origin(BODY, [3 * READ], tag=None)})
    assert journal.requests[0].partial is None and scratch(journal) == []


def test_every_read_is_small_so_a_reset_loses_at_most_one(certified_work):
    origin = Origin(BODY, [3 * READ + 100, 60 * KIB])
    journal = create(certified_work, "a", attempts=2)
    serve(journal, {"a": origin})
    assert max(size for answer in origin.answers for size in answer.reads) == READ
    assert origin.asked == [0, 3 * READ] and journal.requests[0].partial.size == 3 * READ


def test_an_unconfirmed_ending_keeps_only_the_earlier_prefix(certified_work):
    body = BODY[:4 * READ]  # whole reads, so every byte arrives before the missing final chunk is noticed
    journal = create(certified_work, "a", attempts=1)
    serve(journal, {"a": Origin(body, [READ])})
    held = journal.requests[0].partial

    def unfinished(headers):
        assert headers["Range"] == f"bytes={READ}-"
        return FramedResponse(206, body[READ:], {
            "ETag": '"v1"', "Content-Range": f"bytes {READ}-{len(body) - 1}/{len(body)}"},
            chunked=True, ending=IncompleteRead(b""))

    serve(journal, {"a": unfinished})
    assert journal.requests[0].attempts[-1].failure == "protocol"
    assert journal.requests[0].partial == held and scratch(journal) == [held.name]


def test_the_partial_is_durable_before_its_row_and_the_old_one_goes_after(certified_work, monkeypatch):
    journal = dropped(certified_work)
    old = journal.path / "scratch" / journal.requests[0].partial.name
    events = []
    sync, append = os.fsync, Journal.append
    monkeypatch.setattr(module.os, "fsync",
                        lambda fd: (events.append(Path(os.readlink(f"/proc/self/fd/{fd}")).name), sync(fd))[1])

    def noted(self, event, **payload):
        events.append((event, old.exists()))
        append(self, event, **payload)

    monkeypatch.setattr(Journal, "append", noted)
    serve(journal, {"a": Origin(BODY, [READ])})
    new = journal.requests[0].partial.name
    closed = events.index(("attempt-close", True))
    assert new in events[:closed] and events.index("scratch", events.index(new)) < closed
    assert scratch(journal) == [new] and not old.exists()


def test_crash_between_row_and_deletion(certified_work, monkeypatch):
    journal = dropped(certified_work)

    class Crash(BaseException):
        pass

    def crash(*_):
        raise Crash

    with monkeypatch.context() as patch:
        patch.setattr(module, "_drop_superseded", crash)
        with pytest.raises(Crash):
            serve(journal, {"a": Origin(BODY, [READ])})
    assert len(scratch(journal)) == 2
    journal, origin = reopened(journal), Origin(BODY, [0])
    assert journal.requests[0].partial.size == 2 * READ
    serve(journal, {"a": origin})
    assert origin.asked == [2 * READ] and scratch(journal) == [journal.requests[0].partial.name]


def test_startup_keeps_named_partials_and_sealing_removes_them(certified_work):
    journal = dropped(certified_work)
    name, = scratch(journal)
    (journal.path / "scratch" / "retrieve-20261227T000000000000-7").write_bytes(b"orphan")
    serve(journal, {"a": ssl.SSLEOFError()})
    assert scratch(journal) == [name]
    clean_work_files(journal)
    assert scratch(journal) == []


def answered(status):
    return lambda headers: FramedResponse(status)


@pytest.mark.parametrize("status", [400, 401, 403, 404, 410, 416, 451])
def test_a_permanent_refusal_makes_one_contact(certified_work, status):
    journal = create(certified_work, "a")
    assert serve(journal, {"a": answered(status)}) == ["a"]
    request = reopened(journal).requests[0]
    assert (request.state, request.stop, request.attempts[-1].status) == ("failed", "refused", status)
    assert closes(journal)[0]["stop"] == "refused"


@pytest.mark.parametrize("status", [408, 425, 429, 500, 503])
def test_a_passing_refusal_uses_every_attempt(certified_work, status):
    journal = create(certified_work, "a")
    assert serve(journal, {"a": answered(status)}) == ["a"] * 3
    assert journal.requests[0].stop == "attempts" and "stop" not in closes(journal)[-1]


def test_a_reset_uses_every_attempt(certified_work):
    journal = create(certified_work, "a")
    assert serve(journal, {"a": ConnectionResetError()}) == ["a"] * 3
    assert journal.requests[0].stop == "attempts"


def test_a_refused_range_asks_once_for_the_whole_file(certified_work):
    asked = []

    def host(headers):
        asked.append(headers.get("Range"))
        return FramedResponse(416) if len(asked) == 1 else FramedResponse(data=BODY)

    journal = create(certified_work, "a")
    serve(journal, {"a": [Origin(BODY, [READ]), host, host]})
    assert asked == [f"bytes={READ}-", None] and stored(journal) == BODY


def test_a_plain_416_stops_even_when_an_unused_partial_was_held(certified_work):
    journal = create(certified_work, "a")
    # The partial belongs to the first host; the redirect leads elsewhere, so no range is sent.
    moved = FramedResponse(302, headers={"Location": "https://b.org/a"})
    contacts = serve(journal, {"a": [Origin(BODY, [READ]), moved], "b": answered(416)})
    assert contacts == ["a", "a", "b"]
    assert (journal.requests[0].stop, journal.requests[0].partial, scratch(journal)) == ("refused", None, [])


def test_a_bad_link_keeps_54_of_1010_and_resume_contacts_only_the_rest(certified_work, monkeypatch):
    monkeypatch.setattr(os, "fsync", lambda descriptor: None)  # thousands of rows; durability is not under test
    names = [f"f{number}" for number in range(1010)]
    journal = create(certified_work, *names, attempts=1)
    good = {name: Origin(name.encode()) for name in names}
    link = {name: good[name] if number < 54 else ConnectionResetError() for number, name in enumerate(names)}
    assert serve(journal, link) == names
    from science.acquisition.file_rows import file_rows
    missing = [row["member"] for row in file_rows(journal) if row["state"] != "fetched"]
    assert missing == names[54:] and len(missing) == 956
    objects = journal.path / "objects"
    kept = {path.name: (path.stat().st_ino, path.stat().st_mtime_ns) for path in objects.iterdir()}
    assert len(kept) == 54
    journal = reopened(journal)
    assert serve(journal, good) == names[54:]
    assert all(request.state == "fetched" for request in journal.requests)
    assert kept.items() <= {path.name: (path.stat().st_ino, path.stat().st_mtime_ns) for path in objects.iterdir()}.items()
