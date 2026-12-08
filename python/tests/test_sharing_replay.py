"""Rebuild sharing state from its ledger and retained bytes without a remote."""
from concurrent.futures import ThreadPoolExecutor
import errno
import json
import os
from threading import Event

import pytest
from beliefs.session.ledger import LedgerWriter, ledger_path

from science import sharing
from science.evidence import EvidenceStore
from science.sharing import PinSource, SharingRegistry, SharingRegistryStale, SharingReplayRefused, rebuild_pairs, replay
from science.side_artifacts import Envelope, encode

WORLD = "a" * 32
CORPUS = "b" * 32
MARKER = "c" * 32
HEAD = "d" * 64
VIEW = f"coord:{WORLD}@{MARKER}"
SOURCE = "e" * 64
ORIGIN = "https://example.org/origin"
MIRROR = "https://example.org/mirror"
AT = "2026-12-01T17:00:00Z"
LATER = "2026-12-01T17:00:01Z"


def write_session(ops, sid, *lines, invocation="step"):
    path = ledger_path(ops, sid)
    path.parent.mkdir(parents=True)
    writer = LedgerWriter(path)
    try:
        writer.append({"line": "session-open", "session": sid, "actor": f"session:{sid}", "world": "1" * 32,
                       "permit": {"kinds": [], "act_families": ["lifecycle", "registry"], "ungoverned": False}, "at": AT})
        writer.append({"line": "invocation-open", "invocation": invocation, "command": "test-sharing",
                       "input_digest": "2" * 64, "at": AT})
        for line in lines:
            writer.append({**line, "invocation": invocation})
        writer.append({"line": "invocation-close", "invocation": invocation, "outcome": {"done": []}})
        writer.append({"line": "session-close", "at": LATER})
    finally:
        writer.close()


def old(transition, *, location=MIRROR, **fields):
    source = f"provider:{location}" if transition == "bound" else f"catalog:{SOURCE}"
    return {"line": "sharing", "transition": transition, "corpus": CORPUS, "marker": MARKER, "artifact": HEAD,
            "world": WORLD, "view": VIEW, "source": source, "location": location, "verdict": "validated", "at": AT} | fields


def confirmation(**fields):
    return {"line": "confirmation", "version": 1, "corpus": CORPUS, "marker": MARKER, "artifact": HEAD,
            "world": WORLD, "view": VIEW, "location": ORIGIN, "verdict": "validated", "at": AT} | fields


def artifact(obj, transition, **fields):
    return {"line": "artifact", "version": 1, "transition": transition, "kind": "providers", "sha256": obj.sha256,
            "size": obj.size, "location": ORIGIN, "predecessor": None, "prepared": None, "at": AT} | fields


def provider_bytes(location=MIRROR, routes=(SOURCE,)):
    return encode(Envelope("providers", WORLD, None, ({"world": WORLD, "location": location,
                                                      "confirmed_at": AT, "via": routes},)))


def projection_bytes(root):
    return {str(path.relative_to(root)): path.read_bytes() for path in sorted(root.rglob("*.json"))}


def test_second_location_never_inherits_confirmation(tmp_path):
    ops = tmp_path / "ops"
    registry = SharingRegistry(tmp_path / "sharing")
    obj = EvidenceStore(ops).install(provider_bytes())
    write_session(ops, "1" * 32, old("bound", location=ORIGIN), artifact(obj, "followed"), artifact(obj, "imported"))
    replay(registry, ops, artifacts=True)
    binding = registry.bindings()[WORLD]
    assert binding.confirmed_locations == (ORIGIN,)
    assert set(binding.locations) == {ORIGIN, MIRROR}
    pair = next(p for p in binding.pairs if p.location == MIRROR)
    assert pair.via == (obj.sha256,) and pair.upstream == ((obj.sha256, SOURCE),)
    assert pair.confirmed_at is None
    write_session(ops, "2" * 32, old("bound", at=LATER))
    (ops / "sharing-evidence" / "sha256" / obj.sha256).unlink()
    replay(registry, ops, artifacts=False)
    assert set(registry.bindings()[WORLD].confirmed_locations) == {ORIGIN, MIRROR}
    updated = next(p for p in registry.bindings()[WORLD].pairs if p.location == MIRROR)
    assert updated.confirmed_at == LATER
    assert (updated.via, updated.upstream) == (pair.via, pair.upstream)


