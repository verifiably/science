"""The per-host deployment qualification for provider identifiers and UTC-day exposure events.

Run once on each host, in its science checkout, before that host first handles real records in either
new form: `just test-one tests/test_provider_day_qualification.py`. It uses the host's installed
beliefs/science pair on a disposable world: one write and readback of a provider-only source, a
DOI-basis source with a secondary provider key, a correction history, and a second- and a
day-precision event. Record the host, both revisions and the verdict (docs/development.md)."""
from __future__ import annotations

import re

from helpers.reservation import COMMANDS, event_facet, write_payload
from helpers.research import research_rig
from helpers.world import build_fixture_world

NAMES = (*COMMANDS, "source", "source-correct")

# Expected addresses, the science.source-address.v1 digest of each basis.
PROVIDER_ONLY = "source:c6beab64d6c9b865bef98648a7e29e0f0ccce20c5ada6cfdf11d847043269e26"  # provider helioviewer:14
SECONDARY = "source:12b0285ab4cb1c852ba34506e1bd1c886e13d1074a160ee6af42af4b50099079"  # doi 10.48322/45bb-8792
CORRECTED = "source:bc23f34c1b632d7c81d933ba6f03812a07b3321429bb77503888df933e85ae52"  # doi 10.1234/helioviewer-14


def _address(text: str, kind: str) -> str:
    return re.search(rf"{kind}:[0-9a-f]{{64}}", text)[0]


def test_one_fixture_round_trip(certified_work, tmp_path):
    cfg = build_fixture_world(certified_work)
    with research_rig(cfg, NAMES) as (d, ctx):
        held = _address(d.invoke("source", {"title": "Helioviewer source 14", "provider": "helioviewer:14"}).text,
                        "source")
        secondary = _address(d.invoke("source", {"title": "OMNI HRO 1-min", "doi": "10.48322/45bb-8792",
                                                 "provider": "cdaw:UNIVERSAL_ver2"}).text, "source")
        assert (held, secondary) == (PROVIDER_ONLY, SECONDARY)
        corrected = _address(d.invoke("source-correct", {
            "address": held, "doi": "10.1234/helioviewer-14", "grounds": "qualification fixture"}).text, "source")
        assert corrected == CORRECTED
        for args, expected in (({"provider": "helioviewer:14"}, CORRECTED), ({"address": PROVIDER_ONLY}, CORRECTED),
                               ({"doi": ["10.1234/helioviewer-14"]}, CORRECTED),
                               ({"provider": "cdaw:UNIVERSAL_ver2"}, SECONDARY), ({"doi": ["10.48322/45bb-8792"]}, SECONDARY)):
            text = d.invoke("record", args).text
            assert text.count("source:\n") == 1 and f"address: {expected}" in text, args
        node = ctx.write_view().get(CORRECTED)
        assert node.facets["source"]["identifiers"] == {"doi": "10.1234/helioviewer-14", "provider": "helioviewer:14"}
        assert node.deprecated_ids == [PROVIDER_ONLY]
        assert node.facets["identifier-correction"]["entries"][0]["from"] == {"provider": "helioviewer:14"}

        events = {}
        for name, observed_at in (("day", "2026-11-06"), ("second", "2026-11-06T09:15:00Z")):
            facet = event_facet(channel="read", subjects=sorted([CORRECTED, SECONDARY]), observed_at=observed_at,
                                units=[{"start": "2026-10-29T00:00:00Z", "end": "2026-11-06T00:00:00Z"}],
                                **{"class": "qualification"})
            payload = write_payload(tmp_path, facet, name=f"{name}.json")
            events[name] = _address(d.invoke("exposure-event", {"payload": payload}).text, "exposure-event")
        assert events["day"] != events["second"]
        log = d.invoke("exposure-log", {"subject": CORRECTED}).text
        assert log.index(events["day"]) < log.index(events["second"])
        assert "observed at: 2026-11-06\n" in log and "observed at: 2026-11-06T09:15:00Z\n" in log
        for name in events:
            stored = ctx.write_view().get(events[name])
            assert stored.facets["exposure-event"]["observed_at"] == {"day": "2026-11-06",
                                                                       "second": "2026-11-06T09:15:00Z"}[name]
            assert sorted((r.predicate, r.target) for r in stored.relations) == [
                ("exposes", SECONDARY), ("exposes", CORRECTED)]
