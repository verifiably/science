"""The sharing registry: pins (adopted corpora), provider bindings and adopted roots."""
from __future__ import annotations

import fcntl
import json
import os
import re
import shutil
import tempfile
import threading
from collections import defaultdict
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field, replace
from itertools import groupby
from pathlib import Path
from typing import Literal

from beliefs.session.ledger import (
    ArtifactLine,
    ConfirmationLine,
    LedgerEmpty,
    LedgerMissing,
    LedgerReader,
    LedgerUnreadable,
    SharingEvent,
    SharingLine,
    read_ledger_evidence,
    require_hex,
)

from science.evidence import EvidenceMissing, EvidenceStore
from science.side_artifacts import ArtifactInvalid, Envelope, decode

__all__ = [
    "Export", "FetchRecord", "Follow", "Observation", "Pin", "PinSource", "ProviderBinding", "ProviderPair",
    "SharingLedgerUnreadable", "SharingRegistry", "SharingRegistryMalformed", "SharingRegistryStale",
    "SharingReplayRefused", "active_followed_artifacts", "follow_receipts", "read_followed_artifact",
    "lags_kernel", "rebuild_pairs", "replay", "sharing_events", "sharing_lines",
]

_VERSION = 1
_ID_RE = re.compile(r"[0-9a-f]{32}")
STATE_ORDER = ("fetched", "admitted", "mounted", "retired")
_SOURCE_KINDS = ("provider", "catalog")


@dataclass(frozen=True)
class PinSource:
    kind: Literal["provider", "catalog"]
    # The bound location URL, or the catalog artifact identity.
    reference: str

    @classmethod
    def parse(cls, text: str) -> PinSource | None:
        if text == "":
            return None
        kind, sep, reference = text.partition(":")
        if not sep or kind not in _SOURCE_KINDS or not reference:
            raise ValueError(f"not a pin source: {text!r}")
        return cls(kind, reference)  # type: ignore[arg-type]

    def render(self) -> str:
        return f"{self.kind}:{self.reference}"


@dataclass(frozen=True)
class FetchRecord:
    location: str
    at: str
    # restore's LogReport.outcome
    verdict: str


@dataclass(frozen=True)
class ProviderPair:
    location: str
    bound_since: str | None
    confirmed_at: str | None
    via: tuple[str, ...] = ()
    upstream: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class ProviderBinding:
    world: str
    pairs: tuple[ProviderPair, ...]

    @property
    def locations(self) -> tuple[str, ...]:
        return tuple(pair.location for pair in self.pairs)

    @property
    def confirmed_locations(self) -> tuple[str, ...]:
        return tuple(pair.location for pair in self.pairs if pair.confirmed_at is not None)


@dataclass(frozen=True)
class Observation:
    location: str
    at: str
    verdict: str
    session: str
    position: int


@dataclass(frozen=True)
class Follow:
    location: str
    kind: str
    sha256: str
    size: int
    predecessor: str | None
    at: str
    session: str
    position: int
    invocation: str


@dataclass(frozen=True)
class Export:
    token: str
    kind: str
    sha256: str
    size: int
    location: str
    predecessor: str | None
    prepared_at: str
    completed_at: str | None = None


@dataclass(frozen=True)
class Pin:
    corpus_id: str
    marker: str
    artifact: str
    world: str
    view: str
    source: PinSource | None
    fetch: FetchRecord
    state: Literal["fetched", "admitted", "mounted", "retired"]

    def origin_confirmed(self, bindings: Mapping[str, ProviderBinding]) -> bool:
        if self.source is None or self.source.kind != "provider":
            return False
        binding = bindings.get(self.world)
        return binding is not None and self.source.reference in binding.confirmed_locations


def lags_kernel(pin: Pin, kernel) -> bool:
    """Whether `pin` is short of `mounted` while the kernel's registry (`World.registry()`) admits its corpus:
    an admission that completed before its pin was marked. The kernel is the truth about admission, live or
    not, so `adopt` reconciles exactly these pins and `show` reports them as the same recoverable condition."""
    return pin.state in ("fetched", "admitted") and any(
        admission.corpus_id == pin.corpus_id for admission in kernel.admissions)