def test_confirmation_and_all_fetches_keep_original_pin_source(tmp_path):
    ops = tmp_path / "ops"
    registry = SharingRegistry(tmp_path / "sharing")
    root = tmp_path / "sharing"
    write_session(ops, "1" * 32, old("bound", location=ORIGIN), old("fetched"), old("admitted"), old("mounted"),
                  old("fetched", at=LATER), confirmation(at=LATER))
    replay(registry, ops, artifacts=False)
    pin = registry.pin(CORPUS)
    assert pin.source == PinSource("catalog", SOURCE)
    assert not pin.origin_confirmed(registry.bindings())
    assert registry.strongest_source(pin) == PinSource("provider", ORIGIN)
    assert registry.pin_confirmation(CORPUS).location == ORIGIN
    history = json.loads((root / "history" / f"{CORPUS}.json").read_text())
    assert [(row["location"], row["at"]) for row in history["fetches"]] == [(MIRROR, AT), (MIRROR, LATER)]
    assert history["confirmations"][0]["at"] == LATER
    first = projection_bytes(root)
    assert not replay(registry, ops, artifacts=False)
    assert projection_bytes(root) == first


def test_equal_timestamp_prerequisites_in_other_sessions_fold_before_dependents(tmp_path):
    ops = tmp_path / "ops"
    registry = SharingRegistry(tmp_path / "sharing")
    obj = EvidenceStore(ops).install(provider_bytes())
    prep_sid = "9" * 32
    write_session(ops, "1" * 32, confirmation(), artifact(obj, "imported"),
                  artifact(obj, "completed", prepared=f"{prep_sid}:step"))
    write_session(ops, prep_sid, old("bound", location=ORIGIN), old("fetched"), artifact(obj, "followed"), artifact(obj, "prepared"))
    replay(registry, ops, artifacts=True)
    assert registry.pin_confirmation(CORPUS).at == AT
    assert registry.unfinished_exports(ORIGIN) == ()
    assert next(pair for pair in registry.bindings()[WORLD].pairs if pair.location == MIRROR).via == (obj.sha256,)


def test_equal_time_concurrent_exports_allow_multiple_preparations(tmp_path):
    ops = tmp_path / "ops"
    registry = SharingRegistry(tmp_path / "sharing")
    store = EvidenceStore(ops)
    first = store.install(provider_bytes(MIRROR))
    second = store.install(provider_bytes(ORIGIN))
    sid = "1" * 32
    write_session(ops, sid, artifact(first, "prepared"))
    write_session(ops, "2" * 32, artifact(second, "prepared"))
    write_session(ops, "3" * 32, artifact(first, "completed", prepared=f"{sid}:step"))
    replay(registry, ops, artifacts=True)
    (pending,) = registry.unfinished_exports(ORIGIN)
    assert pending.sha256 == second.sha256
    exports = json.loads((tmp_path / "sharing" / "exports.json").read_text())
    assert exports[f"{sid}:step"]["completed_at"] == AT


