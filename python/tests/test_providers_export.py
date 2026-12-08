"""Provider exports through the sharing dispatcher and real scoped ledger writer."""
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import os
from pathlib import Path
from shutil import rmtree

import pytest
from beliefs.errors import SessionLedgerFailed
from beliefs.session import ArtifactEvidence

from helpers.commons import refused
from helpers.synthetic import PROBE_LOCATION, PROBE_WORLD, probe_evidence
from helpers.world import FIXTURE_AUTHORITY, archive_config, build_two_corpus_world
from science import publication
from science.config import ReadContext
from science.dispatch import Dispatcher
from science.evidence import EvidenceStore
from science.schema import Declaration, InputSpec, WriteClass
from science.session import open_session
from science.sharing import SharingRegistry, replay, sharing_events
from science.side_artifacts import Envelope, decode, digest, encode
from science.transport_git import FetchedObject, GitTransportFault

DEST = "https://remote.test/exports"
CANDIDATE = "https://remote.test/candidate"
AT = "2026-01-01T00:00:00Z"


class Remote:
    def __init__(self):
        self.objects = {}
        self.calls = []
        self.fail = None

    def publish_object(self, destination, kind, data):
        self.calls.append(("publish", destination.locator, kind))
        if self.fail == "push":
            raise GitTransportFault("failed push")
        self.objects.setdefault((destination.locator, kind, digest(data)), data)

    def fetch_object(self, destination, kind, sha256):
        self.calls.append(("fetch", destination.locator, kind))
        try:
            data = self.objects[destination.locator, kind, sha256]
        except KeyError:
            raise GitTransportFault("absent") from None
        return FetchedObject(b"broken" if self.fail == "read" else data, "1" * 40)

    def add(self, data, kind="providers"):
        sha256 = digest(data)
        self.objects[DEST, kind, sha256] = data
        return sha256


@pytest.fixture
def rig(certified_work, monkeypatch):
    from science.commands.providers_export import handle

    cfg = replace(build_two_corpus_world(certified_work), sharing_root=certified_work / "sharing")
    remote = Remote()
    monkeypatch.setattr(publication, "transport_for", lambda *_: remote)
    sessions = []
    terminal_sessions = set()
    registry = SharingRegistry(cfg.sharing_root)

    def open_rig(seed=None, *, archive=False, terminal=False):
        config = cfg
        if archive:
            from beliefs.root import init_store_root

            other_store = certified_work / "archive-store"
            init_store_root(other_store, authority=FIXTURE_AUTHORITY)
            config = replace(archive_config(cfg), store_root=other_store)
        session = open_session(config)
        sessions.append(session)
        if terminal:
            terminal_sessions.add(session)
        options = tuple(InputSpec(name, "string", False, name) for name in ("location", "previous", "resume"))
        decl = Declaration("providers-export", "export providers", WriteClass("sharing"), 8192, options, (), Path("."))
        seed_decl = replace(decl, name="seed", inputs=())
        dispatcher = Dispatcher((decl, seed_decl), {"providers-export": handle, "seed": seed},
                                ReadContext.open(config), session=session)
        return dispatcher, session

    try:
        yield cfg, registry, remote, open_rig
    finally:
        for session in reversed(sessions):
            if session in terminal_sessions:
                with pytest.raises(SessionLedgerFailed):
                    session.close()
            else:
                session.close()


def test_export_confirmed_pairs_preserves_direct_imports(rig):
    cfg, registry, remote, open_rig = rig
    inherited = "f" * 64

    def seed(ctx, writer):
        writer.record_sharing(probe_evidence("5" * 32), transition="bound", verdict="validated")
        data = encode(Envelope("providers", PROBE_WORLD, None, tuple(
            dict(world=PROBE_WORLD, location=url, confirmed_at=AT, via=[inherited])
            for url in (PROBE_LOCATION, CANDIDATE)
        )))
        obj = EvidenceStore(cfg.operations_root).install(data)
        event = ArtifactEvidence("providers", obj.sha256, obj.size, DEST, None, None)
        for transition in ("followed", "imported"):
            writer.record_artifact(event, transition=transition)
        return ()

    d, _ = open_rig(seed)
    d.invoke("seed", {})
    report = d.invoke("providers-export", {"location": DEST}).text
    (data,) = remote.objects.values()
    artifact = decode(data, kind="providers")
    pairs = {item.location: item for item in registry.bindings()[PROBE_WORLD].pairs}
    direct = pairs[PROBE_LOCATION]
    assert artifact.author == cfg.world.world_id
    assert artifact.entries == (dict(world=PROBE_WORLD, location=PROBE_LOCATION,
                                     confirmed_at=direct.confirmed_at, via=list(direct.via)),)
    assert direct.upstream == ((direct.via[0], inherited),)
    assert pairs[CANDIDATE].confirmed_at is None
    assert digest(data) in report and "entry count: 1" in report


