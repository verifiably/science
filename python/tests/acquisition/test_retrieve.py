import json
import threading
import time
from collections import deque
from dataclasses import replace
from io import BytesIO

import pytest

from beliefs.holdings.transport import UrlSeam
from science.acquisition.bounds import AcquisitionBounds
from science.acquisition.journal import Journal, locked_directory
from science.acquisition.operator import _status
from science.acquisition.retrieve import retrieve_set
from science.refusal import Refused


class Clock:
    def __init__(self):
        self.t = 0.0

    def sleep(self, seconds):
        self.t += seconds


class Response(BytesIO):
    def __init__(self, status, data, headers):
        super().__init__(data)
        self.status = status
        self.headers = headers

    def getheader(self, name):
        return self.headers.get(name)


class Connection:
    def __init__(self, response):
        self.response = response

    def request(self, method, target, headers):
        assert method == "GET"

    def getresponse(self):
        return self.response

    def close(self):
        self.response.close()


RAW = b'{"title":"t","locator":"accession:x","resources":[{"name":"a","url":"https://a.org/start"}]}'


def run(journal, script, clock):
    contacts = []
    replies = deque(script)

    def connect(hop, timeout):
        contacts.append((hop.host, clock.t))
        return Connection(Response(*replies.popleft()))

    seam = UrlSeam(lambda host, port: ["1.1.1.1"], connect)
    with locked_directory(journal.path, "set-busy"):
        retrieve_set(journal, seam=seam, monotonic=lambda: clock.t, sleep=clock.sleep)
    assert not replies
    return contacts


def test_redirected_retry_after_and_rehash(certified_work):
    j = Journal.create(certified_work, RAW, AcquisitionBounds(), protected=())
    clock = Clock()
    redirect = (302, b"", {"Location": "https://b.org/file"})
    replies = [redirect, (429, b"", {"Retry-After": "4"}), redirect, (200, b"xy", {})]
    assert run(j, replies, clock) == [("a.org", 0), ("b.org", 0), ("a.org", 4), ("b.org", 4)]
    assert j.requests[0].size == 2 and j.requests[0].expanded
    assert [a.status for a in j.requests[0].attempts] == [429, 200]
    assert run(j, [], clock) == []
    digest = j.requests[0].digest.split(":")[1]
    obj = j.path / "objects" / digest
    obj.chmod(0o600)
    obj.write_bytes(b"zz")
    with pytest.raises(Refused, match=digest):
        run(j, [], clock)


def test_deterministic_redirect_ends_budget_and_resume_renews_once(certified_work):
    j = Journal.create(certified_work, RAW, AcquisitionBounds(), protected=())
    clock = Clock()
    assert run(j, [(302, b"", {"Location": "http://a.org/data"})], clock) == [("a.org", 0)]
    assert j.requests[0].state == "failed" and clock.t == 0
    assert run(j, [(200, b"ok", {})], clock) == [("a.org", 0)]
    assert [a.outcome for a in j.requests[0].attempts] == ["failed", "fetched"]


def test_bound_and_expected_digest_are_recorded(certified_work):
    bad = RAW.replace(b'"name":"a"', b'"name":"a","expected":"sha256:' + b"0" * 64 + b'"')
    bounds = replace(AcquisitionBounds(), attempts=2, max_total_bytes=1)
    j = Journal.create(certified_work, bad, bounds, protected=())
    run(j, [(200, b"12", {}), (200, b"1", {})], Clock())
    assert [a.failure for a in j.requests[0].attempts] == ["byte-bound", "expected-mismatch"]
    assert not list((j.path / "objects").iterdir())


class ThreadClock:
    """Virtual time kept per thread: a sleeper wakes exactly at its own deadline, so a
    contact's recorded time is the start slot pacing gave it. `on_sleep` runs first."""

    def __init__(self, on_sleep=lambda: None):
        self.local = threading.local()
        self.on_sleep = on_sleep

    def monotonic(self):
        return getattr(self.local, "t", 0.0)

    def sleep(self, seconds):
        self.on_sleep()
        self.local.t = self.monotonic() + seconds


def until(condition, timeout=10):
    deadline = time.monotonic() + timeout
    while not condition():
        assert time.monotonic() < deadline, "condition not reached; requests did not overlap"
        time.sleep(0.001)


