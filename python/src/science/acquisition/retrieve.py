"""Bounded retrieval into the locked set. The kernel owns every network hop."""

from __future__ import annotations

import hashlib
import math
import os
import re
import stat
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from beliefs.holdings.transport import (
    TRANSPORT_CATEGORIES, Failed, NotAttempted, ResumeResult, RetrievalBounds, Retrieved, UrlSeam, retrieve_resumable,
    url_seam,
)
from science.acquisition.journal import Journal, sync_dir
from science.acquisition.request import partial_row
from science.acquisition.traversal import Reconciliation
from science.acquisition.worker import worker_for
from science.refusal import Refusal, Refused
from science.stop import interrupts_held

__all__ = ["clean_work_files", "retrieve_set", "verified_members"]


_READ_BYTES = 64 * 1024  # what a reset partway through a read can lose
_RETRIED_REFUSALS = (408, 425, 429)
_LONGEST_WAIT = 365 * 86_400


def _now():
    return datetime.now(UTC)


def _stamp():
    return _now().isoformat()


def verified_members(journal: Journal):
    """Reopen and rehash committed objects before trusting any progress."""
    members = {}
    checked = {}
    for seq, request in enumerate(journal.requests, 1):
        if request.state != "fetched":
            continue
        path = journal.path / "objects" / request.digest.split(":")[1]
        if path not in checked:
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
                with os.fdopen(fd, "rb") as inp:
                    info = os.fstat(inp.fileno())
                    if not stat.S_ISREG(info.st_mode):
                        raise ValueError("not a regular file")
                    checked[path] = (info.st_size, "sha256:" + hashlib.file_digest(inp, "sha256").hexdigest())
            except (OSError, ValueError) as exc:
                raise Refused(Refusal("invalid-input", f"request {seq} cannot verify object {request.digest}")) from exc
        if checked[path] != (request.size, request.digest):
            raise Refused(Refusal("invalid-input", f"request {seq} has corrupt object {request.digest}"))
        members[request.seed.name] = path
    return members


def clean_work_files(journal, keep=()):
    """Drop owned working files except the objects and saved partials named in `keep`."""
    committed = set(keep)
    for directory, pattern in (("objects", r"[0-9a-f]{64}"), ("scratch", r"retrieve-[0-9]{8}T[0-9]{12}-[0-9]+")):
        parent = journal.path / directory
        for entry in parent.iterdir():
            if entry not in committed and re.fullmatch(pattern, entry.name) and stat.S_ISREG(entry.lstat().st_mode):
                entry.unlink()
        sync_dir(parent)


def _install(directory, result):
    destination = directory / result.digest.split(":")[1]
    with result.path.open("rb") as inp:
        os.fchmod(inp.fileno(), 0o400)
        os.fsync(inp.fileno())
    # Each new copy has just been read and hashed by the kernel.
    os.replace(result.path, destination)
    sync_dir(directory)


def _partial_paths(journal):
    return [journal.path / "scratch" / request.partial.name for request in journal.requests if request.partial]


def _interrupted(partial) -> dict:
    """The fields that close an attempt this run gave up, which is no failure of the server's."""
    return {"outcome": "interrupted", **({"partial": partial_row(partial)} if partial else {})}


def _sync_partial(path):
    with path.open("rb") as handle:
        os.fsync(handle.fileno())
    sync_dir(path.parent)


def _drop_superseded(path):
    path.unlink(missing_ok=True)


def _is_permanent(result: ResumeResult) -> bool:
    """A refusal another attempt would only repeat. After a refused range the transport drops
    the partial, so the next attempt asks for something else: the whole file."""
    outcome = result.outcome
    if not isinstance(outcome, Failed) or outcome.category != "status" or not 400 <= outcome.status < 500:
        return False
    return outcome.status not in _RETRIED_REFUSALS and not (outcome.status == 416 and result.ranged)


class _Cut(ConnectionError):
    """A body this run cut short. The transport handles it as a lost connection, so it saves
    what arrived."""


class _Contact:
    """One attempt's view of the wire: the hosts it reached, and whether the run cut its body."""

    def __init__(self, stop):
        self.stop = stop
        self.hosts = []
        self.cut = False