def test_predecessors_are_checked_at_destination(rig):
    cfg, _, remote, open_rig = rig
    d, _ = open_rig()
    d.invoke("providers-export", {"location": DEST})
    first, = remote.objects.values()
    assert decode(first, kind="providers").entries == ()
    genesis = digest(first)
    for bad in ("a" * 64, remote.add(encode(Envelope("providers", PROBE_WORLD, None, ()))),
                remote.add(encode(Envelope("catalog", cfg.world.world_id, None, ())), kind="catalog")):
        before = dict(remote.objects)
        refused(lambda: d.invoke("providers-export", {"location": DEST, "previous": bad}))
        assert remote.objects == before
    d.invoke("providers-export", {"location": DEST, "previous": genesis})
    report = d.invoke("providers-export", {"location": DEST, "previous": genesis}).text
    assert f"predecessor: {genesis}" in report


@pytest.mark.parametrize("fail", ["push", "read"])
def test_fresh_refuses_and_explicit_resume_recovers_frozen_receipt(rig, fail):
    cfg, registry, remote, open_rig = rig
    d, first = open_rig()
    remote.fail = fail
    outcome = refused(lambda: d.invoke("providers-export", {"location": DEST}, invocation_id="same"))
    token = f"{first.session_id}:same"
    assert token in outcome.message
    (prepared,) = sharing_events(cfg.operations_root)
    assert prepared.transition == "prepared"
    assert registry.unfinished_exports(DEST)[0].token == token
    first.close()
    rmtree(cfg.sharing_root)
    calls = list(remote.calls)
    replay(registry, cfg.operations_root, artifacts=True)
    assert registry.unfinished_exports(DEST)[0].sha256 == prepared.sha256

    def seed(ctx, writer):
        writer.record_sharing(probe_evidence("5" * 32), transition="bound", verdict="validated")
        return ()

    second, _ = open_rig(seed)
    third, _ = open_rig(archive=True)
    second.invoke("seed", {})
    blocked = refused(lambda: second.invoke("providers-export", {"location": DEST}))
    assert token in blocked.message and remote.calls == calls
    refused(lambda: second.invoke("providers-export", {"resume": token, "location": DEST}))
    assert remote.calls == calls
    remote.fail = None
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(client.invoke, "providers-export", {"resume": token}, invocation_id=iid)
                   for client, iid in ((second, "same"), (third, "also-resume"))]
        reports = [f.result(timeout=10).text for f in futures]
    assert all(prepared.sha256 in report and "entry count: 0" in report for report in reports)
    assert remote.calls[len(calls):] == [("publish", DEST, "providers"), ("fetch", DEST, "providers")]
    assert len(remote.objects) == 1
    transitions = {line.transition: line for line in sharing_events(cfg.operations_root) if hasattr(line, "sha256")}
    assert set(transitions) == {"prepared", "completed"}
    assert transitions["completed"].prepared == token
    rmtree(cfg.sharing_root)
    replay(registry, cfg.operations_root, artifacts=True)
    assert registry.unfinished_exports(DEST) == ()
    calls = list(remote.calls)
    assert prepared.sha256 in second.invoke("providers-export", {"resume": token}).text
    assert remote.calls == calls