class Server:
    """Replies by URL path from any worker thread; `hold(path)` runs before the reply."""

    def __init__(self, clock, replies, hold=lambda path: None):
        self.clock, self.hold = clock, hold
        self.replies = {path: deque(script) for path, script in replies.items()}
        self.contacts = []
        self.lock = threading.Lock()

    def connect(self, hop, timeout):
        with self.lock:
            self.contacts.append((hop.host, hop.target, self.clock.monotonic()))
            reply = self.replies[hop.target].popleft()
        self.hold(hop.target)
        return Connection(Response(*reply))

    def serve(self, journal):
        with locked_directory(journal.path, "set-busy"):
            retrieve_set(journal, seam=UrlSeam(lambda host, port: ["1.1.1.1"], self.connect),
                         monotonic=self.clock.monotonic, sleep=self.clock.sleep, stamp=lambda: "t")
        assert not any(self.replies.values())


def plan(*urls):
    resources = [{"name": url.rsplit("/", 1)[1], "url": url} for url in urls]
    return json.dumps({"title": "t", "locator": "accession:x", "resources": resources}).encode()


def rows(journal, event):
    lines = (json.loads(line) for line in (journal.path / "journal.v1").read_bytes().splitlines())
    return [row["seq"] for row in lines if row["event"] == event]


def test_out_of_order_completion_logs_like_one_at_a_time(certified_work):
    raw = plan("https://x.org/a", "https://x.org/b", "https://x.org/c")
    replies = {f"/{name}": [(200, name.encode(), {})] for name in "abc"}
    alone = Journal.create(certified_work, raw, AcquisitionBounds(min_interval_ms=0), protected=())
    Server(ThreadClock(), replies).serve(alone)
    j = Journal.create(certified_work, raw, AcquisitionBounds(min_interval_ms=0, max_in_flight=3), protected=())
    Server(ThreadClock(), replies, lambda path: path == "/a" and until(
        lambda: j.requests[2].state == "fetched")).serve(j)
    closes = rows(j, "attempt-close")
    assert closes.index(3) < closes.index(1)
    assert j.acquisition_log().lines == alone.acquisition_log().lines


def test_start_spacing_per_host_holds_across_workers(certified_work):
    names = ["a1", "b1", "a2", "a3", "b2", "a4", "a5"]
    raw = plan(*(f"https://{name[0]}.org/{name}" for name in names))
    j = Journal.create(certified_work, raw, AcquisitionBounds(max_in_flight=4), protected=())
    overlap = threading.Barrier(4, timeout=5)
    server = Server(ThreadClock(), {f"/{name}": [(200, name.encode(), {})] for name in names},
                    lambda path: path in ("/a1", "/b1", "/a2", "/a3") and overlap.wait())
    server.serve(j)
    for host, count in (("a.org", 5), ("b.org", 2)):
        starts = sorted(t for contact_host, _, t in server.contacts if contact_host == host)
        assert len(starts) == count and all(later - earlier >= 1 for earlier, later in zip(starts, starts[1:]))


def test_retry_after_delays_a_start_already_waiting_for_its_slot(certified_work):
    raw = plan("https://x.org/a", "https://x.org/b")
    bounds = AcquisitionBounds(max_in_flight=2, backoff_ms=0)
    j = Journal.create(certified_work, raw, bounds, protected=())
    waiting = threading.Event()  # /b is inside its pacing sleep, its slot already reserved

    def on_sleep():
        waiting.set()
        until(lambda: j.requests[0].failures == 1 or j.requests[0].state == "fetched")

    server = Server(ThreadClock(on_sleep),
                    {"/a": [(429, b"", {"Retry-After": "5"}), (200, b"a", {})], "/b": [(200, b"b", {})]},
                    lambda path: path == "/a" and not j.requests[0].attempts and until(waiting.is_set))
    server.serve(j)
    opens, closes = rows(j, "attempt-open"), rows(j, "attempt-close")
    assert opens[:2] == [1, 2] and closes[0] == 1
    first, *later = server.contacts
    assert first[1:] == ("/a", 0) and sorted(path for _, path, t in later if t >= 5) == ["/a", "/b"]


