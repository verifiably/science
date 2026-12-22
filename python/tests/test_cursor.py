import base64
import json

import pytest

from science.cursor import (
    MAX_CURSOR_BYTES, MIN_OUTPUT_BUDGET, ReadCursor, WriteCursor, decode, encode,
)
from science.refusal import Refused

U64_MAX = 2**64 - 1


def test_round_trip_both_forms():
    r = ReadCursor("status", "a" * 64, "b" * 64, 3, 17)
    w = WriteCursor("c" * 32, "x" * 64, "d" * 64, 0, 0)
    assert decode(encode(r)) == r
    assert decode(encode(w)) == w


def test_maximal_cursor_fits_published_bound():
    r = ReadCursor("x" * 32, "f" * 64, "f" * 64, U64_MAX, U64_MAX)
    w = WriteCursor("f" * 32, "z" * 64, "f" * 64, U64_MAX, U64_MAX)
    assert len(encode(r).encode()) <= MAX_CURSOR_BYTES
    assert len(encode(w).encode()) <= MAX_CURSOR_BYTES
    assert MIN_OUTPUT_BUDGET > MAX_CURSOR_BYTES


@pytest.mark.parametrize("junk", ["", "scur1.", "nope", "scur1.!!!!", "scur2.AAAA",
                                  "scur1." + "A" * 4096, "scur1.\ud800", None])
def test_garbage_refuses_unknown_cursor(junk):
    with pytest.raises(Refused) as e:
        decode(junk)
    assert e.value.refusal.code == "unknown-cursor"


def _hand_encode(raw: dict) -> str:
    return "scur1." + base64.urlsafe_b64encode(
        json.dumps(raw, sort_keys=True, separators=(",", ":")).encode()).decode().rstrip("=")


def test_field_bounds_enforced_on_decode():
    over_long = {"f": "r", "c": "s" * 33, "i": "a" * 64, "r": "b" * 64, "b": 1, "o": 1}
    with pytest.raises(Refused):
        decode(_hand_encode(over_long))


def test_boolean_position_refused():
    forged = {"f": "r", "c": "status", "i": "a" * 64, "r": "b" * 64, "b": True, "o": 0}
    with pytest.raises(Refused) as e:
        decode(_hand_encode(forged))
    assert e.value.refusal.code == "unknown-cursor"


@pytest.mark.parametrize("raw", [
    {"f": "r", "c": "status", "i": "a" * 64, "r": "b" * 64, "b": 0, "o": 0, "x": 1},
    {"f": "r", "c": "status", "i": "a" * 64, "r": "b" * 64, "b": 0},
    {"f": "w", "s": "a" * 32, "n": "run", "r": "b" * 64, "b": 0, "o": 0, "c": "status"},
])
def test_variant_keys_must_be_exact(raw):
    with pytest.raises(Refused) as e:
        decode(_hand_encode(raw))
    assert e.value.refusal.code == "unknown-cursor"


def test_duplicate_cursor_key_refused():
    payload = (b'{"f":"r","c":"status","i":"' + b"a" * 64
               + b'","r":"' + b"b" * 64 + b'","b":0,"o":0,"o":1}')
    token = "scur1." + base64.urlsafe_b64encode(payload).decode().rstrip("=")
    with pytest.raises(Refused) as e:
        decode(token)
    assert e.value.refusal.code == "unknown-cursor"


def test_budget_floor_refused_in_schema(tmp_path):
    from science.schema import DeclarationError, load_declaration
    toml = f'''\
schema_version = 1
name = "tiny"
purpose = "p"
write_class = "read-only"
output_budget = {MIN_OUTPUT_BUDGET - 1}
'''
    d = tmp_path / "tiny"
    d.mkdir()
    (d / "command.toml").write_text(toml)
    (d / "prompt.md").write_text("x")
    with pytest.raises(DeclarationError) as e:
        load_declaration(d, kind_acts={}, contract_kinds=frozenset())
    assert "MIN_OUTPUT_BUDGET" in str(e.value)


def test_standing_cursor(certified_work):
    from dataclasses import replace
    from helpers.analysis import assess_target
    from helpers.reservation import event_facet, event_node, hold_record
    from helpers.world import build_belief_world, open_rig

    cfg = build_belief_world(certified_work)
    address, _ = assess_target(cfg, certified_work)
    with open_rig(cfg, ("belief", "record")) as (dispatcher, _):
        with pytest.raises(Refused, match="invalid-input"):
            dispatcher.invoke("record", {"address": address, "chain": "test"})
        decl = dispatcher._decls["belief"]
        dispatcher._decls["belief"] = replace(decl, output_budget=MIN_OUTPUT_BUDGET + 180)
        args = {"proposition": "proposition:p1", "chain": "test"}
        first = dispatcher.invoke("belief", args).text
        cursor = first.rsplit("cursor ", 1)[1].strip()
        parts = []
        text = first
        while "continue with cursor " in text:
            parts.append(text.split("continue with cursor ")[0])
            text = dispatcher.invoke("belief", args, cursor=text.rsplit("cursor ", 1)[1].strip()).text
            assert len(parts) < 25
        assert "evidence standing" in "".join([*parts, text]).replace("\n", "")
        hold_record(cfg.write_root, cfg.profile, event_node(event_facet(), actor="fixture"))
        with pytest.raises(Refused, match="stale-cursor"):
            dispatcher.invoke("belief", args, cursor=cursor)