class _Response:
    """What the transport reads from a response, in small reads. Once the run is stopping
    the next read ends the body, unless all of it has already arrived."""

    def __init__(self, response, contact):
        self.status, self.headers, self.chunked = response.status, response.headers, response.chunked
        self.getheader, self.getheaders = response.getheader, response.getheaders
        self._read, self._contact = response.read, contact
        self._received, self._ended = 0, False

    def read(self, amount):
        if self._contact.stop.is_set() and not self._ended and str(self._received) != self.getheader("Content-Length"):
            self._contact.cut = True
            raise _Cut
        amount = min(amount, _READ_BYTES)
        chunk = self._read(amount)
        self._received += len(chunk)
        self._ended = len(chunk) < amount
        return chunk


class _Connection:
    def __init__(self, connection, contact):
        self.request, self.close = connection.request, connection.close
        self._getresponse, self._contact = connection.getresponse, contact

    def getresponse(self):
        return _Response(self._getresponse(), self._contact)


def retrieve_set(journal, *, seam=None, monotonic=time.monotonic, sleep=None, stamp=_stamp, now=_now):
    """The start/resume caller holds both nonblocking directory locks. Without `sleep`,
    waits end early when the run stops. A stopping run ends each transfer at its next read
    and records what arrived before the interrupt leaves this call."""
    members = verified_members(journal)
    with worker_for(journal.plan.source, journal.bounds.max_requests) as worker:
        expansion = Reconciliation(journal, worker) if worker else None
        if expansion:
            pending = expansion.replay(members)
            worker.sync()
            expansion.commit(pending)
        clean_work_files(journal, [*members.values(), *_partial_paths(journal)])
        _Run(journal, expansion, seam, monotonic, sleep, stamp, now).retrieve()


class _Stopped(Exception):
    """A paced start abandoned because the run is stopping."""


class _TooLate(Exception):
    """The next contact would come after the retry deadline, or its host asked for a longer
    wait than a run makes. The request ends for this run without that contact."""


class _Pacing:
    """Spacing between request starts per host, shared by every in-flight request.

    A start reserves its slot under the lock and waits without it. On waking it
    starts only if the host's Retry-After block has passed and a full interval has
    elapsed since the host's last actual contact; otherwise it reserves again. So
    a waiting start honours a Retry-After from any attempt, and a late waker cannot
    shorten the next start's spacing.

    A start that cannot happen by its deadline, or whose host is blocked for longer than
    `limit`, raises `_TooLate` instead of waiting. Spacing alone never does that to a
    request's first attempt, which has no deadline."""

    def __init__(self, transport, intervals, min_interval, limit, monotonic, sleep, stop):
        self.transport, self.intervals, self.min_interval, self.limit = transport, intervals, min_interval, limit
        self.monotonic, self.sleep, self.stop = monotonic, sleep, stop
        self.lock = threading.Lock()
        self.next_start = {}
        self.blocked = {}
        self.contacted = {}

    def _next(self, host):
        return max(self.monotonic(), self.next_start.get(host, 0), self.blocked.get(host, 0))

    def _defers(self, host):
        return self.blocked.get(host, 0) - self.monotonic() > self.limit

    def earliest(self, host):
        """When a start that asks now could contact `host`."""
        with self.lock:
            return self._next(host)

    def deferred(self, host):
        """Whether `host` asked for a longer wait than this run makes."""
        with self.lock:
            return self._defers(host)

    def _reserve(self, host, interval, deadline):
        slot = self._next(host)
        if slot > deadline or self._defers(host):
            raise _TooLate
        self.next_start[host] = slot + interval
        return slot

    def seam(self, contact, deadline):
        """A seam for one attempt, which notes each host it contacts on `contact`."""
        def connect(approved, timeout):
            host = approved.host
            interval = max(self.min_interval, float(self.intervals.get(host, 0)))
            with self.lock:
                slot = self._reserve(host, interval, deadline)
            while True:
                remaining = slot - self.monotonic()
                if remaining > 0:
                    self.sleep(remaining)
                if self.stop.is_set():
                    raise _Stopped
                with self.lock:
                    now = self.monotonic()
                    if now > deadline:
                        raise _TooLate
                    if now >= self.blocked.get(host, 0) and now >= self.contacted.get(host, now - interval) + interval:
                        self.contacted[host] = now
                        self.next_start[host] = max(self.next_start[host], now + interval)
                        break
                    slot = self._reserve(host, interval, deadline)
            contact.hosts.append(host)
            return _Connection(self.transport.connect(approved, timeout), contact)
        return UrlSeam(self.transport.resolve, connect)

    def block(self, host, seconds):
        with self.lock:
            self.blocked[host] = max(self.blocked.get(host, 0), self.monotonic() + seconds)