def test_concurrent_completions_never_commit_past_the_total(certified_work):
    raw = plan("https://x.org/a", "https://x.org/b")
    bounds = AcquisitionBounds(max_total_bytes=3, attempts=1, min_interval_ms=0, max_in_flight=2)
    j = Journal.create(certified_work, raw, bounds, protected=())
    overlap = threading.Barrier(2, timeout=5)
    Server(ThreadClock(), {"/a": [(200, b"aa", {})], "/b": [(200, b"bb", {})]}, lambda _: overlap.wait()).serve(j)
    assert sorted(r.state for r in j.requests) == ["failed", "fetched"]
    failed, = (r for r in j.requests if r.state == "failed")
    assert failed.attempts[-1].failure == "byte-bound" and failed.attempts[-1].status == 200
    assert sum(r.size or 0 for r in j.requests) == 2
    assert len(list((j.path / "objects").iterdir())) == 1 and not list((j.path / "scratch").iterdir())


def test_one_failing_request_drains_the_others_and_resume_continues(certified_work):
    raw = plan("https://x.org/a", "https://x.org/b")
    j = Journal.create(certified_work, raw, AcquisitionBounds(min_interval_ms=0, max_in_flight=2), protected=())
    failing = threading.Event()

    def hold(path):
        if path == "/b":
            failing.set()
            raise RuntimeError("worker fault")
        until(failing.is_set)

    with pytest.raises(RuntimeError, match="worker fault"):
        Server(ThreadClock(), {"/a": [(200, b"a", {})], "/b": [(200, b"b", {})]}, hold).serve(j)
    j = Journal.open(certified_work, j.path.name)
    assert [r.state for r in j.requests] == ["fetched", "pending"] and list(j.open_positions) == [2]
    status = _status(certified_work, j.path.name)
    assert (status["active"], status["pending"], status["fetched"]) == (0, 1, 1)
    Server(ThreadClock(), {"/b": [(200, b"b", {})]}).serve(j)
    assert [a.outcome for a in j.requests[1].attempts] == ["interrupted", "fetched"]


def test_status_counts_every_live_attempt(certified_work):
    raw = plan("https://x.org/a", "https://x.org/b", "https://x.org/c")
    j = Journal.create(certified_work, raw, AcquisitionBounds(min_interval_ms=0, max_in_flight=2), protected=())
    entered, release = threading.Semaphore(0), threading.Event()

    def hold(path):
        entered.release()
        assert release.wait(10)

    server = Server(ThreadClock(), {f"/{n}": [(200, n.encode(), {})] for n in "abc"}, hold)
    served = []
    worker = threading.Thread(target=lambda: served.append(server.serve(j)))
    worker.start()
    try:
        for _ in range(2):
            assert entered.acquire(timeout=5), "requests did not overlap"
        status = _status(certified_work, j.path.name)
        assert (status["active"], status["pending"]) == (2, 1)
    finally:
        release.set()
        worker.join(10)
    assert served == [None]
    assert _status(certified_work, j.path.name)["active"] == 0


def test_several_interrupted_attempts_resume_concurrently(certified_work):
    raw = plan("https://x.org/a", "https://x.org/b")
    j = Journal.create(certified_work, raw, AcquisitionBounds(min_interval_ms=0, max_in_flight=2), protected=())
    with locked_directory(j.path, "set-busy"):
        for seq in (1, 2):
            j.append("attempt-open", seq=seq, started_at="lost")
    status = _status(certified_work, j.path.name)
    assert (status["active"], status["pending"]) == (0, 2)
    j = Journal.open(certified_work, j.path.name)
    Server(ThreadClock(), {"/a": [(200, b"a", {})], "/b": [(200, b"b", {})]}).serve(j)
    assert [[a.outcome for a in r.attempts] for r in j.requests] == [["interrupted", "fetched"]] * 2


class RealClock:
    """The production waits: real time, and backoff that a stopping run cuts short."""
    monotonic = staticmethod(time.monotonic)
    sleep = None