@pytest.mark.parametrize("bad", ["missing", "size", "hash", "kind", "precedence", "mismatch", "duplicate", "unknown-pin", "late-bound"])
def test_replay_refuses_named_bad_history_with_or_without_existing_projections(tmp_path, bad):
    ops = tmp_path / "ops"
    root = tmp_path / "sharing"
    registry = SharingRegistry(root)
    store = EvidenceStore(ops)
    obj = store.install(provider_bytes())
    alternative = store.install(provider_bytes(ORIGIN))
    sid = "1" * 32
    token = f"{sid}:step"
    write_session(ops, sid, artifact(obj, "followed"), artifact(obj, "prepared"))
    replay(registry, ops, artifacts=True)
    target = ops / "sharing-evidence" / "sha256" / obj.sha256
    if bad == "missing":
        target.unlink()
    elif bad == "size":
        target.write_bytes(b"short")
    elif bad == "hash":
        target.write_bytes(b"x" * obj.size)
        write_session(ops, "2" * 32, artifact(obj, "imported"))
    elif bad == "kind":
        catalog = store.install(encode(Envelope("catalog", WORLD, None, ())))
        write_session(ops, "2" * 32, artifact(catalog, "followed"), artifact(catalog, "imported"))
    elif bad == "precedence":
        write_session(ops, "2" * 32, artifact(obj, "completed", prepared=f"{'3' * 32}:step"))
    elif bad == "mismatch":
        write_session(ops, "2" * 32, artifact(alternative, "completed", prepared=token))
    elif bad == "duplicate":
        write_session(ops, "2" * 32, artifact(obj, "completed", prepared=token), artifact(obj, "completed", prepared=token))
    elif bad == "unknown-pin":
        write_session(ops, "2" * 32, old("bound", location=ORIGIN), confirmation())
    else:
        write_session(ops, "2" * 32, old("fetched"), confirmation(), old("bound", location=ORIGIN, at=LATER))
    failures = []
    for candidate in (registry, SharingRegistry(tmp_path / "clean")):
        with pytest.raises(SharingReplayRefused, match="step") as caught:
            replay(candidate, ops, artifacts=True)
        failures.append(str(caught.value))
    assert failures[0] == failures[1]
    if bad in {"missing", "size"}:
        assert obj.sha256 in failures[0]
        target.write_bytes(provider_bytes())
        replay(registry, ops, artifacts=True)
        replay(SharingRegistry(tmp_path / "clean"), ops, artifacts=True)
        assert projection_bytes(root) == projection_bytes(tmp_path / "clean")


def test_orphaned_object_has_no_effect_and_missing_catalog_does_not_stop_pin_replay(tmp_path):
    ops = tmp_path / "ops"
    registry = SharingRegistry(tmp_path / "sharing")
    obj = EvidenceStore(ops).install(encode(Envelope("catalog", WORLD, None, ())))
    replay(registry, ops, artifacts=True)
    assert registry.follows() == ()
    write_session(ops, "1" * 32, artifact(obj, "followed", kind="catalog"), old("bound", location=ORIGIN))
    (ops / "sharing-evidence" / "sha256" / obj.sha256).unlink()
    replay(registry, ops, artifacts=False)
    assert registry.bindings()[WORLD].confirmed_locations == (ORIGIN,)
    with pytest.raises(SharingReplayRefused, match=obj.sha256):
        replay(registry, ops, artifacts=True)


def test_rebuild_interrupted_then_rerun_preserves_pins_and_publishes_last(tmp_path, monkeypatch):
    root = tmp_path / "sharing"
    ops = tmp_path / "ops"
    registry = SharingRegistry(root)
    (root / "providers").mkdir(parents=True)
    (root / "providers" / f"{WORLD}.json").write_text('{}')
    write_session(ops, "1" * 32, old("bound", location=ORIGIN), old("bound"), old("fetched"), old("mounted"))
    with pytest.raises(SharingRegistryStale):
        registry.bindings()
    record = sharing._write_json

    def interrupt(path, value):
        if path.name == "projection.v2":
            assert (root / "pairs" / f"{WORLD}.json").is_file()
            raise OSError("interrupted before marker")
        return record(path, value)

    monkeypatch.setattr(sharing, "_write_json", interrupt)
    with pytest.raises(OSError, match="interrupted"):
        rebuild_pairs(registry, ops)
    assert not (root / "projection.v2").exists()
    assert not (root / "pins").exists()
    with pytest.raises(SharingRegistryStale):
        registry.pins()
    monkeypatch.undo()
    rebuild_pairs(registry, ops)
    assert set(registry.bindings()[WORLD].confirmed_locations) == {ORIGIN, MIRROR}
    assert registry.pins() == ()
    assert (root / "projection.v2").is_file()
    assert not (root / "providers").exists()


def test_handler_fold_inside_replay_lock_and_concurrent_binds(tmp_path):
    ops = tmp_path / "ops"
    root = tmp_path / "sharing"
    entered, release = Event(), Event()

    def first_bind():
        registry = SharingRegistry(root)
        with registry.locked():
            write_session(ops, "1" * 32, old("bound", location=ORIGIN))
            replay(registry, ops, artifacts=False)
            entered.set()
            assert release.wait(5)

    def second_bind():
        registry = SharingRegistry(root)
        assert entered.wait(5)
        with registry.locked():
            assert release.is_set()
            write_session(ops, "2" * 32, old("bound"))
            replay(registry, ops, artifacts=False)

    with ThreadPoolExecutor(max_workers=2) as threads:
        first = threads.submit(first_bind)
        second = threads.submit(second_bind)
        try:
            assert entered.wait(5)
            assert not second.done()
        finally:
            release.set()
        first.result(timeout=5)
        second.result(timeout=5)
    assert set(SharingRegistry(root).bindings()[WORLD].confirmed_locations) == {ORIGIN, MIRROR}