class SharingRegistryMalformed(Exception):
    def __init__(self, entry: str, reason: str) -> None:
        super().__init__(f"{entry}: {reason}")
        self.entry = entry
        self.reason = reason


class SharingRegistryStale(ValueError):
    """The projection must finish upgrading before it can authorize a read."""


class SharingReplayRefused(ValueError):
    def __init__(self, invocation: str, subject: str, reason: str) -> None:
        super().__init__(f"{invocation}: {subject}: {reason}")
        self.invocation, self.subject, self.reason = invocation, subject, reason


class SharingLedgerUnreadable(SharingReplayRefused):
    """An unreadable session might hold sharing evidence the replay cannot omit."""

    def __init__(self, session_id: str, error: str) -> None:
        self.session_id, self.error = session_id, error
        super().__init__(session_id, "ledger unreadable", error)


def _require(condition: bool, reason: str) -> None:
    if not condition:
        raise ValueError(reason)


def _text(data: dict, key: str) -> str:
    value = data.get(key)
    _require(isinstance(value, str), f"{key} must be a string")
    return value


def _pin_from(data: object) -> Pin:
    _require(isinstance(data, dict), "not a JSON object")
    _require(data.get("version") == _VERSION, f"unsupported version {data.get('version')!r}")
    corpus_id, world = _text(data, "corpus_id"), _text(data, "world")
    _require(_ID_RE.fullmatch(corpus_id) is not None, "corpus_id must be 32 lowercase hex digits")
    _require(_ID_RE.fullmatch(world) is not None, "world must be 32 lowercase hex digits")
    state = _text(data, "state")
    _require(state in STATE_ORDER, f"unknown state {state!r}")
    fetch = data.get("fetch")
    _require(isinstance(fetch, dict), "fetch must be an object")
    return Pin(
        corpus_id, _text(data, "marker"), _text(data, "artifact"), world, _text(data, "view"),
        PinSource.parse(_text(data, "source")),
        FetchRecord(_text(fetch, "location"), _text(fetch, "at"), _text(fetch, "verdict")),
        state,  # type: ignore[arg-type]
    )


def _pin_to(pin: Pin) -> dict:
    return {
        "version": _VERSION, "corpus_id": pin.corpus_id, "marker": pin.marker,
        "artifact": pin.artifact, "world": pin.world, "view": pin.view,
        "source": pin.source.render() if pin.source else "",
        "fetch": {"location": pin.fetch.location, "at": pin.fetch.at, "verdict": pin.fetch.verdict},
        "state": pin.state,
    }


def _projection_rows(data: object) -> tuple[str, list]:
    _require(type(data) is dict and type(data.get("version")) is int and data["version"] == _VERSION,
             "expected a version 1 provider projection")
    world = _text(data, "world")
    _require(_ID_RE.fullmatch(world) is not None, "world must be 32 lowercase hex digits")
    rows = data.get("pairs")
    _require(type(rows) is list, "pairs must be a list")
    return world, rows


def _confirmed_from(data: object) -> tuple[str, tuple[ProviderPair, ...]]:
    world, rows = _projection_rows(data)
    pairs = []
    for row in rows:
        _require(type(row) is dict, "pair must be an object")
        pairs.append(ProviderPair(_text(row, "location"), _text(row, "bound_since"), _text(row, "confirmed_at")))
    return world, tuple(pairs)


def _candidates_from(data: object) -> tuple[str, tuple[ProviderPair, ...]]:
    world, rows = _projection_rows(data)
    pairs = []
    for row in rows:
        _require(type(row) is dict, "candidate must be an object")
        via, upstream = row.get("via"), row.get("upstream")
        _require(type(via) is list and all(type(digest) is str for digest in via), "candidate via must name digests")
        _require(type(upstream) is list and all(type(pair) is list and len(pair) == 2
                  and all(type(digest) is str for digest in pair) for pair in upstream),
                 "candidate upstream must name pairs of digests")
        pairs.append(ProviderPair(_text(row, "location"), None, None, tuple(via), tuple(map(tuple, upstream))))
    return world, tuple(pairs)