class _Retries:
    """One request's retry clock in this run. It starts at the first failure since the
    request made progress, so a healthy transfer never has a deadline."""

    def __init__(self, pacing, host, bounds):
        self.pacing, self.host, self.bounds = pacing, host, bounds
        self.deadline = math.inf
        self.delay = 0

    def out_of_time(self):
        """Whether contact now or at the host's next slot would come too late."""
        return self.pacing.deferred(self.host) or self.pacing.earliest(self.host) > self.deadline

    def failed(self, request, after, asked):
        """Note a failure that leaves `request` as `after`, whose server asked for a wait of
        `asked` seconds. Returns whether another attempt would miss the deadline."""
        now = self.pacing.monotonic()
        if self.deadline == math.inf or request.gains(after.partial):
            self.deadline = now + self.bounds.max_retry_seconds
        # For a positive integral millisecond base, 2**16 already exceeds the cap.
        backoff = min(60_000, self.bounds.backoff_ms * 2 ** min(after.failures - 1, 16)) / 1000
        self.delay = max(backoff, asked)
        return max(now + self.delay, self.pacing.earliest(self.host)) > self.deadline


class _Run:
    """One retrieval run. Up to `max_in_flight` workers fetch requests, dispatched in
    ascending `seq` order. Journal writes and the committed byte total share one lock.
    Expansion advances a contiguous cursor, so discovered requests take the same
    positions whatever order responses arrive in."""

    def __init__(self, journal, expansion, seam, monotonic, sleep, stamp, now):
        self.journal, self.expansion, self.stamp, self.now = journal, expansion, stamp, now
        self.stop = threading.Event()
        self.sleep = sleep if sleep is not None else self.stop.wait
        transport = seam if seam is not None else url_seam()
        self.pacing = _Pacing(transport, journal.plan.intervals, journal.bounds.min_interval_ms / 1000,
                              journal.bounds.max_retry_seconds, monotonic, self.sleep, self.stop)
        for host, until in journal.waits.items():
            remaining = (until - now()).total_seconds()
            if remaining > 0:
                self.pacing.block(host, min(remaining, _LONGEST_WAIT))
        self.lock = threading.Lock()
        self.closed = False  # set as the run unwinds; a worker still running writes nothing after it
        self.total = sum(r.size for r in journal.requests if r.state == "fetched")

    def retrieve(self):
        limit = self.journal.bounds.max_in_flight
        with self.journal.retrieving():
            try:
                self._dispatch(limit, ThreadPoolExecutor(max_workers=limit))
            finally:
                # A second interrupt can cut the drain short, and the marker and directory
                # locks go with this frame. Wait out any write in progress and refuse the rest.
                self.closed = True
                with self.lock:
                    pass

    def _dispatch(self, limit, executor):
        j = self.journal
        flying = {}
        dispatched = 0  # requests before this index have been dispatched or passed over
        cursor = 0  # requests before this index have been queued for expansion or expanded
        frontier = []
        with executor as pool:
            try:
                while True:
                    while len(flying) < limit and dispatched < len(j.requests):
                        dispatched += 1
                        with self.lock:
                            wanted = j.requests[dispatched - 1].state in ("pending", "failed")
                        if wanted:
                            with interrupts_held():  # the pool would not wait for a thread it had just begun
                                flying[pool.submit(self._fetch, dispatched)] = dispatched
                    cursor = self._advance(cursor, dispatched, set(flying.values()), frontier)
                    if frontier and (len(frontier) == 128 or cursor == len(j.requests)):
                        planned = self.expansion.stage(frontier)
                        self.expansion.worker.sync()
                        with self.lock:
                            self.expansion.commit(planned)
                        frontier.clear()
                        continue
                    if not flying:
                        if dispatched == len(j.requests):
                            return
                        continue
                    # Untimed, this would sleep through a stop signal that arrives without waking this thread.
                    done, _ = wait(flying, timeout=1, return_when=FIRST_COMPLETED)
                    for future in done:
                        del flying[future]
                        future.result()
            except BaseException:
                self.stop.set()
                raise

    def _advance(self, cursor, dispatched, flying, frontier):
        """Move past settled requests in order, queueing fetched responses for expansion."""
        j = self.journal
        with self.lock:
            while cursor < dispatched and cursor + 1 not in flying and len(frontier) < 128:
                cursor += 1
                request = j.requests[cursor - 1]
                if request.state == "fetched" and not request.expanded:
                    if self.expansion:
                        frontier.append((cursor, j.path / "objects" / request.digest.split(":")[1]))
                    else:
                        j.append("expanded", seq=cursor)
        return cursor

    def _fetch(self, seq):
        """Attempt one request until it leaves pending, the run stops, or its next contact
        would come too late for this run. A failed request starts one new budget."""
        j, policy = self.journal, self.journal.bounds
        retries = _Retries(self.pacing, urlsplit(j.requests[seq - 1].seed.url.url).hostname, policy)
        while True:
            with self.lock:
                # The run sets stop before it closes, so this also refuses a closed run.
                if self.stop.is_set() or retries.out_of_time():
                    return
                if j.requests[seq - 1].state == "failed":
                    j.append("budget-renewed", seq=seq)
                j.append("attempt-open", seq=seq, started_at=self.stamp())
                request = j.requests[seq - 1]
                bound = min(policy.max_response_bytes, policy.max_total_bytes - self.total)
            contact, held, scratch = _Contact(self.stop), request.partial, j.path / "scratch"
            try:
                result = retrieve_resumable(request.seed.url, RetrievalBounds(policy.timeout_seconds, bound, 5),
                                            self.pacing.seam(contact, retries.deadline), scratch, partial=held)
            except (_Stopped, _TooLate):
                with self.lock:
                    if not self.closed:
                        j.append("attempt-close", seq=seq, **_interrupted(held))
                return
            outcome = result.outcome
            fresh = scratch / result.partial.name if result.partial and result.partial != held else None
            if fresh:
                _sync_partial(fresh)
            asked, wait_row = 0, {}
            if isinstance(outcome, Failed) and outcome.retry_after is not None:
                asked = min(outcome.retry_after, _LONGEST_WAIT)
                self.pacing.block(contact.hosts[-1], asked)
                until = self.now() + timedelta(seconds=asked)
                wait_row["wait"] = {"host": contact.hosts[-1], "until": until.isoformat()}
            with self.lock:
                if self.closed:
                    if isinstance(outcome, Retrieved):
                        outcome.path.unlink()
                    elif fresh:
                        fresh.unlink()
                    return
                if contact.cut:
                    close = _interrupted(result.partial)
                else:
                    close = {"completed_at": self.stamp(), **self._close(request, result)}
                if close["outcome"] in ("failed", "not-attempted"):
                    failed = request.transition("attempt-close", close, policy.attempts)
                    if retries.failed(request, failed, asked) and failed.stop != "refused":
                        close["stop"] = "retry-time"
                j.append("attempt-close", seq=seq, **close, **wait_row)
                after = j.requests[seq - 1]
                if held and held != after.partial:
                    _drop_superseded(scratch / held.name)
            if after.state != "pending":
                return
            self.sleep(retries.delay)

    def _close(self, request, attempt: ResumeResult) -> dict:
        """The attempt-close fields; installs a fetched object. Called under the lock."""
        close = {}
        result, partial = attempt.outcome, attempt.partial
        if isinstance(result, Retrieved):
            close["status"] = result.status
            close["headers"] = dict(result.headers)
            if request.seed.expected is not None and result.digest != request.seed.expected:
                result.path.unlink()
                close.update(outcome="failed", failure="expected-mismatch")
            elif self.total + result.size > self.journal.bounds.max_total_bytes:
                # Another response committed while this one streamed under the older bound.
                result.path.unlink()
                close.update(outcome="failed", failure="byte-bound")
            else:
                _install(self.journal.path / "objects", result)
                close.update(outcome="fetched", digest=result.digest, size=result.size)
                self.total += result.size
        elif isinstance(result, NotAttempted):
            close.update(outcome="not-attempted", failure=result.reason)
        else:
            close.update(outcome="failed", failure=result.category)
            if result.status is not None:
                close["status"] = result.status
            if result.refusal is not None:
                close["redirect_refusal"] = result.refusal
            if _is_permanent(attempt):
                close["stop"] = "refused"
            if result.status is None and result.category in TRANSPORT_CATEGORIES:
                partial = request.partial  # no response contradicted it, though the transport may not return it
        if partial is not None:
            close["partial"] = partial_row(partial)
        return close
