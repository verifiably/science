"""Catalog aggregation, validation and recovery through the sharing dispatcher."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Event
from dataclasses import replace
import json
from pathlib import Path

import pytest
from beliefs.session import ArtifactEvidence

from helpers.commons import LOC_A, Remotes, a_identity, refused, with_remotes
from science.config import ReadContext
from science.dispatch import Dispatcher
from science.evidence import EvidenceStore
from science.schema import Declaration, InputSpec, WriteClass
from science.session import open_session
from science.sharing import SharingRegistry, sharing_events
from science.side_artifacts import Envelope, decode, digest, encode
from science.transport_git import GitTransport, GitTransportFault

DEST = "https://remote.test/catalogs"
AT = "2026-01-01T00:00:00Z"


def client(cfg, session, seed=None):
    from science.commands.catalog import handle
    from science.commands.providers_export import handle as providers

    def decl(name, inputs):
        return Declaration(name, name, WriteClass("sharing"), 8192,
                           tuple(InputSpec(key, "string", False, key) for key in inputs), (), Path("."))

    declarations = (
        decl("catalog", ("location", "manifest", "resume")),
        decl("providers-export", ("location", "previous", "resume")), decl("seed", ()),
    )
    return Dispatcher(declarations, {"catalog": handle, "providers-export": providers, "seed": seed},
                      ReadContext.open(cfg), session=session)


def raw_pin(ids):
    return {field: ids[field] for field in ("world", "corpus_id", "marker", "artifact")}


def statement(ids, **extra):
    return raw_pin(ids) | {"reason": "Reproducible fixture", "relates": [], "preserves": []} | extra


def put_manifest(path, **values):
    path.write_text(json.dumps(values), encoding="utf-8")
    return {"location": DEST, "manifest": str(path)}


def no_transport(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("invalid or offline request attempted a Git operation")

    for name in ("publish_object", "fetch_object", "probe_corpus"):
        monkeypatch.setattr(GitTransport, name, unexpected)


@pytest.mark.parametrize("case", [
    "unknown", "duplicate-key", "missing-statement", "duplicate-statement", "unknown-pin",
    "bad-late-url", "nine-urls", "unknown-follow", "invalid-screening", "injected-result",
])
def test_manifest_validates_before_any_remote_call(adopted, tmp_path, monkeypatch, case):
    cfg = adopted.b
    ids = a_identity(adopted.a)
    proposed = statement(ids, locations=[LOC_A])
    manifest = {"statements": [proposed]}
    if case == "unknown":
        manifest["other"] = None
    elif case == "missing-statement":
        manifest["statements"] = []
    elif case == "duplicate-statement":
        manifest["statements"] *= 2
    elif case == "unknown-pin":
        proposed["marker"] = "e" * 32
    elif case == "bad-late-url":
        proposed["locations"].append("http://remote.test/invalid")
    elif case == "nine-urls":
        proposed["locations"] = [f"https://remote.test/{i}" for i in range(9)]
    elif case == "unknown-follow":
        manifest["follows"] = ["f" * 64]
    elif case == "invalid-screening":
        manifest["screening"] = [dict(subject="bioproject:x", decision="declined", reason="fixture",
                                      overlap_basis=None, at="no timestamp")]
    elif case == "injected-result":
        proposed["execution"] = [{"run": ids["run"], "scope": "clean-environment"}]
    path = tmp_path / "manifest.json"
    inputs = put_manifest(path, **manifest)
    if case == "duplicate-key":
        path.write_text('{"statements": [], "statements": ' + json.dumps([proposed]) + "}", encoding="utf-8")
    no_transport(monkeypatch)
    before = sharing_events(cfg.operations_root)
    with closing(open_session(cfg)) as session:
        result = refused(lambda: client(cfg, session).invoke("catalog", inputs))
        assert result.code == "invalid-input"
    assert sharing_events(cfg.operations_root) == before


def test_real_git_catalog_recovers_without_the_manifest_or_probes(adopted, tmp_path, monkeypatch):
    cfg = adopted.b
    ids = a_identity(adopted.a)
    path = tmp_path / "manifest.json"
    args = put_manifest(path, statements=[statement(ids, locations=[LOC_A, LOC_A])])
    original = GitTransport.probe_corpus
    instrument = []

    def probe(transport, destination, corpus_id, into):
        instrument.append((destination.locator, corpus_id))
        return original(transport, destination, corpus_id, into)

    fetch = GitTransport.fetch_object

    def broken_readback(transport, destination, kind, sha256):
        raise GitTransportFault("interrupted after remote success")

    monkeypatch.setattr(GitTransport, "probe_corpus", probe)
    with with_remotes(adopted):
        with closing(open_session(cfg)) as first, monkeypatch.context() as fault:
            fault.setattr(GitTransport, "fetch_object", broken_readback)
            result = refused(lambda: client(cfg, first).invoke("catalog", args, invocation_id="prepared"))
            token = f"{first.session_id}:prepared"
            assert token in result.message
        assert instrument == [(LOC_A, ids["corpus_id"])]
        registry = SharingRegistry(cfg.sharing_root)
        prepared, = registry.unfinished_exports(DEST)
        path.unlink()

        def no_probe(*args, **kwargs):
            pytest.fail("resume attempted a new probe")

        monkeypatch.setattr(GitTransport, "probe_corpus", no_probe)
        with closing(open_session(cfg)) as second:
            d = client(cfg, second)
            assert token in refused(lambda: d.invoke("catalog", args)).message
            assert token in refused(lambda: d.invoke("providers-export", {"location": DEST})).message
            assert "only" in refused(lambda: d.invoke("catalog", args | {"resume": token})).message
            report = d.invoke("catalog", {"resume": token}, invocation_id="resumed").text
            assert report == d.invoke("catalog", {"resume": token}, invocation_id="resumed").text
            assert f"digest: {prepared.sha256}" in report
        assert registry.unfinished_exports(DEST) == ()
        complete, = [line for line in sharing_events(cfg.operations_root) if getattr(line, "transition") == "completed"]
        assert complete.prepared == token
        remote = Remotes(adopted.remotes)
        from helpers.commons import FIXTURE_PROTOCOLS, GIT_ENV
        from science.publication import require_remote_location
        t = GitTransport(tmp_path / "read-back", author="test", remote_for=remote.remote_for,
                         protocols=FIXTURE_PROTOCOLS, env=GIT_ENV)
        data = fetch(t, require_remote_location(DEST), "catalog", prepared.sha256).data
        assert digest(data) == prepared.sha256
        entry, = decode(data, kind="catalog").entries
        assert any(obs["revision"] is not None and obs["digest"] == ids["artifact"] for obs in entry["locations"])


def test_no_registry_or_writer_authority_refuses_before_probe(adopted, tmp_path, monkeypatch):
    cfg = adopted.b
    no_transport(monkeypatch)
    args = put_manifest(tmp_path / "manifest.json", statements=[statement(a_identity(adopted.a), locations=[LOC_A])])
    assert refused(lambda: client(cfg, None).invoke("catalog", args)).code == "permit-exceeded"
    with closing(open_session(cfg)) as s:
        assert refused(lambda: client(replace(cfg, sharing_root=None), s).invoke("catalog", args)).code == "invalid-input"


def observed_entry(ids, author, *, reason, preserves, source=None):
    return raw_pin(ids) | {
        "view": f"coord:{'a' * 32}@{'b' * 32}", "supersedes": [], "superseded_by": [],
        "locations": [{"url": LOC_A, "observer": author, "outcome": "present", "revision": None,
                       "digest": ids["artifact"], "at": AT, "from": source}],
        "pin_sources": [], "kinds": {"proposition": 1}, "propositions": [], "terms": [], "datasets": [],
        "execution": [], "inclusions": [{"by": author, "from": source, "reason": reason, "relates": [],
                                          "preserves": preserves}], "contributed_by": [],
    }


def test_diamond_keeps_original_sources_and_immediate_contributors(published, tmp_path):
    cfg = published.a
    ids = a_identity(cfg)
    upstream, left, right = ("1" * 32, "2" * 32, "3" * 32)
    first = encode(Envelope("catalog", upstream, None, (
        observed_entry(ids, upstream, reason="upstream", preserves=["records"]),)))
    first_digest = digest(first)

    def branch(author, outcome, promise):
        entry = observed_entry(ids, upstream, reason="upstream", preserves=["records"], source=first_digest)
        own = observed_entry(ids, author, reason=outcome, preserves=[promise])
        if outcome == "absent":
            own["locations"][0].update(outcome="absent", digest=None)
        for field in ("locations", "inclusions"):
            entry[field] += own[field]
        return encode(Envelope("catalog", author, None, (entry,)))

    objects = (branch(left, "present", "data"), branch(right, "absent", "execution"))
    digests = [digest(data) for data in objects]

    def seed(ctx, writer):
        for data in (first, *objects):
            obj = EvidenceStore(cfg.operations_root).install(data)
            writer.record_artifact(ArtifactEvidence("catalog", obj.sha256, obj.size, DEST, None, None),
                                   transition="followed")
        return ()

    with with_remotes(published), closing(open_session(cfg)) as session:
        d = client(cfg, session, seed)
        d.invoke("seed", {})
        path = tmp_path / "manifest.json"
        first_report = d.invoke("catalog", put_manifest(path, follows=digests, statements=[])).text
        second_report = d.invoke("catalog", put_manifest(path, follows=digests[::-1], statements=[])).text
        exported = [line for line in sharing_events(cfg.operations_root) if line.transition == "completed"]
        assert len(exported) == 2 and exported[0].sha256 == exported[1].sha256
        assert f"digest: {exported[0].sha256}" in first_report and f"digest: {exported[0].sha256}" in second_report
        byte_data = EvidenceStore(cfg.operations_root).read(exported[0].sha256, exported[0].size)
        entry, = decode(byte_data, kind="catalog").entries
        assert entry["contributed_by"] == sorted(digests)
        assert {row["by"]: (row["from"], row["preserves"]) for row in entry["inclusions"]} == {
            upstream: (first_digest, ["records"]), left: (digests[0], ["data"]), right: (digests[1], ["execution"]),
        }
        assert len(entry["inclusions"]) == len(entry["locations"]) == 3
        assert {(row["observer"], row["outcome"]) for row in entry["locations"]} == {
            (upstream, "present"), (left, "present"), (right, "absent"),
        }


def test_fully_merged_relation_conflict_names_the_target_before_destination_lookup(published, tmp_path, monkeypatch):
    cfg = published.a
    author = cfg.world.world_id
    ids = a_identity(cfg)
    target = raw_pin(ids) | {"corpus_id": "f" * 32}
    first = observed_entry(ids, author, reason="first", preserves=[])
    bad_target = {key: target[key] for key in ("corpus_id", "marker", "artifact")} | {"marker": "e" * 32}
    first["inclusions"][0]["relates"] = [{"pin": bad_target, "relation": "addresses-related-question", "reason": "test"}]
    other = observed_entry(target, author, reason="target", preserves=[])
    objects = tuple(encode(Envelope("catalog", author, None, (entry,))) for entry in (first, other))

    def seed(ctx, writer):
        for data in objects:
            obj = EvidenceStore(cfg.operations_root).install(data)
            writer.record_artifact(ArtifactEvidence("catalog", obj.sha256, obj.size, DEST, None, None),
                                   transition="followed")
        return ()

    no_transport(monkeypatch)
    with closing(open_session(cfg)) as session:
        d = client(cfg, session, seed)
        d.invoke("seed", {})
        outcome = refused(lambda: d.invoke("catalog", put_manifest(
            tmp_path / "manifest.json", follows=list(map(digest, objects)), previous="1" * 64,
            statements=[statement(ids, locations=[LOC_A])],
        )))
        assert "contradicts" in outcome.message and target["corpus_id"] in outcome.message


def test_foreign_predecessor_is_checked_before_probes(adopted, tmp_path, monkeypatch):
    cfg = adopted.b
    ids = a_identity(adopted.a)
    foreign = encode(Envelope("catalog", ids["world"], None, ()))
    from science.transport_git import FetchedObject

    def fetched(transport, destination, kind, sha256):
        assert destination.locator == DEST and kind == "catalog" and sha256 == digest(foreign)
        return FetchedObject(foreign, "1" * 40)

    no_transport(monkeypatch)
    monkeypatch.setattr(GitTransport, "fetch_object", fetched)
    with closing(open_session(cfg)) as session:
        outcome = refused(lambda: client(cfg, session).invoke("catalog", put_manifest(
            tmp_path / "manifest.json", previous=digest(foreign), statements=[statement(ids, locations=[LOC_A])],
        )))
        assert "author differs" in outcome.message


@pytest.mark.parametrize("change", ["pending", "drift"])
def test_probe_releases_registry_and_final_lock_rejects_a_changed_basis(adopted, tmp_path, monkeypatch, change):
    from test_sharing_replay import artifact, old, write_session

    cfg = adopted.b
    ids = a_identity(adopted.a)
    registry = SharingRegistry(cfg.sharing_root)
    pin = registry.pin(ids["corpus_id"])
    paused = Event()
    release = Event()
    store = EvidenceStore(cfg.operations_root)
    competing = "7" * 32
    frozen = store.install(encode(Envelope("providers", cfg.world.world_id, None, ())))

    def probe(transport, destination, corpus_id, into):
        paused.set()
        assert release.wait(10)
        return "1" * 40, None

    no_transport(monkeypatch)
    monkeypatch.setattr(GitTransport, "probe_corpus", probe)
    before = {path.name for path in (cfg.operations_root / "sharing-evidence" / "sha256").iterdir()}
    args = put_manifest(tmp_path / "manifest.json", statements=[statement(ids, locations=[LOC_A])])

    def alter_projection_source():
        with SharingRegistry(cfg.sharing_root).locked():
            if change == "pending":
                write_session(cfg.operations_root, competing, artifact(frozen, "prepared", location=DEST))
            else:
                write_session(cfg.operations_root, competing, old(
                    "retired", location=pin.fetch.location, corpus=pin.corpus_id, marker=pin.marker,
                    artifact=pin.artifact, world=pin.world, view=pin.view, source=pin.source.render(),
                    at="2099-01-01T00:00:00Z",
                ))

    with closing(open_session(cfg)) as session, ThreadPoolExecutor(max_workers=2) as pool:
        d = client(cfg, session)
        waiting = pool.submit(refused, lambda: d.invoke("catalog", args))
        try:
            assert paused.wait(10)
            pool.submit(alter_projection_source).result(timeout=5)
        finally:
            release.set()
        outcome = waiting.result(timeout=10)
    if change == "pending":
        assert f"{competing}:step" in outcome.message
    else:
        assert outcome.code == "config-stale"
    assert before == {path.name for path in (cfg.operations_root / "sharing-evidence" / "sha256").iterdir()}
    prepared = [line for line in sharing_events(cfg.operations_root) if line.transition == "prepared"]
    assert len(prepared) == (1 if change == "pending" else 0)



def test_same_url_for_distinct_pins_gets_two_probes(adopted, tmp_path, monkeypatch):
    cfg = adopted.b
    ids = a_identity(adopted.a)
    second = raw_pin(ids) | {"corpus_id": "e" * 32}
    original = encode(Envelope("catalog", ids["world"], None, (
        observed_entry(second, ids["world"], reason="older", preserves=[]),)))
    successor = encode(Envelope("catalog", ids["world"], digest(original), ()))
    calls = []
    real = GitTransport.probe_corpus

    def counted(transport, destination, cid, into):
        calls.append((destination.locator, cid))
        return real(transport, destination, cid, into)

    def seed(ctx, writer):
        for data, previous in ((original, None), (successor, digest(original))):
            obj = EvidenceStore(cfg.operations_root).install(data)
            writer.record_artifact(ArtifactEvidence("catalog", obj.sha256, obj.size, LOC_A, previous, None),
                                   transition="followed")
        return ()

    monkeypatch.setattr(GitTransport, "probe_corpus", counted)
    args = put_manifest(tmp_path / "manifest.json", follows=[digest(original)],
                        statements=[statement(ids, locations=[LOC_A]), statement(second, locations=[LOC_A])])
    with with_remotes(adopted), closing(open_session(cfg)) as session:
        d = client(cfg, session, seed)
        d.invoke("seed", {})
        report = d.invoke("catalog", args).text
        assert "entry count: 2" in report
    assert calls == [(LOC_A, cid) for cid in sorted((ids["corpus_id"], second["corpus_id"]))]


def test_disagreeing_followed_pin_names_both_digests(published, tmp_path, monkeypatch):
    cfg = published.a
    ids = a_identity(cfg)
    author = cfg.world.world_id
    one = observed_entry(ids, author, reason="one", preserves=[])
    two = observed_entry(ids | {"marker": "f" * 32}, author, reason="two", preserves=[])
    objects = tuple(encode(Envelope("catalog", author, None, (entry,))) for entry in (one, two))
    selected = list(map(digest, objects))

    def seed(ctx, writer):
        for data in objects:
            obj = EvidenceStore(cfg.operations_root).install(data)
            writer.record_artifact(ArtifactEvidence("catalog", obj.sha256, obj.size, DEST, None, None),
                                   transition="followed")
        return ()

    no_transport(monkeypatch)
    with closing(open_session(cfg)) as s:
        d = client(cfg, s, seed)
        d.invoke("seed", {})
        result = refused(lambda: d.invoke("catalog", put_manifest(tmp_path / "manifest.json",
                                                                  follows=selected, statements=[])))
    assert all(value in result.message for value in (*selected, one["marker"], two["marker"]))
    assert "marker" in result.message
