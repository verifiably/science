"""Reader commands through the dispatcher and the durable sharing ledger."""
from contextlib import closing
from dataclasses import replace
from importlib import import_module
from importlib.util import find_spec
from pathlib import Path

import pytest

from helpers.commons import FIXTURE_PROTOCOLS, GIT_ENV, Remotes, refused
from helpers.world import build_two_corpus_world
from science import publication
from science.config import ReadContext
from science.dispatch import Dispatcher
from science.evidence import EVIDENCE_LIMIT, EvidenceStore
from science.schema import Declaration, InputSpec, WriteClass
from science.session import open_session
from science.sharing import SharingRegistry, replay, sharing_events
from science.side_artifacts import Envelope, digest, encode
from test_providers_export import Remote
from test_sharing_replay import artifact as artifact_line, write_session
from test_side_artifacts import AUTHOR, CORPUS, HEAD, OTHER, catalog_entry, provider, summary

LOCATION = "https://remote.test/exports"
SECOND = "https://remote.test/second"


@pytest.fixture
def reader(certified_work, monkeypatch):
    cfg = replace(build_two_corpus_world(certified_work), sharing_root=certified_work / "sharing")
    registry = SharingRegistry(cfg.sharing_root)
    remote = Remote()
    monkeypatch.setattr(publication, "transport_for", lambda *_: remote)
    with closing(open_session(cfg)) as session:
        def dispatcher(name, fields, *, config, write):
            module = f"science.commands.{name.replace('-', '_')}"
            assert find_spec(module) is not None, f"reader handler {name} is missing"
            options = tuple(InputSpec(field, "string", write, field) for field in fields)
            mode = "sharing" if write else "read-only"
            declaration = Declaration(name, name, WriteClass(mode), 32768, options, (), Path("."))
            return Dispatcher((declaration,), {name: import_module(module).handle}, ReadContext.open(config),
                              session=session)

        def invoke(name, *, config=cfg, **inputs):
            fields = {
                "follow": ("location", "kind", "artifact"),
                "providers-import": ("artifact",),
                "find": ("world", "dataset", "proposition", "term"),
            }
            return dispatcher(name, fields[name], config=config, write=name != "find").invoke(name, inputs).text

        yield cfg, registry, remote, invoke


def test_follow_real_git_then_repeat_offline(reader, tmp_path, monkeypatch):
    cfg, registry, _, invoke = reader
    remotes = Remotes(tmp_path)
    monkeypatch.undo()
    monkeypatch.setattr(publication, "REMOTE_FOR", remotes.remote_for)
    monkeypatch.setattr(publication, "GIT_ENV", GIT_ENV)
    monkeypatch.setattr(publication, "PROTOCOLS", FIXTURE_PROTOCOLS)
    destination = publication.require_remote_location(LOCATION)
    entry = catalog_entry()
    entry["inclusions"][0]["reason"] = "x"
    envelope = Envelope("catalog", AUTHOR, None, (entry,))
    entry["inclusions"][0]["reason"] *= EVIDENCE_LIMIT - len(encode(envelope)) + 1
    data = encode(envelope)
    assert len(data) == EVIDENCE_LIMIT
    published = publication.provider_transport(cfg, destination).publish_object(destination, "catalog", data)

    report = invoke("follow", location=LOCATION, kind="catalog", artifact=published.sha256)
    assert AUTHOR in report and "entry count: 1" in report and "predecessor: none" in report
    assert EvidenceStore(cfg.operations_root).read(published.sha256, len(data)) == data
    (receipt,) = registry.follows()
    assert receipt.sha256 == published.sha256

    def offline(*args):
        pytest.fail("exact repeat tried remote transport")

    (cfg.sharing_root / "follows.json").unlink()
    monkeypatch.setattr(publication, "transport_for", offline)
    assert report.split("Follow receipt:")[1] == invoke(
        "follow", location=LOCATION, kind="catalog", artifact=published.sha256).split("Follow receipt:")[1]
    assert [event.transition for event in sharing_events(cfg.operations_root)] == ["followed"]
    assert registry.follows() == (receipt,)