def test_follow_heads_keep_old_receipts_and_other_authors(tmp_path):
    ops = tmp_path / "ops"
    registry = SharingRegistry(tmp_path / "sharing")
    store = EvidenceStore(ops)

    def install(author, predecessor=None, screening=()):
        return store.install(encode(Envelope("catalog", author, predecessor, (), screening)))

    root = install(WORLD)
    first = install(WORLD, root.sha256)
    screening = ({"by": WORLD, "from": None, "subject": "GSE123", "decision": "excluded", "reason": "no overlap",
                  "overlap_basis": None, "at": AT},)
    sibling = install(WORLD, root.sha256, screening)
    independent = install("8" * 32)
    foreign_successor = install("9" * 32, first.sha256)
    def follow(obj, **fields):
        return artifact(obj, "followed", **({"kind": "catalog"} | fields))

    write_session(ops, "1" * 32, follow(root), follow(first, predecessor=root.sha256),
                  follow(sibling, predecessor=root.sha256), follow(independent),
                  follow(foreign_successor, predecessor=first.sha256), follow(root, location=MIRROR))
    replay(registry, ops, artifacts=True)
    assert {(row.location, row.sha256) for row in registry.active_follows(ops)} == {
        (ORIGIN, first.sha256), (ORIGIN, sibling.sha256), (ORIGIN, independent.sha256),
        (ORIGIN, foreign_successor.sha256), (MIRROR, root.sha256),
    }
    assert len(registry.follows()) == 6


def test_configuration_open_waits_for_upgrade_and_preserves_existing_pins(tmp_path, monkeypatch):
    from helpers.commons import write_minimal_config
    from science.config import load_config

    root = tmp_path / "sharing"
    ops = tmp_path / "ops"
    config = write_minimal_config(tmp_path, sharing_root="sharing")
    registry = SharingRegistry(root)
    (root / "providers").mkdir(parents=True)
    (root / "providers" / f"{WORLD}.json").write_text('{}')
    write_session(ops, "1" * 32, old("bound", location=ORIGIN), old("bound"), old("fetched"))
    pin_dir = root / "pins"
    pin_dir.mkdir()
    pin = pin_dir / f"{CORPUS}.json"
    original = {"version": 1, "corpus_id": CORPUS, "marker": MARKER, "artifact": HEAD, "world": WORLD,
                "view": VIEW, "source": f"catalog:{SOURCE}",
                "fetch": {"location": MIRROR, "at": AT, "verdict": "validated"}, "state": "fetched"}
    pin.write_text(json.dumps(original))
    bytes_before = pin.read_bytes()
    entered, release = Event(), Event()
    write = sharing._write_json

    def stall_marker(path, value):
        if path.name == "projection.v2":
            entered.set()
            assert release.wait(5)
        return write(path, value)

    monkeypatch.setattr(sharing, "_write_json", stall_marker)
    with ThreadPoolExecutor(max_workers=2) as workers:
        first = workers.submit(load_config, config)
        try:
            assert entered.wait(5)
            second = workers.submit(load_config, config)
            assert not (root / "projection.v2").exists()
            with pytest.raises(SharingRegistryStale):
                registry.bindings()
        finally:
            release.set()
        assert first.result(timeout=5).sharing_root == second.result(timeout=5).sharing_root == root
    assert pin.read_bytes() == bytes_before
    assert set(registry.bindings()[WORLD].confirmed_locations) == {ORIGIN, MIRROR}
    assert not (root / "providers").exists()


