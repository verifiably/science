from dataclasses import replace
from hashlib import sha256
import json

import pytest

from science.side_artifacts import ArtifactInvalid, Envelope, decode, digest, encode


AUTHOR = "a" * 32
OTHER = "b" * 32
CORPUS = "c" * 32
MARKER = "d" * 32
HEAD = "e" * 64
SOURCE = "f" * 64
VIEW = f"coord:{AUTHOR}@{MARKER}"
AT = "2026-12-01T17:00:00Z"
URL = "https://example.org/repo"


def wire(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()


def observation(**fields):
    return {"url": URL, "observer": AUTHOR, "outcome": "present", "revision": "1" * 40,
            "digest": HEAD, "at": AT, "from": None} | fields


def catalog_entry(**fields):
    return {
        "world": AUTHOR, "corpus_id": CORPUS, "marker": MARKER, "artifact": HEAD, "view": VIEW,
        "supersedes": [["1" * 32, "2" * 32]], "superseded_by": ["3" * 32],
        "locations": [observation()],
        "pin_sources": [{"by": AUTHOR, "kind": "provider", "reference": URL, "from": None}],
        "kinds": {"dataset": 1, "run": 2}, "propositions": ["proposition:one"], "terms": ["HGNC:42"],
        "datasets": [{"identity": "dataset:one", "locations": [observation()],
                      "redistribution": [{"by": AUTHOR, "status": "unknown", "basis": "No terms supplied", "from": None}]}],
        "execution": [{"by": AUTHOR, "run": "run:original", "repository": URL, "commit": "4" * 40,
                       "bundle": "https://example.org/environment", "verification": "verification:checked",
                       "original": "run:original", "replayed": "run:replayed", "scope": "same-environment",
                       "at": AT, "from": None}],
        "inclusions": [{"by": AUTHOR, "reason": "Independent evidence", "relates": [
            {"pin": {"corpus_id": CORPUS, "marker": MARKER, "artifact": HEAD},
             "relation": "addresses-related-question", "reason": "Different cohort"}],
                        "preserves": ["data", "records"], "from": None}],
        "contributed_by": [],
    } | fields


def summary(**fields):
    return {"by": AUTHOR, "from": None,
            "holdings": [{"corpus_id": CORPUS, "marker": MARKER, "artifact": HEAD, "at": AT}],
            "records": [{"reference": "assessment:one", "at": None}],
            "assessments": [{"assessment": "assessment:one", "spec": "analysis-spec:one", "proposition": "proposition:one",
                             "verifications": ["verification:checked"], "scope": "same-environment", "outcome": "passed",
                             "producing_worlds": [AUTHOR, OTHER], "opposite": ["assessment:other"]}]} | fields


def catalog(**fields):
    return {"kind": "catalog", "version": 1, "author": AUTHOR, "predecessor": SOURCE,
            "entries": [catalog_entry()], "screening": []} | fields


def provider(**fields):
    return {"world": AUTHOR, "location": URL, "confirmed_at": AT, "via": [SOURCE]} | fields


def providers(**fields):
    return {"kind": "providers", "version": 1, "author": AUTHOR, "predecessor": None,
            "entries": [provider()]} | fields


@pytest.mark.parametrize("value", [
    catalog(reproducibility=[summary()], screening=[{"by": AUTHOR, "subject": "GSE123", "decision": "excluded",
            "reason": "Évidence ineligible", "overlap_basis": None, "at": AT, "from": None}]),
    providers(entries=[provider(), provider(world=OTHER, via=[])]),
])
def test_round_trip_is_byte_identical(value):
    data = wire(value)
    restored = decode(data, kind=value["kind"])
    assert encode(restored) == data
    assert digest(data) == sha256(data).hexdigest()


def test_aggregated_entry_round_trip():
    entry = catalog_entry(contributed_by=[SOURCE])
    entry["locations"].append(observation(observer=OTHER, **{"from": SOURCE}))
    for field in ("inclusions", "pin_sources", "execution"):
        entry[field].append(entry[field][0] | {"by": OTHER, "from": SOURCE})
    for field in ("locations", "pin_sources", "execution"):
        entry[field].sort(key=wire)
    reports = sorted([summary(), summary(**{"by": OTHER, "from": SOURCE})], key=wire)
    data = wire(catalog(entries=[entry], reproducibility=reports))
    assert encode(decode(data, kind="catalog")) == data


def test_every_field_participates_in_set_order():
    entry = catalog_entry()
    entry["locations"].append(observation(revision="5" * 40))
    entry["execution"].append(entry["execution"][0] | {"repository": "https://example.org/other"})
    for field in ("locations", "execution"):
        entry[field].sort(key=wire)
    data = wire(catalog(entries=[entry]))
    assert encode(decode(data, kind="catalog")) == data
    for field in ("locations", "execution"):
        reversed_entry = entry | {field: entry[field][::-1]}
        with pytest.raises(ArtifactInvalid, match="canonical"):
            decode(wire(catalog(entries=[reversed_entry])), kind="catalog")


def test_encode_orders_providers_by_world_and_location():
    entries = (provider(world=OTHER), provider(), provider(location="https://example.org/another"))
    first = Envelope(kind="providers", author=AUTHOR, predecessor=None, entries=entries)
    second = replace(first, entries=entries[::-1])
    expected = wire(providers(entries=[entries[2], entries[1], entries[0]]))
    assert encode(first) == encode(second) == expected


def test_empty_assessments_are_distinct_from_absent_summary():
    absent = wire(catalog())
    empty = wire(catalog(reproducibility=[summary(assessments=[])]))
    assert decode(absent, kind="catalog").reproducibility is None
    assert decode(empty, kind="catalog").reproducibility[0]["assessments"] == []
    assert encode(decode(empty, kind="catalog")) == empty


@pytest.mark.parametrize("outcome,observed,valid", [
    ("present", HEAD, True), ("absent", None, True), ("present", None, False),
    ("present", SOURCE, False), ("absent", HEAD, False),
])
def test_publication_observation_digest_matches_outcome(outcome, observed, valid):
    data = wire(catalog(entries=[catalog_entry(locations=[observation(outcome=outcome, digest=observed)])]))
    if valid:
        assert encode(decode(data, kind="catalog")) == data
    else:
        with pytest.raises(ArtifactInvalid, match="digest"):
            decode(data, kind="catalog")


@pytest.mark.parametrize("value", [
    providers(version=True), providers(version=2), providers(kind="unknown"), providers(author="short"),
    providers(unexpected=[]), providers(entries=[provider(location="http://example.org")]),
    providers(entries=[provider(location="https://EXAMPLE.org")]), providers(entries=[provider(confirmed_at="tomorrow")]),
    providers(entries=[provider(via=[SOURCE, SOURCE])]), providers(entries=[provider(), provider(via=[])]),
    providers(entries=[provider(world=OTHER), provider()]), providers(entries=[{"world": AUTHOR}]),
    catalog(entries=[catalog_entry(marker="bad")]), catalog(entries=[catalog_entry(view=f"coord:{AUTHOR}")]),
    catalog(entries=[catalog_entry(kinds={"dataset": False})]), catalog(entries=[catalog_entry(kinds={"dataset": 0.5})]),
    catalog(entries=[catalog_entry(propositions=["proposition:one", "proposition:one"])]),
    catalog(entries=[catalog_entry(), catalog_entry(world=OTHER)]),
    catalog(entries=[catalog_entry(locations=[observation(observer=OTHER)])]),
])
def test_refuses_malformed_or_noncanonical_envelopes(value):
    kind = "catalog" if "screening" in value else "providers"
    with pytest.raises(ArtifactInvalid):
        decode(wire(value), kind=kind)


def test_refuses_contradictory_related_pin():
    entry = catalog_entry()
    entry["inclusions"][0]["relates"][0]["pin"]["marker"] = AUTHOR
    with pytest.raises(ArtifactInvalid, match="contradict"):
        decode(wire(catalog(entries=[entry])), kind="catalog")


@pytest.mark.parametrize("data", [b"\xff", b'{"author":"x","author":"y"}', b"NaN", b"[]",
                                   b"[" * 1500, b" " * 4_194_305, wire(providers()) + b"\n"])
def test_refuses_bad_wire_before_use(data):
    with pytest.raises(ArtifactInvalid):
        decode(data, kind="providers")


def test_refuses_wrong_kind():
    with pytest.raises(ArtifactInvalid, match="kind"):
        decode(wire(catalog()), kind="providers")
