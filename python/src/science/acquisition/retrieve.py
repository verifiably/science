"""Bounded retrieval into the locked set. The kernel owns every network hop."""

from __future__ import annotations

import hashlib
import os
import re
import stat
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from datetime import UTC, datetime

from beliefs.holdings.transport import (
    TRANSPORT_CATEGORIES, Failed, NotAttempted, ResumeResult, RetrievalBounds, Retrieved, UrlSeam, retrieve_resumable,
    url_seam,
)
from science.acquisition.journal import Journal, sync_dir
from science.acquisition.request import partial_row
from science.acquisition.traversal import Reconciliation
from science.acquisition.worker import worker_for
from science.refusal import Refusal, Refused

__all__ = ["clean_work_files", "retrieve_set", "verified_members"]


_READ_BYTES = 64 * 1024  # what a reset partway through a read can lose
_RETRIED_REFUSALS = (408, 425, 429)


def _stamp():
    return datetime.now(UTC).isoformat()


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


class _Response:
    """What the transport reads from a response, with each body read kept small."""

    def __init__(self, response):
        self.status, self.headers, self.chunked = response.status, response.headers, response.chunked
        self.getheader, self.getheaders = response.getheader, response.getheaders
        self._read = response.read

    def read(self, amount):
        return self._read(min(amount, _READ_BYTES))


class _Connection:
    def __init__(self, connection):
        self.request, self.close = connection.request, connection.close
        self._getresponse = connection.getresponse

    def getresponse(self):
        return _Response(self._getresponse())


def retrieve_set(journal, *, seam=None, monotonic=time.monotonic, sleep=None, stamp=_stamp):
    """The start/resume caller holds both nonblocking directory locks. Without `sleep`,
    waits end early when the run stops, so an interrupt drains promptly."""
    members = verified_members(journal)
    with worker_for(journal.plan.source, journal.bounds.max_requests) as worker:
        expansion = Reconciliation(journal, worker) if worker else None
        if expansion:
            pending = expansion.replay(members)
            worker.sync()
            expansion.commit(pending)
        clean_work_files(journal, [*members.values(), *_partial_paths(journal)])
        _Run(journal, expansion, seam, monotonic, sleep, stamp).retrieve()


class _Stopped(Exception):
    """A paced start abandoned because the run is stopping; its attempt stays open."""


class _Pacing:
    """Spacing between request starts per host, shared by every in-flight request.

    A start reserves its slot under the lock and waits without it. On waking it
    starts only if the host's Retry-After block has passed and a full interval has
    elapsed since the host's last actual contact; otherwise it reserves again. So
    a waiting start honours a Retry-After from any attempt, and a late waker cannot
    shorten the next start's spacing."""

    def __init__(self, transport, intervals, min_interval, monotonic, sleep, stop):
        self.transport, self.intervals, self.min_interval = transport, intervals, min_interval
        self.monotonic, self.sleep, self.stop = monotonic, sleep, stop
        self.lock = threading.Lock()
        self.next_start = {}
        self.blocked = {}
        self.contacted = {}

    def _reserve(self, host, interval):
        slot = max(self.monotonic(), self.next_start.get(host, 0), self.blocked.get(host, 0))
        self.next_start[host] = slot + interval
        return slot

    def seam(self, answering):
        """A seam for one attempt, which appends each host it contacts to `answering`."""
        def connect(approved, timeout):
            host = approved.host
            interval = max(self.min_interval, float(self.intervals.get(host, 0)))
            with self.lock:
                slot = self._reserve(host, interval)
            while True:
                remaining = slot - self.monotonic()
                if remaining > 0:
                    self.sleep(remaining)
                if self.stop.is_set():
                    raise _Stopped
                with self.lock:
                    now = self.monotonic()
                    if now >= self.blocked.get(host, 0) and now >= self.contacted.get(host, now - interval) + interval:
                        self.contacted[host] = now
                        self.next_start[host] = max(self.next_start[host], now + interval)
                        break
                    slot = self._reserve(host, interval)
            answering.append(host)
            return _Connection(self.transport.connect(approved, timeout))
        return UrlSeam(self.transport.resolve, connect)

    def block(self, host, seconds):
        with self.lock:
            self.blocked[host] = max(self.blocked.get(host, 0), self.monotonic() + seconds)


class _Run:
    """One retrieval run. Up to `max_in_flight` workers fetch requests, dispatched in
    ascending `seq` order. Journal writes and the committed byte total share one lock.
    Expansion advances a contiguous cursor, so discovered requests take the same
    positions whatever order responses arrive in."""

    def __init__(self, journal, expansion, seam, monotonic, sleep, stamp):
        self.journal, self.expansion, self.stamp = journal, expansion, stamp
        self.stop = threading.Event()
        self.sleep = sleep if sleep is not None else self.stop.wait
        transport = seam if seam is not None else url_seam()
        self.pacing = _Pacing(transport, journal.plan.intervals, journal.bounds.min_interval_ms / 1000,
                              monotonic, self.sleep, self.stop)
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
                            if j.requests[dispatched - 1].state == "failed":
                                j.append("budget-renewed", seq=dispatched)
                            pending = j.requests[dispatched - 1].state == "pending"
                        if pending:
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
                    done, _ = wait(flying, return_when=FIRST_COMPLETED)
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
        """Attempt one request until it leaves pending or the run stops."""
        j, policy = self.journal, self.journal.bounds
        while True:
            with self.lock:
                # The run sets stop before it closes, so this also refuses a closed run.
                if self.stop.is_set():
                    return
                request = j.requests[seq - 1]
                j.append("attempt-open", seq=seq, started_at=self.stamp())
                bound = min(policy.max_response_bytes, policy.max_total_bytes - self.total)
            answering, held, scratch = [], request.partial, j.path / "scratch"
            try:
                result = retrieve_resumable(request.seed.url, RetrievalBounds(policy.timeout_seconds, bound, 5),
                                            self.pacing.seam(answering), scratch, partial=held)
            except _Stopped:
                return
            outcome = result.outcome
            fresh = scratch / result.partial.name if result.partial and result.partial != held else None
            if fresh:
                _sync_partial(fresh)
            retry_after = 0
            if isinstance(outcome, Failed) and outcome.retry_after is not None:
                retry_after = outcome.retry_after
                self.pacing.block(answering[-1], retry_after)
            with self.lock:
                if self.closed:
                    if isinstance(outcome, Retrieved):
                        outcome.path.unlink()
                    elif fresh:
                        fresh.unlink()
                    return
                j.append("attempt-close", seq=seq, completed_at=self.stamp(), **self._close(request, result))
                after = j.requests[seq - 1]
                if held and held != after.partial:
                    _drop_superseded(scratch / held.name)
            if after.state != "pending":
                return
            # For a positive integral millisecond base, 2**16 already exceeds the cap.
            delay_ms = min(60_000, policy.backoff_ms * 2 ** min(after.failures - 1, 16))
            self.sleep(max(delay_ms / 1000, retry_after))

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