def test_upgrade_syncs_projection_directories_before_publishing_marker(tmp_path, monkeypatch):
    root = tmp_path / "sharing"
    ops = tmp_path / "ops"
    write_session(ops, "1" * 32, old("bound", location=ORIGIN), old("fetched"))
    real_sync = sharing._fsync_directory
    observed = []

    def record(path):
        observed.append((path, (root / "projection.v2").exists()))
        real_sync(path)

    monkeypatch.setattr(sharing, "_fsync_directory", record)
    rebuild_pairs(SharingRegistry(root), ops)
    assert (root / "pairs", False) in observed
    assert (root / "history", False) in observed
    assert (root, False) in observed and (root, True) in observed
    assert observed.index((root, False)) < observed.index((root, True))


def test_configuration_open_refuses_a_broken_ledger_by_session(tmp_path):
    from helpers.commons import refused, write_minimal_config
    from science.config import load_config

    ops = tmp_path / "ops"
    sid = "0" * 32
    path = ledger_path(ops, sid)
    path.parent.mkdir(parents=True)
    path.write_bytes(b"malformed ledger\n")
    config = write_minimal_config(tmp_path, sharing_root="sharing")
    refusal = refused(lambda: load_config(config))
    assert refusal.code == "invalid-input"
    assert sid in refusal.message and "unreadable" in refusal.message
    assert not (tmp_path / "sharing" / "projection.v2").exists()


def test_an_imported_candidate_never_sources_a_location_only_adopt(tmp_path):
    from helpers.commons import refused
    from science.commands.adopt import _source

    ops = tmp_path / "ops"
    registry = SharingRegistry(tmp_path / "sharing")
    obj = EvidenceStore(ops).install(provider_bytes())
    write_session(ops, "1" * 32, old("bound", location=ORIGIN), artifact(obj, "followed"), artifact(obj, "imported"))
    replay(registry, ops, artifacts=True)
    assert refused(lambda: _source(registry, MIRROR, WORLD)).code == "pin-unsourced"
    assert _source(registry, ORIGIN, WORLD) == PinSource("provider", ORIGIN)


def test_interrupted_candidate_projection_replays_to_the_same_union(tmp_path, monkeypatch):
    ops = tmp_path / "ops"
    root = tmp_path / "sharing"
    registry = SharingRegistry(root)
    other = "f" * 32
    store = EvidenceStore(ops)
    first = store.install(encode(Envelope("providers", WORLD, None, (
        {"world": WORLD, "location": MIRROR, "confirmed_at": AT, "via": [SOURCE]},
        {"world": other, "location": ORIGIN, "confirmed_at": AT, "via": []},
    ))))
    second = store.install(provider_bytes(MIRROR, (HEAD,)))
    write_session(ops, "1" * 32, artifact(first, "followed"), artifact(first, "imported"),
                  artifact(second, "followed"), artifact(second, "imported"))
    write = sharing._write_json

    def stop_second_world(path, value):
        if path.parent.name == "candidates" and path.stem == other:
            raise RuntimeError("stopped during candidate write")
        return write(path, value)

    monkeypatch.setattr(sharing, "_write_json", stop_second_world)
    with pytest.raises(RuntimeError, match="stopped during candidate write"):
        replay(registry, ops, artifacts=True)
    assert set(registry.bindings()) == {WORLD}
    monkeypatch.undo()
    replay(registry, ops, artifacts=True)
    (pair,) = registry.bindings()[WORLD].pairs
    assert set(pair.via) == {first.sha256, second.sha256}
    assert set(pair.upstream) == {(first.sha256, SOURCE), (second.sha256, HEAD)}
    assert pair.confirmed_at is None
    replay(SharingRegistry(tmp_path / "clean"), ops, artifacts=True)
    assert projection_bytes(root) == projection_bytes(tmp_path / "clean")


@pytest.mark.parametrize("field", ["size", "predecessor"])
def test_completion_cannot_change_prepared_size_or_predecessor(tmp_path, field):
    ops = tmp_path / "ops"
    obj = EvidenceStore(ops).install(provider_bytes())
    sid = "1" * 32
    write_session(ops, sid, artifact(obj, "prepared"))
    different = {"size": obj.size + 1, "predecessor": HEAD}
    write_session(ops, "2" * 32, artifact(obj, "completed", prepared=f"{sid}:step", **{field: different[field]}))
    with pytest.raises(SharingReplayRefused, match=field):
        replay(SharingRegistry(tmp_path / "sharing"), ops, artifacts=True)