@pytest.mark.parametrize("case", ["location", "kind", "digest input", "digest mismatch", "wrong kind", "nested URL", "size"])
def test_follow_refuses_invalid_input_before_evidence(reader, case):
    cfg, registry, remote, invoke = reader
    good = encode(Envelope("providers", AUTHOR, None, (provider(),)))
    data = {
        "wrong kind": encode(Envelope("catalog", AUTHOR, None, ())),
        "nested URL": good.replace(b"https://example.org/repo", b"http://example.org/repo"),
        "size": b"x" * (EVIDENCE_LIMIT + 1),
    }.get(case, good)
    sha256 = "0" * 64 if case == "digest mismatch" else digest(data)
    remote.objects[LOCATION, "providers", sha256] = data
    args = dict(location=LOCATION, kind="providers", artifact=sha256)
    overrides = {"location": {"location": "/tmp/list"}, "kind": {"kind": "other"},
                 "digest input": {"artifact": "../object"}}
    outcome = refused(lambda: invoke("follow", **(args | overrides.get(case, {}))))
    assert outcome.code == "invalid-input"
    if case in overrides:
        assert remote.calls == []
    assert not registry.follows() and not sharing_events(cfg.operations_root)
    assert not (cfg.operations_root / "sharing-evidence").exists()


def test_import_older_follow_unions_sources_and_replays_offline(reader, monkeypatch):
    cfg, registry, remote, invoke = reader
    first = remote.add(encode(Envelope("providers", AUTHOR, None, (provider(location=LOCATION),))))
    second = remote.add(encode(Envelope("providers", AUTHOR, first, (
        provider(location=LOCATION), provider(location=SECOND),
    ))))
    assert refused(lambda: invoke("providers-import", artifact=first)).code == "invalid-input"
    for sha256 in (first, second):
        invoke("follow", location=LOCATION, kind="providers", artifact=sha256)

    def offline(*args):
        pytest.fail("provider import tried remote transport")

    monkeypatch.setattr(publication, "transport_for", offline)
    report = invoke("providers-import", artifact=second)
    assert "new candidate" in report.lower() and second in report
    report = invoke("providers-import", artifact=first)
    assert "already known" in report.lower() and first in report and second in report
    binding = registry.bindings()[AUTHOR]
    assert binding.confirmed_locations == ()
    assert [(pair.location, pair.via) for pair in binding.pairs] == [
        (LOCATION, tuple(sorted((first, second)))), (SECOND, (second,)),
    ]
    assert [line.sha256 for line in sharing_events(cfg.operations_root) if line.transition == "imported"] == [second, first]
    rebuilt = SharingRegistry(cfg.sharing_root.with_name("rebuilt"))
    replay(rebuilt, cfg.operations_root, artifacts=True)
    assert rebuilt.bindings() == registry.bindings()


def test_find_intersects_active_sources_without_using_projection(reader):
    cfg, _, remote, invoke = reader

    def follow(reason, previous=None, *, author=AUTHOR, location=LOCATION):
        entry = catalog_entry()
        entry["inclusions"][0]["reason"] = reason
        if author != AUTHOR:
            for row in (*entry["locations"], *entry["pin_sources"], *entry["inclusions"], *entry["execution"],
                        *entry["datasets"][0]["locations"], *entry["datasets"][0]["redistribution"]):
                row["from"] = "9" * 64
        evidence = None if author != AUTHOR else (summary(),)
        data = encode(Envelope("catalog", author, previous, (entry,), reproducibility=evidence))
        sha256 = digest(data)
        remote.objects[location, "catalog", sha256] = data
        invoke("follow", location=location, kind="catalog", artifact=sha256)
        return sha256

    first = follow("Original inclusion")
    other = follow("Different publisher", first, author=OTHER)
    assert first in invoke("find")
    second = follow("Successor inclusion", first)
    sibling = follow("Sibling inclusion", first)
    (cfg.sharing_root / "follows.json").unlink()
    expected = dict(world=AUTHOR, dataset="dataset:one", proposition="proposition:one", term="HGNC:42")
    report = invoke("find", **expected)
    for token in (second, sibling, other, CORPUS, HEAD, "Successor inclusion", "Sibling inclusion",
                  "Different publisher", "https://example.org/repo", "verification:checked"):
        assert token in report
    assert first not in report and "Original inclusion" not in report
    assert not (cfg.sharing_root / "follows.json").exists()
    for key, value in expected.items():
        assert CORPUS not in invoke("find", **(expected | {key: value + "-other"}))
    assert follow("Original inclusion", location=SECOND) == first
    report = invoke("find", **expected)
    assert first in report and SECOND in report


