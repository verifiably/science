"""No retry outlives its deadline, and a host's requested wait holds across runs."""
import json
import threading
from datetime import UTC, datetime, timedelta

import pytest

from helpers.framed_http import FramedResponse, Origin
from science.acquisition.bounds import AcquisitionBounds
from science.acquisition.journal import Journal, locked_directory
from test_partials import BODY, READ, closes, reopened, serve
from test_retrieve import Clock, Server, ThreadClock, until

START = datetime(2026, 12, 27, tzinfo=UTC)
MIB = 1024**2


def create(work, urls, *, politeness=None, **bounds):
    """`urls` maps each member to its URL."""
    source = {"title": "t", "locator": "accession:x", "resource": "r", "native": "q", "parameters": {},
              "seeds": [{"member": name, "url": url} for name, url in urls.items()], "politeness": politeness or {}}
    return Journal.create(work, json.dumps(source).encode(),
                          AcquisitionBounds(**{"min_interval_ms": 0, "backoff_ms": 1000, **bounds}), protected=())


def told(journal):
    return {r.seed.name: (r.state, r.stop, [a.outcome for a in r.attempts]) for r in journal.requests}


def events(journal, seq):
    lines = (json.loads(line) for line in (journal.path / "journal.v1").read_bytes().splitlines())
    return [row["event"] for row in lines if row.get("seq") == seq and row["event"] != "planned"]


def refusing(seconds, status=429):
    return FramedResponse(status, headers={"Retry-After": str(seconds)})


def moved(url):
    return FramedResponse(302, headers={"Location": url})


def wall(clock):
    return lambda: START + timedelta(seconds=clock.t)


def test_no_retry_contacts_after_its_deadline(certified_work):
    clock = Clock()
    journal = create(certified_work, {"a": "https://x.org/a"}, politeness={"x.org": 10}, max_retry_seconds=5)
    assert serve(journal, {"x": ConnectionResetError()}, clock) == ["x"] and clock.t == 0
    assert told(journal) == {"a": ("failed", "retry-time", ["failed"])}
    assert closes(journal)[0]["stop"] == "retry-time"


def test_a_retry_that_fits_its_deadline_exactly_is_made(certified_work):
    clock = Clock()
    journal = create(certified_work, {"a": "https://x.org/a"}, politeness={"x.org": 5}, max_retry_seconds=5)
    assert serve(journal, {"x": [ConnectionResetError(), Origin(b"ok")]}, clock) == ["x", "x"] and clock.t == 5


def test_a_retry_that_wakes_after_its_deadline_makes_no_contact(certified_work):
    class Late(Clock):
        def sleep(self, seconds):
            super().sleep(seconds + (3 if self.t else 0))  # the wait for the slot, after the backoff, overruns

    clock = Late()
    journal = create(certified_work, {"a": "https://x.org/a"}, politeness={"x.org": 4}, max_retry_seconds=5)
    assert serve(journal, {"x": ConnectionResetError()}, clock) == ["x"] and clock.t == 7
    assert told(journal)["a"] == ("pending", None, ["failed", "interrupted"])


def test_a_refused_redirect_stays_refused_on_a_slow_host(certified_work):
    journal = create(certified_work, {"a": "https://x.org/a"}, politeness={"x.org": 10}, max_retry_seconds=5)
    serve(journal, {"x": moved("http://x.org/a")})
    assert told(journal)["a"] == ("failed", "refused", ["failed"])


def test_an_interrupted_retry_keeps_its_partial(certified_work):
    journal = create(certified_work, {"first": "https://b.org/first", "a": "https://a.org/a"},
                     politeness={"b.org": 100}, max_retry_seconds=5)
    serve(journal, {"b": Origin(b"ok"), "a": [Origin(BODY, [READ]), moved("https://b.org/a")]})
    assert told(journal)["a"] == ("pending", None, ["failed", "interrupted"])
    assert reopened(journal).requests[1].partial.size == READ and len(list((journal.path / "scratch").iterdir())) == 1


def test_a_retry_redirected_to_a_busy_host_stops_without_waiting(certified_work):
    clock = Clock()
    journal = create(certified_work, {"first": "https://b.org/first", "a": "https://a.org/a"},
                     politeness={"b.org": 100}, max_retry_seconds=5)
    contacts = serve(journal, {"b": Origin(b"ok"), "a": [ConnectionResetError(), moved("https://b.org/a")]}, clock)
    assert contacts == ["b", "a", "a"] and clock.t == 1
    assert told(journal)["a"] == ("pending", None, ["failed", "interrupted"])