def test_export_invocation_cannot_replace_its_preparation(tmp_path):
    ops = tmp_path / "ops"
    store = EvidenceStore(ops)
    first = store.install(provider_bytes(MIRROR))
    second = store.install(provider_bytes(ORIGIN))
    write_session(ops, "1" * 32, artifact(first, "prepared"), artifact(second, "prepared"))
    root = tmp_path / "sharing"
    with pytest.raises(SharingReplayRefused, match="more than one export preparation"):
        replay(SharingRegistry(root), ops, artifacts=True)
    assert not (root / "exports.json").exists()


def test_a_verified_fetch_at_another_location_preserves_the_original_pin(tmp_path):
    ops = tmp_path / "ops"
    root = tmp_path / "sharing"
    registry = SharingRegistry(root)
    write_session(ops, "1" * 32, old("bound", location=ORIGIN), old("fetched"), old("admitted"), old("mounted"),
                  old("fetched", at=LATER, location=ORIGIN), confirmation(at=LATER))
    replay(registry, ops, artifacts=False)
    pin = registry.pin(CORPUS)
    assert pin.source == PinSource("catalog", SOURCE) and pin.fetch.location == MIRROR
    history = json.loads((root / "history" / f"{CORPUS}.json").read_text())
    assert [row["location"] for row in history["fetches"]] == [MIRROR, ORIGIN]
    assert registry.pin_confirmation(CORPUS).location == ORIGIN


def test_same_second_retirement_cannot_replace_the_original_fetch_verdict(tmp_path):
    ops = tmp_path / "ops"
    registry = SharingRegistry(tmp_path / "sharing")
    write_session(ops, "9" * 32, old("fetched"), old("admitted"), old("mounted"))
    write_session(ops, "1" * 32, old("retired", verdict="retired"))
    replay(registry, ops, artifacts=False)
    pin = registry.pin(CORPUS)
    assert pin.state == "retired"
    assert pin.fetch.verdict == "validated"


def test_replay_removes_stale_projections_only_from_the_phases_it_folds(tmp_path, monkeypatch):
    ops = tmp_path / "ops"
    root = tmp_path / "sharing"
    registry = SharingRegistry(root)
    write_session(ops, "1" * 32, old("bound", location=ORIGIN), old("fetched"))
    replay(registry, ops, artifacts=True)
    clean = projection_bytes(root)
    stale = "9" * 32
    pair = root / "pairs" / f"{stale}.json"
    pair.write_text(json.dumps({"version": 1, "world": stale,
                                "pairs": [{"location": MIRROR, "bound_since": AT, "confirmed_at": AT}]}))
    for name in ("pins", "history"):
        (root / name / f"{stale}.json").write_text("{}")
    for name in ("follows", "exports"):
        (root / f"{name}.json").write_text("[]")
    (root / "candidates").mkdir()
    (root / "candidates" / f"{stale}.json").write_text("{}")
    synced = []
    real_sync = sharing._fsync_directory

    def record_sync(path):
        real_sync(path)
        synced.append(path)

    monkeypatch.setattr(sharing, "_fsync_directory", record_sync)
    replay(registry, ops, artifacts=False)
    assert {root / name for name in ("pins", "pairs", "history")} <= set(synced)
    assert not pair.exists() and not (root / "pins" / f"{stale}.json").exists()
    assert not (root / "history" / f"{stale}.json").exists()
    assert all((root / f"{name}.json").exists() for name in ("follows", "exports"))
    assert (root / "candidates" / f"{stale}.json").exists()
    replay(registry, ops, artifacts=True)
    assert projection_bytes(root) == clean


def test_import_refuses_a_payload_that_contradicts_its_followed_receipt(tmp_path):
    ops = tmp_path / "ops"
    root = tmp_path / "sharing"
    obj = EvidenceStore(ops).install(provider_bytes())
    follow_session = "1" * 32
    write_session(ops, follow_session, artifact(obj, "followed", predecessor="f" * 64), invocation="wrong-receipt")
    write_session(ops, "2" * 32, artifact(obj, "imported"), invocation="candidate-import")
    with pytest.raises(SharingReplayRefused, match="wrong-receipt.*predecessor") as refused:
        replay(SharingRegistry(root), ops, artifacts=True)
    assert refused.value.subject == obj.sha256
    assert not (root / "candidates").exists()