def _fsync_directory(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _write_json(path: Path, data: object) -> bool:
    """Replace changed JSON atomically and sync the file and directory entries."""
    body = (json.dumps(data, sort_keys=True, indent=2) + "\n").encode("utf-8")
    try:
        if path.read_bytes() == body:
            return False
    except FileNotFoundError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temp = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(body)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
        _fsync_directory(path.parent)
        _fsync_directory(path.parent.parent)
    finally:
        Path(temp).unlink(missing_ok=True)
    return True


def _json_paths(folder: Path) -> tuple[Path, ...]:
    try:
        with os.scandir(folder) as entries:
            return tuple(sorted(Path(entry.path) for entry in entries if entry.name.endswith(".json")))
    except FileNotFoundError:
        return ()


def _remove_stale(folder: Path, keep: set[str]) -> bool:
    stale = [path for path in _json_paths(folder) if path.stem not in keep]
    for path in stale:
        path.unlink()
    if stale:
        _fsync_directory(folder)
    return bool(stale)


def _write_optional_projection(path: Path, data: list | dict) -> bool:
    if data:
        return _write_json(path, data)
    try:
        path.unlink()
    except FileNotFoundError:
        return False
    _fsync_directory(path.parent)
    return True


@dataclass
class _RegistryLock:
    guard: threading.RLock = field(default_factory=threading.RLock)
    held: bool = False


_LOCKS: dict[tuple[int, Path], _RegistryLock] = {}
_PROJECTION_DIRS = ("providers", "pins", "pairs", "history", "candidates")


class SharingRegistry:
    """Replayable evidence projections and the local copies they refer to."""

    def __init__(self, root: Path) -> None:
        self._root = Path(root)

    @contextmanager
    def locked(self) -> Iterator[None]:
        root = self._root.resolve()
        lock = _LOCKS.setdefault((os.getpid(), root), _RegistryLock())
        with lock.guard:
            if lock.held:
                yield
                return
            root.mkdir(parents=True, exist_ok=True)
            with (root / ".lock").open("a") as handle:
                fcntl.flock(handle, fcntl.LOCK_EX)
                lock.held = True
                try:
                    yield
                finally:
                    lock.held = False
                    fcntl.flock(handle, fcntl.LOCK_UN)

    @property
    def _marker(self) -> Path:
        return self._root / "projection.v2"

    def _ready(self) -> bool:
        if self._marker.is_file():
            return True
        if (any(_json_paths(self._root / name) for name in _PROJECTION_DIRS)
                or any((self._root / name).exists() for name in ("follows.json", "exports.json"))):
            raise SharingRegistryStale(f"{self._root}: sharing projections need a ledger rebuild")
        return False

    def _read_json(self, path: Path, parse):
        try:
            return parse(json.loads(path.read_bytes()))
        except (ValueError, TypeError, KeyError) as error:
            raise SharingRegistryMalformed(str(path.relative_to(self._root)), str(error)) from error

    def _read_all(self, directory: str, parse) -> list:
        return [self._read_json(path, parse) for path in _json_paths(self._root / directory)]

    def pins(self) -> tuple[Pin, ...]:
        if not self._ready():
            return ()
        return tuple(sorted(self._read_all("pins", _pin_from), key=lambda pin: pin.corpus_id))

    def pin(self, corpus_id: str) -> Pin | None:
        return next((pin for pin in self.pins() if pin.corpus_id == corpus_id), None)

    def write_pin(self, pin: Pin) -> bool:
        return _write_json(self._root / "pins" / f"{pin.corpus_id}.json", _pin_to(pin))

    def bindings(self) -> dict[str, ProviderBinding]:
        if not self._ready():
            return {}
        pairs = dict(self._read_all("pairs", _confirmed_from))
        candidates = dict(self._read_all("candidates", _candidates_from))
        result = {}
        for world in sorted(pairs.keys() | candidates.keys()):
            joined = {pair.location: pair for pair in candidates.get(world, ())}
            for pair in pairs.get(world, ()):
                candidate = joined.get(pair.location)
                joined[pair.location] = pair if candidate is None else replace(pair, via=candidate.via, upstream=candidate.upstream)
            result[world] = ProviderBinding(world, tuple(joined[location] for location in sorted(joined)))
        return result

    def follows(self) -> tuple[Follow, ...]:
        path = self._root / "follows.json"
        if not self._ready():
            return ()
        try:
            return self._read_json(path, lambda rows: tuple(Follow(**row) for row in rows))
        except FileNotFoundError:
            return ()

    def active_follows(self, operations_root: Path) -> tuple[Follow, ...]:
        return tuple(receipt for receipt, _ in _active_artifacts(EvidenceStore(operations_root), self.follows()))

    def _exports(self) -> tuple[Export, ...]:
        path = self._root / "exports.json"
        if not self._ready():
            return ()
        try:
            return self._read_json(path, lambda rows: tuple(Export(token, **row) for token, row in _mapping(rows).items()))
        except FileNotFoundError:
            return ()

    def export(self, token: str) -> Export | None:
        return next((item for item in self._exports() if item.token == token), None)

    def unfinished_exports(self, location: str) -> tuple[Export, ...]:
        return tuple(item for item in self._exports() if item.location == location and item.completed_at is None)

    def pin_observations(self, corpus: str) -> tuple[Observation, ...]:
        if not self._ready():
            return ()
        path = self._root / "history" / f"{require_hex(corpus, 32, 'corpus')}.json"
        try:
            return self._read_json(path, lambda data: tuple(
                Observation(**row) for field in ("fetches", "confirmations") for row in data[field]
            ))
        except FileNotFoundError:
            return ()

    def pin_confirmation(self, corpus: str) -> Observation | None:
        if not self._ready():
            return None
        path = self._root / "history" / f"{require_hex(corpus, 32, 'corpus')}.json"
        try:
            observations = self._read_json(path, lambda data: tuple(Observation(**row) for row in data["confirmations"]))
        except FileNotFoundError:
            return None
        return observations[0] if observations else None

    def strongest_source(self, pin: Pin) -> PinSource | None:
        confirmation = self.pin_confirmation(pin.corpus_id)
        return pin.source if confirmation is None else PinSource("provider", confirmation.location)

    def root_for(self, corpus_id: str) -> Path:
        return self._root / "roots" / corpus_id

    def head_artifact_for(self, corpus_id: str) -> Path:
        return self._root / "roots" / f"{corpus_id}.head-artifact.v1"

    def scratch(self, token: str) -> Path:
        return self._root / "scratch" / token

    def mounted_roots(self) -> tuple[Path, ...]:
        return tuple(self.root_for(pin.corpus_id) for pin in self.pins() if pin.state == "mounted")


def _mapping(value: object) -> dict:
    _require(type(value) is dict, "expected a JSON object")
    return value


@dataclass(frozen=True)
class _Event:
    session: str
    position: int
    line: SharingEvent

    @property
    def invocation(self) -> str:
        return f"{self.session}:{self.line.invocation}"

    def refuse(self, reason: str) -> SharingReplayRefused:
        subject = self.line.sha256 if isinstance(self.line, ArtifactLine) else self.line.corpus
        return SharingReplayRefused(self.invocation, subject, reason)


def _events(operations_root: Path) -> tuple[_Event, ...]:
    sessions = Path(operations_root) / "sessions"
    if not sessions.is_dir():
        return ()
    ordered = []
    for directory in sorted(entry for entry in sessions.iterdir() if entry.is_dir()):
        evidence = read_ledger_evidence(operations_root, directory.name)
        if isinstance(evidence, (LedgerMissing, LedgerEmpty)):
            continue  # Interrupted creation cannot have committed an event.
        if isinstance(evidence, LedgerUnreadable):
            raise SharingLedgerUnreadable(evidence.session_id, evidence.error)
        if not isinstance(evidence, LedgerReader):
            raise TypeError(f"unknown ledger evidence from the kernel: {evidence!r}")
        ordered.extend(_Event(directory.name, position, line) for position, line in enumerate(evidence.sharing_events()))
    return tuple(sorted(ordered, key=lambda event: (event.line.at, event.session, event.position)))


def _followed_receipts(events: tuple[_Event, ...]) -> Iterator[Follow]:
    for event in events:
        line = event.line
        if isinstance(line, ArtifactLine) and line.transition == "followed":
            yield Follow(line.location, line.kind, line.sha256, line.size, line.predecessor,
                         line.at, event.session, event.position, line.invocation)


def follow_receipts(operations_root: Path, kind: str, sha256: str | None = None) -> tuple[Follow, ...]:
    """Read committed receipts even when their disposable projection was interrupted."""
    return tuple(
        receipt for receipt in _followed_receipts(_events(operations_root))
        if receipt.kind == kind and (sha256 is None or receipt.sha256 == sha256)
    )


def read_followed_artifact(store: EvidenceStore, receipt: Follow) -> Envelope:
    try:
        envelope = decode(store.read(receipt.sha256, receipt.size), kind=receipt.kind)
        if envelope.predecessor != receipt.predecessor:
            raise ArtifactInvalid("predecessor differs from the followed evidence")
    except (OSError, ValueError) as error:
        raise SharingReplayRefused(f"{receipt.session}:{receipt.invocation}", receipt.sha256, str(error)) from error
    return envelope


def _active_artifacts(store: EvidenceStore, receipts: tuple[Follow, ...]) -> tuple[tuple[Follow, Envelope], ...]:
    artifacts = tuple((receipt, read_followed_artifact(store, receipt)) for receipt in receipts)
    superseded = {(receipt.location, receipt.kind, envelope.author, envelope.predecessor)
                  for receipt, envelope in artifacts}
    return tuple((receipt, envelope) for receipt, envelope in artifacts
                 if (receipt.location, receipt.kind, envelope.author, receipt.sha256) not in superseded)


def active_followed_artifacts(operations_root: Path, kind: str) -> tuple[tuple[Follow, Envelope], ...]:
    """Materialize active receipts of the requested kind without writing a projection."""
    return _active_artifacts(EvidenceStore(operations_root), follow_receipts(operations_root, kind))


def sharing_events(operations_root: Path) -> tuple[SharingEvent, ...]:
    return tuple(event.line for event in _events(operations_root))


def sharing_lines(operations_root: Path) -> tuple[SharingLine, ...]:
    """The historical sharing line subsequence used by supersession."""
    return tuple(line for line in sharing_events(operations_root) if isinstance(line, SharingLine))


def _fold(events: Iterator[_Event], apply: Callable[[_Event], str | None]) -> tuple[SharingEvent, ...]:
    """Defer only missing positive prerequisites within one equal-time group."""
    applied = []
    for _, at in groupby(events, key=lambda event: event.line.at):
        pending: list[tuple[_Event, str]] = []
        for event in at:
            wait_for = apply(event)
            if wait_for is not None:
                pending.append((event, wait_for))
                continue
            applied.append(event.line)
            while pending:
                for i, (waiting, _) in enumerate(pending):
                    if apply(waiting) is None:
                        applied.append(waiting.line)
                        del pending[i]
                        break
                else:
                    break
        if pending:
            event, reason = pending[0]
            raise event.refuse(reason)
    return tuple(applied)


class _PinReplay:
    def __init__(self) -> None:
        self.pins: dict[str, Pin] = {}
        self.pairs: dict[str, dict[str, ProviderPair]] = defaultdict(dict)
        self.fetches: dict[str, list[Observation]] = defaultdict(list)
        self.confirmations: dict[str, list[Observation]] = defaultdict(list)

    def apply(self, event: _Event) -> str | None:
        line = event.line
        assert isinstance(line, (SharingLine, ConfirmationLine))
        if isinstance(line, ConfirmationLine):
            pin = self.pins.get(line.corpus)
            if pin is None or not self.fetches.get(line.corpus):
                return "confirmation has no fetched pin"
            self._require_pin_identity(event, pin)
            if line.location not in self.pairs.get(line.world, {}):
                return f"confirmation has no bound world/location pair at {line.location}"
            self.confirmations[line.corpus].append(self._observation(event))
            return None
        if line.transition == "bound":
            self.pairs[line.world].setdefault(line.location, ProviderPair(line.location, line.at, line.at))
            return None
        return self._apply_pin(event, line)

    @staticmethod
    def _observation(event: _Event) -> Observation:
        line = event.line
        assert isinstance(line, (SharingLine, ConfirmationLine))
        return Observation(line.location, line.at, line.verdict, event.session, event.position)

    @staticmethod
    def _require_pin_identity(event: _Event, pin: Pin) -> None:
        for field in ("artifact", "marker", "world", "view"):
            if getattr(pin, field) != getattr(event.line, field):
                raise event.refuse(f"sharing evidence disagrees with its pinned {field}")

    def _apply_pin(self, event: _Event, line: SharingLine) -> str | None:
        try:
            index = STATE_ORDER.index(line.transition)
            source = PinSource.parse(line.source)
        except ValueError as error:
            raise event.refuse(str(error)) from error
        pin = self.pins.get(line.corpus)
        fetched = line.transition == "fetched"
        observation = FetchRecord(line.location, line.at, line.verdict)
        if pin is None:
            pin = Pin(line.corpus, line.marker, line.artifact, line.world, line.view, source,
                      observation, line.transition)
        else:
            self._require_pin_identity(event, pin)
            if source is not None and pin.source is not None and source != pin.source:
                raise event.refuse("sharing evidence disagrees with its pinned source")
            if (not fetched and line.location != pin.fetch.location
                    and not any(item.location == line.location for item in self.fetches.get(line.corpus, ()))):
                return "sharing evidence disagrees with its pinned location"
            state = STATE_ORDER[max(index, STATE_ORDER.index(pin.state))]
            original_fetch = observation if fetched and not self.fetches.get(line.corpus) else pin.fetch
            pin = replace(pin, state=state, source=pin.source or source, fetch=original_fetch)
        self.pins[line.corpus] = pin
        if fetched:
            self.fetches[line.corpus].append(self._observation(event))
        return None

    def write(self, registry: SharingRegistry, *, write_pins: bool) -> bool:
        root = registry._root
        changed = False
        for world, pairs in sorted(self.pairs.items()):
            rows = [{"location": pair.location, "bound_since": pair.bound_since, "confirmed_at": pair.confirmed_at}
                    for _, pair in sorted(pairs.items())]
            changed |= _write_json(root / "pairs" / f"{world}.json", {"version": 1, "world": world, "pairs": rows})
        histories = self.fetches.keys() | self.confirmations.keys()
        for corpus in sorted(histories):
            changed |= _write_json(root / "history" / f"{corpus}.json", {
                "fetches": [asdict(item) for item in self.fetches.get(corpus, ())],
                "confirmations": [asdict(item) for item in self.confirmations.get(corpus, ())],
            })
        if write_pins:
            for pin in self.pins.values():
                changed |= registry.write_pin(pin)
            changed |= _remove_stale(root / "pins", set(self.pins))
        changed |= _remove_stale(root / "pairs", set(self.pairs))
        changed |= _remove_stale(root / "history", histories)
        return changed


@dataclass
class _Candidate:
    via: set[str] = field(default_factory=set)
    upstream: set[tuple[str, str]] = field(default_factory=set)


class _ArtifactReplay:
    def __init__(self, store: EvidenceStore, followed: Iterator[Follow]) -> None:
        self.store = store
        self.follows = tuple(followed)
        self.followed: dict[tuple[str, str], list[Follow]] = defaultdict(list)
        for receipt in self.follows:
            self.followed[(receipt.kind, receipt.sha256)].append(receipt)
        self.exports: dict[str, Export] = {}
        self.candidates: dict[str, dict[str, _Candidate]] = defaultdict(lambda: defaultdict(_Candidate))

    def apply(self, event: _Event) -> str | None:
        line = event.line
        assert isinstance(line, ArtifactLine)
        if line.transition == "completed" and line.prepared not in self.exports:
            return f"completion has no preparation {line.prepared}"
        try:
            if line.transition == "completed":
                self._complete(line)
                return None
            self.store.stat(line.sha256, line.size)
            if line.transition == "prepared":
                if event.invocation in self.exports:
                    raise ValueError("invocation has more than one export preparation")
                self.exports[event.invocation] = Export(event.invocation, line.kind, line.sha256, line.size, line.location,
                                                        line.predecessor, line.at)
            elif line.transition == "imported":
                self._import(event, line)
        except (EvidenceMissing, ValueError) as error:
            raise event.refuse(str(error)) from error
        return None

    def _complete(self, line: ArtifactLine) -> None:
        assert line.prepared is not None
        export = self.exports[line.prepared]
        for field in ("kind", "sha256", "size", "location", "predecessor"):
            if getattr(line, field) != getattr(export, field):
                raise ValueError(f"completion disagrees with preparation {line.prepared} on {field}")
        if export.completed_at is not None:
            raise ValueError(f"preparation {line.prepared} already has a completion")
        self.store.stat(line.sha256, line.size)
        self.exports[line.prepared] = replace(export, completed_at=line.at)

    def _import(self, event: _Event, line: ArtifactLine) -> None:
        receipts = self.followed[(line.kind, line.sha256)]
        # Candidate union depends on retained bytes. Wall-clock time cannot order
        # their receipt across sessions, but position establishes order within one.
        if not any(follow.session != event.session or follow.position < event.position for follow in receipts):
            raise ArtifactInvalid("provider-list import has no followed receipt")
        envelope = decode(self.store.read(line.sha256, line.size), kind="providers")
        if envelope.predecessor != line.predecessor:
            raise ArtifactInvalid("provider-list predecessor disagrees with its ledger line")
        for follow in receipts:
            if envelope.predecessor != follow.predecessor:
                raise ArtifactInvalid(f"followed receipt {follow.session}:{follow.invocation} at {follow.location} "
                                      "has a different predecessor from the provider list")
        for row in envelope.entries:
            candidate = self.candidates[row["world"]][row["location"]]
            candidate.via.add(line.sha256)
            candidate.upstream.update((line.sha256, digest) for digest in row["via"])

    def write(self, registry: SharingRegistry) -> bool:
        root = registry._root
        changed = False
        for world, pairs in sorted(self.candidates.items()):
            rows = [{"location": location, "via": sorted(candidate.via), "upstream": sorted(candidate.upstream)}
                    for location, candidate in sorted(pairs.items())]
            changed |= _write_json(root / "candidates" / f"{world}.json", {"version": 1, "world": world, "pairs": rows})
        changed |= _remove_stale(root / "candidates", set(self.candidates))
        changed |= _write_optional_projection(root / "follows.json", [asdict(item) for item in self.follows])
        changed |= _write_optional_projection(root / "exports.json", {
            token: {field: value for field, value in asdict(item).items() if field != "token"}
            for token, item in self.exports.items()
        })
        return changed


def _publish_pair_upgrade(registry: SharingRegistry, pins: _PinReplay) -> None:
    for name in ("pairs", "history"):
        folder = registry._root / name
        if folder.exists():
            shutil.rmtree(folder)
    pins.write(registry, write_pins=False)
    _write_json(registry._marker, {"version": 2})


def _remove_legacy_pairs(registry: SharingRegistry) -> None:
    legacy = registry._root / "providers"
    if legacy.exists():
        shutil.rmtree(legacy)
        _fsync_directory(registry._root)


def rebuild_pairs(registry: SharingRegistry, operations_root: Path) -> None:
    """Upgrade pair and history files once, leaving the existing pin files in place."""
    if registry._marker.is_file() and not (registry._root / "providers").exists():
        return
    with registry.locked():
        if not registry._marker.is_file():
            pins = _PinReplay()
            _fold((event for event in _events(operations_root) if not isinstance(event.line, ArtifactLine)), pins.apply)
            _publish_pair_upgrade(registry, pins)
        _remove_legacy_pairs(registry)


def replay(registry: SharingRegistry, operations_root: Path, *, artifacts: bool) -> tuple[SharingEvent, ...]:
    """Validate each phase from its ledger prefix and replace only changed projections."""
    with registry.locked():
        upgrading = not registry._marker.is_file()
        ordered = _events(operations_root)
        pins = _PinReplay()
        pin_events = _fold((event for event in ordered if not isinstance(event.line, ArtifactLine)), pins.apply)
        if upgrading:
            _publish_pair_upgrade(registry, pins)
        _remove_legacy_pairs(registry)
        written = pin_events if pins.write(registry, write_pins=True) or upgrading else ()
        if artifacts:
            side = _ArtifactReplay(EvidenceStore(operations_root), _followed_receipts(ordered))
            events = _fold((event for event in ordered if isinstance(event.line, ArtifactLine)), side.apply)
            if side.write(registry):
                written += events
        return written
