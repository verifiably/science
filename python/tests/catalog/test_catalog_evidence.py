"""Catalog facts come from held publications, kernel reads and local verify acts."""
from dataclasses import replace
from datetime import datetime, timezone

import pytest
from beliefs import stored
from beliefs.runrecord import decode_run_closure
from beliefs.verify import decode_verification

from helpers.commons import DATA_A, LOC_A, a_identity
from helpers.world import record_url_observation
from science.config import ReadContext
from science.refusal import Refused
from science.sharing import SharingRegistry, replay
from science.side_artifacts import Envelope, decode, encode

DATA_URL = "https://datasets.test/a.txt"
CODE_URL = "https://code.test/project"
BUNDLE_URL = "https://code.test/environment"


def capture(cfg):
    from science.catalog import capture_evidence

    registry = SharingRegistry(cfg.sharing_root)
    replay(registry, cfg.operations_root, artifacts=True)
    return capture_evidence(ReadContext.open(cfg), registry)


def test_established_publications_and_dated_dataset_evidence(verified, tmp_path, monkeypatch):
    cfg = verified.b
    ids = a_identity(verified.a)
    record_url_observation(cfg.write_root, cfg.store_root, cfg.profile, DATA_A, DATA_URL, tmp_path, monkeypatch)
    host = ReadContext.open(cfg).write_view()
    obs_node, = [node for node in host.iter_stored() if node.kind == "holdings-observation"
                 and getattr(stored.holdings_observation_value(node).location, "url", None) == DATA_URL]
    obs = stored.holdings_observation_value(obs_node)
    assert obs.observer != cfg.world.world_id

    facts = capture(cfg)
    entry, = facts.entries()
    assert entry["corpus_id"] == ids["corpus_id"]
    assert entry["world"] == ids["world"]
    assert entry["artifact"] == ids["artifact"]
    assert entry["locations"][0]["url"] == LOC_A
    assert entry["locations"][0]["revision"] is None
    assert ids["proposition"] in entry["propositions"]
    assert entry["terms"]
    envelope = Envelope("catalog", cfg.world.world_id, None, (entry,), reproducibility=(facts.summary(),))
    data = encode(envelope)
    parsed = decode(data, kind="catalog")
    dataset = next(item for item in parsed.entries[0]["datasets"] if item["identity"] == ids["dataset"])
    assert dataset["locations"] == [{"url": DATA_URL, "at": obs.observed_at, "from": None, "revision": None,
                                     "observer": cfg.world.world_id, "digest": obs.outcome.digest[7:],
                                     "outcome": "present"}]
    record_times = {item["reference"]: item["at"] for item in parsed.reproducibility[0]["records"]}
    assert record_times[obs_node.id] == obs.observed_at
    run_node = facts.views[ids["corpus_id"]].get(ids["run"])
    assert record_times[ids["run"]] == decode_run_closure(run_node).occurrence.started_at
    assert dataset["redistribution"][0]["status"] == "unknown"
    assessment = next(item for item in parsed.reproducibility[0]["assessments"] if item["assessment"] == ids["assessment"])
    assert assessment["scope"] in ("same-environment", "clean-environment")
    assert assessment["outcome"] == "passed"
    assert assessment["producing_worlds"] == sorted((ids["world"], cfg.world.world_id))
    assert not capture(verified.a).entries(), "an unadopted own publication is not an established pin"
    monkeypatch.setattr("science.publication.utc_now", lambda: datetime(2000, 1, 1, tzinfo=timezone.utc).isoformat())
    again = capture(cfg)
    assert data == encode(Envelope("catalog", cfg.world.world_id, None, again.entries(),
                                   reproducibility=(again.summary(),)))


def test_execution_claim_requires_local_verified_selected_run(verified):
    cfg = verified.b
    ids = a_identity(verified.a)
    view = ReadContext.open(cfg).write_view()
    verification, = [node for node in view.iter_stored() if node.kind == "verification"]
    decoded = decode_verification(verification)
    facts = capture(cfg)
    claim = dict(run=ids["run"], verification=verification.id, repository=CODE_URL,
                 commit="1" * 40, bundle=BUNDLE_URL)
    rendered = facts.execution(facts.pins[0].corpus_id, claim)
    assert rendered["scope"] == decoded.scope
    assert rendered["verification"] == verification.id
    assert rendered["original"] == ids["run"]
    assert rendered["replayed"] == stored.typed_ref("run", decoded.replayed)
    assert rendered["by"] == cfg.world.world_id and rendered["from"] is None
    for changes in ({"commit": "main"}, {"run": rendered["replayed"]},
                    {"verification": "verification:" + "e" * 64}, {"repository": "http://code.test/"}):
        with pytest.raises(Refused):
            facts.execution(facts.pins[0].corpus_id, claim | changes)