@pytest.mark.parametrize("asleep, outcomes", [("backoff", ["failed"]), ("pacing", ["failed", "interrupted"])])
def test_a_block_extended_by_another_worker_stops_the_retry(certified_work, asleep, outcomes):
    """/a fails at 0 and may retry until 50. /b is told at 10 to wait until 51, which is past
    /a's deadline yet too short to defer the host, while /a sleeps before opening its retry or before its slot."""
    journal = create(certified_work, {"a": "https://x.org/a", "b": "https://x.org/b"}, politeness={"x.org": 10},
                     max_retry_seconds=50, max_in_flight=2)
    retrier, naps = [], []

    def on_sleep():
        if [threading.get_ident()] == retrier:
            naps.append(1)
            if len(naps) == {"backoff": 1, "pacing": 2}[asleep]:
                until(lambda: journal.requests[1].failures == 1)
        else:
            until(lambda: len(naps) >= {"backoff": 1, "pacing": 2}[asleep] or journal.requests[1].failures)

    def hold(path):
        if path == "/a":
            retrier.append(threading.get_ident())
            until(lambda: journal.requests[1].opened is not None)

    server = Server(ThreadClock(on_sleep), {"/a": [(503, b"", {})], "/b": [(429, b"", {"Retry-After": "41"}), (200, b"b", {})]},
                    hold)
    server.serve(journal)
    assert [(path, t) for _, path, t in server.contacts] == [("/a", 0), ("/b", 10), ("/b", 51)]
    assert told(journal)["a"] == ("pending", None, outcomes)
    assert told(journal)["b"] == ("fetched", None, ["failed", "fetched"])


def test_a_slow_transfer_is_not_cut_and_starts_no_clock(certified_work):
    clock = Clock()
    origin = Origin(BODY, [READ])

    def slow(headers):
        clock.t += 10_000
        return origin(headers)

    journal = create(certified_work, {"a": "https://x.org/a"}, max_retry_seconds=5)
    serve(journal, {"x": slow}, clock)
    assert told(journal)["a"] == ("fetched", None, ["failed", "fetched"]) and clock.t == 20_001