def test_corrupt_preparation_refuses_and_cross_kind_pending_blocks_fresh(rig):
    cfg, registry, remote, open_rig = rig

    def seed(ctx, writer):
        obj = EvidenceStore(cfg.operations_root).install(encode(Envelope("catalog", cfg.world.world_id, None, ())))
        writer.record_artifact(ArtifactEvidence("catalog", obj.sha256, obj.size, DEST, None, None),
                               transition="prepared")
        return ()

    d, s = open_rig(seed)
    d.invoke("seed", {}, invocation_id="seed-catalog")
    token = f"{s.session_id}:seed-catalog"
    assert token in refused(lambda: d.invoke("providers-export", {"location": DEST})).message
    for unmatched in (token, f"{s.session_id}:missing"):
        mismatch = refused(lambda: d.invoke("providers-export", {"resume": unmatched}))
        assert mismatch.code == "invalid-input" and unmatched in mismatch.message
    remote.fail = "read"
    location = DEST + "/other"
    assert "pending" in refused(lambda: d.invoke("providers-export", {"location": location})).message
    pending, = registry.unfinished_exports(location)
    path = cfg.operations_root / "sharing-evidence" / "sha256" / pending.sha256
    path.write_bytes(b"x" * pending.size)
    calls = list(remote.calls)
    assert pending.token in refused(lambda: d.invoke("providers-export", {"resume": pending.token})).message
    assert remote.calls == calls


@pytest.mark.parametrize("boundary", ["prepared", "completed"])
def test_interrupted_ledger_append_keeps_only_committed_evidence(rig, monkeypatch, boundary):
    from beliefs.session.writer import ScopedWriter

    cfg, registry, remote, open_rig = rig
    client, session = open_rig()
    original = ScopedWriter.record_artifact

    def interrupted(writer, evidence, *, transition):
        if transition == boundary:
            raise OSError("interrupted before ledger append")
        return original(writer, evidence, transition=transition)

    with monkeypatch.context() as fault:
        fault.setattr(ScopedWriter, "record_artifact", interrupted)
        if boundary == "prepared":
            with pytest.raises(OSError, match="interrupted"):
                client.invoke("providers-export", {"location": DEST})
            assert sharing_events(cfg.operations_root) == ()
            assert len(list((cfg.operations_root / "sharing-evidence" / "sha256").iterdir())) == 1
            assert remote.calls == []
        else:
            result = refused(lambda: client.invoke("providers-export", {"location": DEST}, invocation_id="cut"))
            assert f"{session.session_id}:cut" in result.message
            assert len(remote.objects) == 1
    if boundary == "completed":
        pending, = registry.unfinished_exports(DEST)
        result = client.invoke("providers-export", {"resume": pending.token}).text
        assert pending.sha256 in result
        assert len(remote.objects) == 1
        assert [line.transition for line in sharing_events(cfg.operations_root)] == ["prepared", "completed"]


@pytest.mark.parametrize("transition", ["prepared", "completed"])
def test_terminal_ledger_sync_failure_reports_recovery_without_further_append(rig, monkeypatch, transition):
    from beliefs.session.ledger import LedgerWriter

    cfg, _, remote, open_rig = rig
    first, session = open_rig(terminal=True)
    original = LedgerWriter.append
    seen = []

    def failed_sync(_fd):
        raise OSError("interrupted at ledger fsync")

    def cut(writer, line):
        seen.append(line["line"])
        if line["line"] == "artifact" and line["transition"] == transition:
            with monkeypatch.context() as fault:
                fault.setattr(os, "fsync", failed_sync)
                return original(writer, line)
        return original(writer, line)

    with monkeypatch.context() as fault:
        fault.setattr(LedgerWriter, "append", cut)
        result = refused(lambda: first.invoke("providers-export", {"location": DEST}, invocation_id="cut"))
    token = f"{session.session_id}:cut"
    prepared = next(event for event in sharing_events(cfg.operations_root) if event.transition == "prepared")
    assert result.code == "outcome-unknown"
    assert token in result.message and prepared.sha256 in result.message
    assert seen[-1] == "artifact" and "invocation-close" not in seen
    assert len(remote.objects) == (1 if transition == "completed" else 0)
    with pytest.raises(SessionLedgerFailed):
        session.close()
    second, _ = open_rig()
    receipt = second.invoke("providers-export", {"resume": token}).text
    assert prepared.sha256 in receipt and len(remote.objects) == 1
    assert [event.transition for event in sharing_events(cfg.operations_root)].count("completed") == 1