def test_retained_retired_pin_keeps_fetch_history_and_ignores_intermediate_pins(adopted):
    from test_sharing_replay import old, write_session

    cfg = adopted.b
    ids = a_identity(adopted.a)
    registry = SharingRegistry(cfg.sharing_root)
    prior, = registry.pins()
    mirror = "https://remote.test/old-mirror"
    dated = "2099-01-01T00:00:00Z"
    established = dict(corpus=prior.corpus_id, marker=prior.marker, world=prior.world,
                       artifact=prior.artifact, view=prior.view, source=prior.source.render(), at=dated)
    write_session(cfg.operations_root, "e" * 32,
                  old("fetched", location=mirror, **established),
                  old("retired", location=prior.fetch.location, **established),
                  old("fetched", corpus="1" * 32, at=dated),
                  old("fetched", corpus="2" * 32, at=dated),
                  old("admitted", corpus="2" * 32, at=dated))

    facts = capture(cfg)
    assert facts.pins == (replace(prior, state="retired"),)
    entry, = facts.entries()
    assert entry["corpus_id"] == ids["corpus_id"]
    assert entry["pin_sources"][0]["reference"] == prior.source.reference
    assert {(item["url"], item["at"], item["digest"]) for item in entry["locations"]} == {
        (prior.fetch.location, prior.fetch.at, prior.artifact), (mirror, dated, prior.artifact),
    }


def test_disputed_url_observation_does_not_advertise_dataset(verified, tmp_path, monkeypatch):
    cfg = verified.b
    ids = a_identity(verified.a)
    for content in (DATA_A, b"different"):
        record_url_observation(cfg.write_root, cfg.store_root, cfg.profile, content, DATA_URL, tmp_path, monkeypatch)
    entry, = capture(cfg).entries()
    dataset = next(item for item in entry["datasets"] if item["identity"] == ids["dataset"])
    assert dataset["locations"] == []


def test_producing_world_uses_exact_attribution_or_remains_unknown(adopted):
    facts = capture(adopted.b)
    item, = facts.publications.values()
    ref = next(iter(item.marker.selection))
    origin_id, origin_marker, origin_world = ("1" * 32, "2" * 32, "3" * 32)
    carrier = replace(item, pin=replace(item.pin, corpus_id=origin_id, marker=origin_marker, world=origin_world))
    attributed = replace(item, marker=replace(item.marker, attributions={ref: (origin_id, origin_marker)}))
    exported = replace(facts, publications={item.pin.corpus_id: attributed, origin_id: carrier})
    assert exported._world(item.pin.corpus_id, ref) == origin_world
    assert replace(exported, publications={item.pin.corpus_id: attributed})._world(item.pin.corpus_id, ref) is None


class HeldRecords:
    def __init__(self, records):
        self.records = {node.id: node for node in records}

    def iter_stored(self):
        return iter(self.records.values())

    def holds(self, ref):
        return ref in self.records

    def get(self, ref):
        return self.records[ref]


@pytest.mark.parametrize("kind", ["run", "verification"])
def test_summary_keeps_held_runs_and_reportless_verifications(adopted, kind):
    facts = capture(adopted.b)
    ids = a_identity(adopted.a)
    assessment = facts.views[ids["corpus_id"]].get(ids["assessment"])
    basis = stored.assessment_reference(assessment)
    old_run = stored.run_node("citation", title="Cited report", spec=basis.spec)
    old_verification = stored.verification_node(
        "reported", title="Observed failure", assessment=basis.identity(), assessment_ref=assessment.id,
        scope="clean-environment", verdict="failed",
    )
    record = old_run if kind == "run" else old_verification
    views = facts.views | {facts.write_corpus: HeldRecords((record,))}
    summary = replace(facts, views=views).summary()
    if kind == "run":
        assert {"reference": old_run.id, "at": None} in summary["records"]
        return
    row, = [row for row in summary["assessments"] if row["assessment"] == assessment.id]
    assert row["verifications"] == [old_verification.id]
    assert row["scope"] == "clean-environment" and row["outcome"] == "failed"
    assert facts.author in row["producing_worlds"]