@pytest.mark.parametrize("follow_later_in_session", [False, True])
def test_import_refuses_without_a_causally_available_follow(tmp_path, follow_later_in_session):
    ops = tmp_path / "ops"
    obj = EvidenceStore(ops).install(provider_bytes())
    lines = [artifact(obj, "imported", at=LATER)]
    if follow_later_in_session:
        lines.append(artifact(obj, "followed"))
    write_session(ops, "1" * 32, *lines)
    with pytest.raises(SharingReplayRefused, match="import has no followed receipt"):
        replay(SharingRegistry(tmp_path / "sharing"), ops, artifacts=True)


def test_directory_in_place_of_an_object_refuses_at_its_follow_invocation(tmp_path, monkeypatch):
    ops = tmp_path / "ops"
    obj = EvidenceStore(ops).install(provider_bytes())
    registry = SharingRegistry(tmp_path / "sharing")
    session = "1" * 32
    write_session(ops, session, artifact(obj, "followed"), invocation="follow-discovery")
    replay(registry, ops, artifacts=True)
    path = ops / "sharing-evidence" / "sha256" / obj.sha256
    path.unlink()
    path.mkdir()
    opened = []
    real_open = os.open

    def remember_fd(filename, *args, **kwargs):
        fd = real_open(filename, *args, **kwargs)
        if filename == path:
            opened.append(fd)
        return fd

    monkeypatch.setattr(os, "open", remember_fd)
    with pytest.raises(SharingReplayRefused, match="not a regular file") as refused:
        registry.active_follows(ops)
    assert refused.value.subject == obj.sha256
    assert refused.value.invocation == f"{session}:follow-discovery"
    (fd,) = opened
    with pytest.raises(OSError) as error:
        os.fstat(fd)
    assert error.value.errno == errno.EBADF


def test_same_second_matching_fetches_can_feed_a_lifecycle_line(tmp_path):
    ops = tmp_path / "ops"
    registry = SharingRegistry(tmp_path / "sharing")
    write_session(ops, "9" * 32, old("fetched"), old("mounted"))
    write_session(ops, "1" * 32, old("fetched", location=ORIGIN))
    replay(registry, ops, artifacts=False)
    pin = registry.pin(CORPUS)
    assert pin.state == "mounted" and pin.source == PinSource("catalog", SOURCE)
    assert pin.fetch.location == ORIGIN  # Equal times break by session ID.


def test_same_second_lifecycle_can_wait_for_a_second_location_fetch(tmp_path):
    ops = tmp_path / "ops"
    root = tmp_path / "sharing"
    registry = SharingRegistry(root)
    write_session(ops, "9" * 32, old("fetched"))
    replay(registry, ops, artifacts=False)
    write_session(ops, "5" * 32, old("mounted"))
    replay(registry, ops, artifacts=False)
    assert registry.pin(CORPUS).state == "mounted"

    write_session(ops, "1" * 32, old("fetched", location=ORIGIN))
    events = replay(registry, ops, artifacts=False)
    assert [(line.transition, line.location) for line in events] == [
        ("fetched", ORIGIN), ("fetched", MIRROR), ("mounted", MIRROR),
    ]
    pin = registry.pin(CORPUS)
    assert pin.state == "mounted" and pin.source == PinSource("catalog", SOURCE)
    assert pin.fetch.location == ORIGIN
    original = projection_bytes(root)
    assert not replay(registry, ops, artifacts=False)
    assert projection_bytes(root) == original


@pytest.mark.parametrize("matching_at", [None, LATER])
def test_lifecycle_refuses_without_a_matching_location_fetch_in_time(tmp_path, matching_at):
    ops = tmp_path / "ops"
    registry = SharingRegistry(tmp_path / "sharing")
    write_session(ops, "1" * 32, old("fetched", location=ORIGIN))
    mount_session = "5" * 32
    write_session(ops, mount_session, old("mounted"), invocation="mount")
    if matching_at is not None:
        write_session(ops, "9" * 32, old("fetched", at=matching_at))
    with pytest.raises(SharingReplayRefused, match="pinned location") as refused:
        replay(registry, ops, artifacts=False)
    assert refused.value.invocation == f"{mount_session}:mount"