@pytest.mark.parametrize("gain, state, contacts", [(MIB, "fetched", 7), (MIB // 4, "failed", 2)])
def test_only_progress_restarts_the_clock(certified_work, gain, state, contacts):
    clock = Clock()
    origin = Origin(b"x" * (6 * MIB + 1), [gain] * 6)

    def slow(headers):
        clock.t += 4
        return origin(headers)

    journal = create(certified_work, {"a": "https://x.org/a"}, max_retry_seconds=5, attempts=2 if gain == MIB else 99)
    assert len(serve(journal, {"x": slow}, clock)) == contacts
    assert journal.requests[0].state == state and journal.requests[0].stop == (None if state == "fetched" else "retry-time")


def test_ordinary_spacing_longer_than_the_limit_defers_no_first_attempt(certified_work):
    clock = Clock()
    journal = create(certified_work, {"a": "https://x.org/a", "b": "https://x.org/b"}, politeness={"x.org": 100},
                     max_retry_seconds=5)
    assert serve(journal, {"x": Origin(b"ok")}, clock) == ["x", "x"] and clock.t == 100


def another_worker_is_told_to_wait(asleep):
    """/a sleeps in its backoff or before its slot while /asked receives an hour's wait."""
    def scenario(work):
        journal = create(work, {"ok": "https://y.org/ok", "asked": "https://x.org/asked", "a": "https://x.org/a"},
                         max_retry_seconds=60, max_in_flight=2, politeness={"x.org": 5} if asleep == "slot" else None)
        contacted, sleeping = threading.Event(), threading.Event()

        def on_sleep():
            sleeping.set()
            until(lambda: journal.requests[1].state == "failed")

        def hold(path):
            if path == "/asked":
                contacted.set()
                until(sleeping.is_set)
            elif path == "/ok":
                until(contacted.is_set)  # /a starts after it, so /asked has taken the host's first slot

        replies = {"/ok": [(200, b"ok", {})], "/asked": [(429, b"", {"Retry-After": "3600"})]}
        if asleep == "backoff":
            replies["/a"] = [(503, b"", {})]
        Server(ThreadClock(on_sleep), replies, hold).serve(journal)
        return journal
    return scenario


def redirected(work):
    journal = create(work, {"ok": "https://y.org/ok", "asked": "https://x.org/asked", "a": "https://z.org/a"},
                     max_retry_seconds=60)
    clock = Clock()
    serve(journal, {"y": Origin(b"ok"), "x": refusing(3600), "z": moved("https://x.org/a")}, clock, now=wall(clock))
    assert clock.t <= 60
    return journal


def retry_time(work):
    journal = create(work, {"ok": "https://y.org/ok", "a": "https://x.org/a"}, politeness={"x.org": 10}, max_retry_seconds=5)
    serve(journal, {"y": Origin(b"ok"), "x": ConnectionResetError()})
    return journal


def lost_slot(work):
    journal = create(work, {"ok": "https://b.org/ok", "a": "https://a.org/a"}, politeness={"b.org": 100}, max_retry_seconds=5)
    serve(journal, {"b": Origin(b"ok"), "a": [ConnectionResetError(), moved("https://b.org/a")]})
    return journal


ASKED = ("failed", "retry-time", ["failed"])
STOPPED_EARLY = {
    "retry-time": (retry_time, {"a": ASKED}),
    "lost-slot": (lost_slot, {"a": ("pending", None, ["failed", "interrupted"])}),
    "waiting-for-a-slot": (another_worker_is_told_to_wait("slot"), {"asked": ASKED, "a": ("pending", None, ["interrupted"])}),
    "between-retries": (another_worker_is_told_to_wait("backoff"), {"asked": ASKED, "a": ("pending", None, ["failed"])}),
    "redirected-to-a-waiting-host": (redirected, {"asked": ASKED, "a": ("pending", None, ["interrupted"])}),
}


@pytest.mark.parametrize("scenario, expected", STOPPED_EARLY.values(), ids=STOPPED_EARLY)
def test_a_long_wait_defers_every_request_to_its_host(certified_work, scenario, expected):
    journal = scenario(certified_work)
    assert told(journal) == {"ok": ("fetched", None, ["fetched"]), **expected}


def test_a_request_not_started_is_skipped_with_no_row(certified_work):
    journal = create(certified_work, {"asked": "https://x.org/asked", "old": "https://x.org/old",
                                      "ok": "https://y.org/ok", "later": "https://x.org/later"},
                     max_retry_seconds=60, attempts=1)
    with locked_directory(journal.path, "set-busy"):
        journal.append("attempt-open", seq=2, started_at="t")
        journal.append("attempt-close", seq=2, completed_at="t", outcome="failed", failure="connection")
    clock = Clock()
    assert serve(journal, {"x": refusing(3600), "y": Origin(b"ok")}, clock, now=wall(clock)) == ["x", "y"]
    assert clock.t == 0
    assert told(journal) == {"asked": ASKED, "old": ("failed", "attempts", ["failed"]),
                             "ok": ("fetched", None, ["fetched"]), "later": ("pending", None, [])}
    assert events(journal, 2) == ["attempt-open", "attempt-close"] and events(journal, 4) == []


def waited(work, seconds, limit=60):
    """A set whose host b.org, reached by redirect, asked at START for `seconds`."""
    journal = create(work, {"a": "https://a.org/a", "b": "https://b.org/b"}, max_retry_seconds=limit, attempts=1)
    clock = Clock()
    serve(journal, {"a": moved("https://b.org/a"), "b": refusing(seconds)}, clock, now=wall(clock))
    return journal, clock


def test_the_row_names_the_answering_host_and_its_time(certified_work):
    journal, _ = waited(certified_work, 3600)
    assert closes(journal)[0]["wait"] == {"host": "b.org", "until": "2026-12-27T01:00:00+00:00"}
    assert reopened(journal).waits == {"b.org": START + timedelta(hours=1)}


@pytest.mark.parametrize("seconds", [366 * 86400, 10**400])
def test_a_wait_of_over_a_year_is_recorded_as_one_year(certified_work, seconds):
    journal, _ = waited(certified_work, seconds)
    assert journal.waits == {"b.org": START + timedelta(days=365)}


def test_a_resume_before_the_time_leaves_the_host_alone(certified_work):
    journal, _ = waited(certified_work, 3600)
    clock = Clock()
    early = lambda: START + timedelta(minutes=5)
    journal = reopened(journal)
    assert serve(journal, {"a": moved("https://b.org/a")}, clock, now=early) == ["a"] and clock.t == 0
    assert told(journal) == {"a": ("pending", None, ["failed", "interrupted"]), "b": ("pending", None, [])}
    journal = reopened(journal)
    late = lambda: START + timedelta(minutes=61)
    assert serve(journal, {"a": moved("https://b.org/a"), "b": Origin(b"ok")}, clock, now=late) == ["a", "b", "b"]
    assert [request.state for request in journal.requests] == ["fetched", "fetched"] and clock.t == 0


def test_a_short_remaining_wait_is_slept_through(certified_work):
    journal, _ = waited(certified_work, 3600)
    clock = Clock()
    nearly = lambda: START + timedelta(seconds=3560)
    contacts = []

    def noted(headers):
        contacts.append(clock.t)
        return FramedResponse(data=b"ok")

    serve(reopened(journal), {"a": moved("https://b.org/a"), "b": noted}, clock, now=nearly)
    assert contacts == [40, 40]


def test_a_set_stopped_early_still_seals(certified_work):
    from helpers.world import build_belief_world, open_rig
    config = build_belief_world(certified_work)
    operations, _ = config.acquisition_roots()
    operations.mkdir(exist_ok=True)

    def never_started(work):
        journal = create(work, {"ok": "https://y.org/ok", "asked": "https://x.org/asked", "later": "https://x.org/later"},
                         max_retry_seconds=60)
        serve(journal, {"y": Origin(b"ok"), "x": refusing(3600)})
        assert told(journal)["later"] == ("pending", None, [])
        return journal

    scenarios = [scenario for scenario, _ in STOPPED_EARLY.values()] + [never_started]
    with open_rig(config, ("acquire-seal",)) as (dispatcher, _):
        for scenario in scenarios:
            journal = scenario(operations)
            dispatcher.invoke("acquire-seal", {"set": journal.path.name, "accept_partial": True})
            assert Journal.open(operations, journal.path.name).receipt