def test_verify_act_remains_execution_evidence_after_interrupted_close(verified):
    import json

    cfg = verified.b
    ids = a_identity(verified.a)
    host = ReadContext.open(cfg).write_view()
    verification, = [node for node in host.iter_stored() if node.kind == "verification"]
    for path in (cfg.operations_root / "sessions").glob("*/ledger.v1"):
        lines = path.read_bytes().splitlines(keepends=True)
        decoded = [json.loads(line) for line in lines]
        for row in decoded:
            if row["line"] == "invocation-open" and row["command"] == "verify":
                stop = next(i for i, line in enumerate(decoded)
                            if line["line"] == "invocation-close" and line["invocation"] == row["invocation"])
                path.write_bytes(b"".join(lines[:stop]))
                break
        else:
            continue
        break
    else:
        pytest.fail("fixture had no verify invocation ledger")
    facts = capture(cfg)
    claim = dict(run=ids["run"], verification=verification.id, repository=CODE_URL,
                 commit="1" * 40, bundle=BUNDLE_URL)
    assert facts.execution(ids["corpus_id"], claim)["verification"] == verification.id


def test_catalog_retains_origin_confirmation_alongside_original_fetch(adopted):
    from test_sharing_replay import confirmation, old, write_session

    cfg = adopted.b
    registry = SharingRegistry(cfg.sharing_root)
    pin, = registry.pins()
    origin = "https://remote.test/confirmed-origin"
    at = "2099-01-01T00:00:00Z"
    identity = dict(corpus=pin.corpus_id, marker=pin.marker, artifact=pin.artifact,
                    world=pin.world, view=pin.view, at=at)
    bound = old("bound", location=origin, **identity)
    confirmed = confirmation(**identity)
    confirmed["location"] = origin
    write_session(cfg.operations_root, "d" * 32, bound, confirmed)
    entry, = capture(cfg).entries()
    assert entry["pin_sources"][0]["reference"] == pin.source.reference
    assert {(row["url"], row["at"]) for row in entry["locations"]} == {
        (pin.fetch.location, pin.fetch.at), (origin, at),
    }



def test_summary_preserves_distinct_verification_groups_and_opposite_direction(adopted):
    facts = capture(adopted.b)
    ids = a_identity(adopted.a)
    existing = facts.views[ids["corpus_id"]].get(ids["assessment"])
    value = stored.assessment_value(existing, profile=adopted.b.profile)

    def assessed(outcome):
        return stored.assessment_node(
            outcome, title=outcome, spec=value.spec, run=f"run:{outcome}", proposition=value.proposition,
            outcome=outcome, interpretation_rule=value.interpretation_rule, target=value.target,
            estimates=value.estimates, uncertainty=value.uncertainty, curves=value.curves,
        )

    supported, refuted, neutral = (assessed(outcome) for outcome in ("supported", "refuted", "inconclusive"))
    identity = stored.assessment_reference(supported).identity()

    def verify(slug, scope, verdict):
        return stored.verification_node(slug, title=slug, assessment=identity, assessment_ref=supported.id,
                                        scope=scope, verdict=verdict)

    reports = (verify("one", "same-environment", "passed"),
               verify("two", "same-environment", "passed"),
               verify("three", "clean-environment", "failed"))
    local = HeldRecords((supported, refuted, neutral, *reports))
    rows = replace(facts, views={facts.write_corpus: local}).summary()["assessments"]
    assert len(rows) == 4
    supported_rows = [row for row in rows if row["assessment"] == supported.id]
    assert {(row["scope"], row["outcome"]): row["verifications"] for row in supported_rows} == {
        ("same-environment", "passed"): sorted(report.id for report in reports[:2]),
        ("clean-environment", "failed"): [reports[2].id],
    }
    assert all(row["opposite"] == [refuted.id] for row in supported_rows)
    other = {row["assessment"]: row for row in rows if row["assessment"] != supported.id}
    assert other[refuted.id]["opposite"] == [supported.id]
    assert other[neutral.id]["opposite"] == []
    assert all(row["verifications"] == [] and row["scope"] is None for row in other.values())