def test_a_faulting_request_stops_the_others_retrying(certified_work):
    raw = plan("https://x.org/a", "https://x.org/b")
    bounds = AcquisitionBounds(min_interval_ms=0, backoff_ms=3000, max_in_flight=2)
    j = Journal.create(certified_work, raw, bounds, protected=())

    def hold(path):
        if path == "/a":
            until(lambda: j.requests[1].failures == 1)
            raise RuntimeError("worker fault")

    started = time.monotonic()
    with pytest.raises(RuntimeError, match="worker fault"):
        Server(RealClock(), {"/a": [(200, b"a", {})], "/b": [(503, b"", {})] * 3}, hold).serve(j)
    assert time.monotonic() - started < 2 and len(j.requests[1].attempts) == 1
    assert j.requests[1].opened is None  # no attempt opens once the run has stopped


def test_an_interrupted_drain_leaves_no_journal_write_behind(certified_work, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from science.acquisition import retrieve as module

    class Impatient(ThreadPoolExecutor):
        def shutdown(self, wait=True, **options):
            super().shutdown(wait=False, **options)
            raise KeyboardInterrupt  # a second interrupt cuts the drain short

    monkeypatch.setattr(module, "ThreadPoolExecutor", Impatient)
    raw = plan("https://x.org/a", "https://x.org/b")
    j = Journal.create(certified_work, raw, AcquisitionBounds(min_interval_ms=0, max_in_flight=2), protected=())
    released = threading.Event()

    def hold(path):
        if path == "/b":
            raise RuntimeError("worker fault")
        assert released.wait(10)

    with pytest.raises(KeyboardInterrupt):
        Server(ThreadClock(), {"/a": [(200, b"a", {})], "/b": [(200, b"b", {})]}, hold).serve(j)
    released.set()
    until(lambda: not any(t.name.startswith("ThreadPoolExecutor") for t in threading.enumerate()))
    assert rows(j, "attempt-close") == [] and not list((j.path / "objects").iterdir())
    assert [r.state for r in Journal.open(certified_work, j.path.name).requests] == ["pending", "pending"]


class LateClock(ThreadClock):
    """A short wait overshoots its deadline, as a busy host's scheduler can, and does
    not end until another start has reserved its own slot behind it."""

    def __init__(self):
        super().__init__()
        self.waits = []

    def sleep(self, seconds):
        self.waits.append(seconds)
        if seconds < 1.5:
            until(lambda: len(self.waits) >= 2)
        super().sleep(seconds + (0.6 if seconds < 1.5 else 0))


def test_start_spacing_counts_from_the_actual_contact(certified_work):
    raw = plan("https://x.org/a", "https://x.org/b", "https://x.org/c")
    j = Journal.create(certified_work, raw, AcquisitionBounds(max_in_flight=3), protected=())
    overlap = threading.Barrier(3, timeout=10)
    server = Server(LateClock(), {f"/{n}": [(200, n.encode(), {})] for n in "abc"}, lambda _: overlap.wait())
    server.serve(j)
    starts = sorted(t for _, _, t in server.contacts)
    assert all(later - earlier >= 1 for earlier, later in zip(starts, starts[1:])), starts


def test_a_refused_first_hop_is_recorded_not_attempted(certified_work):
    j = Journal.create(certified_work, plan("https://x.org/a"), AcquisitionBounds(min_interval_ms=0), protected=())
    with locked_directory(j.path, "set-busy"):
        retrieve_set(j, seam=UrlSeam(lambda host, port: ["127.0.0.1"], lambda hop, timeout: pytest.fail("contacted")),
                     sleep=lambda seconds: None, stamp=lambda: "t")
    attempt, = j.requests[0].attempts
    assert (j.requests[0].state, attempt.outcome, attempt.failure) == ("failed", "not-attempted", "non-public-address")


def test_each_connection_gets_the_sets_own_timeout(certified_work):
    j = Journal.create(certified_work, RAW, AcquisitionBounds(timeout_seconds=7), protected=())
    timeouts = []

    def connect(hop, timeout):
        timeouts.append(timeout)
        return Connection(Response(200, b"ok", {}))

    with locked_directory(j.path, "set-busy"):
        retrieve_set(j, seam=UrlSeam(lambda host, port: ["1.1.1.1"], connect), sleep=lambda seconds: None)
    assert timeouts == [7]