def test_reader_refuses_same_size_damaged_evidence(reader):
    cfg, _, remote, invoke = reader
    data = encode(Envelope("providers", AUTHOR, None, (provider(),)))
    artifact = remote.add(data)
    args = dict(location=LOCATION, kind="providers", artifact=artifact)
    invoke("follow", **args)
    evidence = cfg.operations_root / "sharing-evidence" / "sha256" / artifact
    evidence.write_bytes(data.replace(AUTHOR.encode(), OTHER.encode()))
    for call in (lambda: invoke("follow", **args), lambda: invoke("providers-import", artifact=artifact)):
        outcome = refused(call)
        assert outcome.code == "read-unavailable" and artifact in outcome.message
    assert [event.transition for event in sharing_events(cfg.operations_root)] == ["followed"]


@pytest.mark.parametrize("has_valid_receipt", [False, True])
def test_import_refuses_inconsistent_follow_receipt_before_recording(reader, has_valid_receipt):
    cfg, registry, _, invoke = reader
    data = encode(Envelope("providers", AUTHOR, None, (provider(),)))
    stored = EvidenceStore(cfg.operations_root).install(data)
    if has_valid_receipt:
        write_session(cfg.operations_root, "1" * 32, artifact_line(stored, "followed"))
    write_session(cfg.operations_root, "2" * 32,
                  artifact_line(stored, "followed", location=SECOND, predecessor="f" * 64),
                  invocation="wrong-receipt")
    outcome = refused(lambda: invoke("providers-import", artifact=stored.sha256))
    assert outcome.code == "read-unavailable"
    assert "wrong-receipt" in outcome.message and stored.sha256 in outcome.message
    assert all(event.transition == "followed" for event in sharing_events(cfg.operations_root))
    assert registry.bindings() == {}


def test_reader_writes_need_a_sharing_root(reader):
    cfg, _, _, invoke = reader
    config = replace(cfg, sharing_root=None)
    sha256 = "1" * 64
    for execute in (
        lambda: invoke("follow", config=config, location=LOCATION, kind="providers", artifact=sha256),
        lambda: invoke("providers-import", config=config, artifact=sha256),
    ):
        outcome = refused(execute)
        assert outcome.code == "invalid-input" and "sharing_root" in outcome.message
    assert not sharing_events(cfg.operations_root)


@pytest.mark.parametrize("same_session", [False, True])
def test_provider_import_replays_after_clock_steps_back(reader, monkeypatch, same_session):
    cfg, registry, remote, invoke = reader
    data = encode(Envelope("providers", AUTHOR, None, (provider(),)))
    artifact = remote.add(data)
    followed_at = "2026-12-01T12:00:01Z"
    imported_at = "2026-12-01T12:00:00Z"
    if same_session:
        monkeypatch.setattr("beliefs.session.writer.utc_now", lambda: followed_at)
        invoke("follow", location=LOCATION, kind="providers", artifact=artifact)
    else:
        stored = EvidenceStore(cfg.operations_root).install(data)
        write_session(cfg.operations_root, "1" * 32,
                      artifact_line(stored, "followed", location=LOCATION, at=followed_at))

    monkeypatch.setattr("beliefs.session.writer.utc_now", lambda: imported_at)
    assert "New candidate" in invoke("providers-import", artifact=artifact)
    assert {line.transition: line.at for line in sharing_events(cfg.operations_root)} == {
        "followed": followed_at, "imported": imported_at,
    }
    rebuilt = SharingRegistry(cfg.sharing_root.with_name("rebuilt"))
    replay(rebuilt, cfg.operations_root, artifacts=True)
    assert rebuilt.bindings() == registry.bindings()
    pair, = rebuilt.bindings()[AUTHOR].pairs
    assert pair.via == (artifact,) and pair.confirmed_at is None
