"""The `sharing` write class: ledger sharing lines through kernel doors, and a pin
report rebuilt from them."""
import dataclasses
import json

import pytest

from helpers.commons import refused
from helpers.synthetic import PROBE_LOCATION, PROBE_WORLD, probe_evidence, synthetic_decls_and_handlers
from helpers.world import build_fixture_world, fixture_proposition_node
from science.cursor import MIN_OUTPUT_BUDGET
from science.dispatch import Dispatcher, HandlerContractViolation
from science.refusal import CODES, Refusal, Refused
from science.render import AuditViolation
from science.report import Text, pin_block, serialize_block

CID = "a" * 32


@pytest.fixture
def rig(certified_work):
    from science.config import ReadContext
    from science.session import open_session

    cfg = build_fixture_world(certified_work)
    decls, handlers = synthetic_decls_and_handlers()
    session = open_session(cfg)
    dispatcher = Dispatcher(decls, handlers, ReadContext.open(cfg), session=session)
    try:
        yield dispatcher, session, cfg
    finally:
        session.close()


def _lines(cfg, session, kind):
    from beliefs.session import ledger_path
    text = ledger_path(cfg.operations_root, session.session_id).read_text()
    return [line for line in map(json.loads, text.splitlines()) if line["line"] == kind]


def _close(cfg, session, iid):
    (close,) = [line for line in _lines(cfg, session, "invocation-close") if line["invocation"] == iid]
    return close["outcome"]


def test_required_for_sharing_is_the_kernel_sharing_requirement():
    from pathlib import Path

    from beliefs.permit import RequiredCapabilities
    from science.schema import Declaration, WriteClass

    share = Declaration("share", "p", WriteClass("sharing"), MIN_OUTPUT_BUDGET, (), (), Path("."))
    dispatcher = Dispatcher((share,), {"share": lambda ctx, writer: ()}, read_context=None, session=object())
    assert dispatcher._required(share) == RequiredCapabilities.sharing()


def test_a_sharing_invocation_reports_exactly_its_ledgered_lines(rig):
    d, session, cfg = rig
    out = d.invoke("share-probe", {"corpus_id": CID}, invocation_id="P" * 8)
    (line,) = session.invocation_sharing("P" * 8)
    assert line.transition == "bound" and line.corpus == CID and line.world == PROBE_WORLD
    assert out.text == serialize_block(pin_block(line))
    assert out.text.startswith(f"[pin] {CID} bound\n")
    assert _close(cfg, session, "P" * 8) == {"done": []}


@pytest.mark.parametrize("forge", [
    lambda block: (dataclasses.replace(block, verdict="forged"),),
    lambda block: (block, block),
    lambda block: (Text("not a pin"),),
])
def test_a_block_the_ledger_does_not_show_is_an_audit_violation(rig, forge):
    d, session, cfg = rig

    def forging(ctx, writer, *, corpus_id):
        line = writer.record_sharing(probe_evidence(corpus_id), transition="bound", verdict="validated")
        return forge(pin_block(line))

    d._handlers["share-probe"] = forging
    with pytest.raises(AuditViolation):
        d.invoke("share-probe", {"corpus_id": CID}, invocation_id="F" * 8)
    # The line is truth: the invocation closed done with it before the audit failed.
    assert _close(cfg, session, "F" * 8) == {"done": []}
    assert len(session.invocation_sharing("F" * 8)) == 1
    assert d.invoke("share-probe", {"corpus_id": CID}, invocation_id="F" * 8).text.startswith(f"[pin] {CID} bound")


def test_a_refusal_after_a_sharing_line_closes_refused_and_keeps_the_line(rig):
    from beliefs.session import open_ledger_reader

    d, session, cfg = rig

    def late(ctx, writer, *, corpus_id):
        writer.record_sharing(probe_evidence(corpus_id), transition="bound", verdict="validated")
        raise Refused(Refusal("world-mismatch", "the candidate claims another world"))

    d._handlers["share-probe"] = late
    refusal = refused(lambda: d.invoke("share-probe", {"corpus_id": CID}, invocation_id="r1"))
    assert refusal.code == "world-mismatch"
    reader = open_ledger_reader(cfg.operations_root, session.session_id)
    assert [line.transition for line in reader.invocation("r1").sharing] == ["bound"]
    assert _close(cfg, session, "r1")["refusal"]["code"] == "world-mismatch"
    d._handlers["share-probe"] = lambda *a, **k: pytest.fail("a replay must not run the handler")
    assert refused(lambda: d.invoke("share-probe", {"corpus_id": CID}, invocation_id="r1")).code == "world-mismatch"


def test_a_kernel_refusal_closes_refused(rig):
    d, session, cfg = rig

    def overreaching(ctx, writer, *, corpus_id):
        writer.add(fixture_proposition_node("sneaky"))  # a sharing writer holds no kinds

    d._handlers["share-probe"] = overreaching
    assert refused(lambda: d.invoke("share-probe", {"corpus_id": CID}, invocation_id="K" * 8)).code == "permit-exceeded"
    assert _close(cfg, session, "K" * 8)["refusal"]["code"] == "permit-exceeded"


@pytest.mark.parametrize("then_refuse", [False, True])
def test_an_act_in_a_sharing_invocation_is_a_handler_defect(rig, then_refuse):
    from beliefs.permit import RequiredCapabilities

    d, session, cfg = rig
    iid = "A" * 8

    def acting(ctx, writer, *, corpus_id):
        # The handler reaches past its writer for one that mints, inside its own invocation.
        session.scoped(RequiredCapabilities.for_kinds(("proposition",), {"proposition": "corpus-write"}), iid).add(
            fixture_proposition_node("stray"))
        if then_refuse:
            raise Refused(Refusal("adopt-conflict", "refused after acting"))
        return ()

    d._handlers["share-probe"] = acting
    with pytest.raises(HandlerContractViolation):
        d.invoke("share-probe", {"corpus_id": CID}, invocation_id=iid)
    # The act is truth: the invocation closed done with its pair.
    assert _close(cfg, session, iid)["done"] == [list(pair) for act in session.invocation_acts(iid)
                                                 for pair in act.record_ids]


def test_replay_of_a_sharing_invocation_re_renders_from_the_ledger(rig):
    d, session, cfg = rig
    first = d.invoke("share-probe", {"corpus_id": CID}, invocation_id="R" * 8)
    d._handlers["share-probe"] = lambda *a, **k: pytest.fail("a replay must not run the handler")
    again = d.invoke("share-probe", {"corpus_id": CID}, invocation_id="R" * 8)
    assert again.text == first.text
    assert len(_lines(cfg, session, "sharing")) == 1


def test_a_long_pin_report_continues_from_the_ledger_without_the_handler(rig):
    d, session, cfg = rig
    probe = dataclasses.replace(d._decls["share-probe"], output_budget=MIN_OUTPUT_BUDGET)
    d._decls["share-probe"] = probe

    def several(ctx, writer, *, corpus_id):
        for transition in ("bound", "mounted", "bound", "mounted"):
            writer.record_sharing(probe_evidence(corpus_id), transition=transition, verdict="validated")
        return ()

    d._handlers["share-probe"] = several
    pages = [d.invoke("share-probe", {"corpus_id": CID}, invocation_id="C" * 8).text]
    d._handlers["share-probe"] = lambda *a, **k: pytest.fail("a continuation must not run the handler")
    while "continue with cursor " in pages[-1]:
        cursor = pages[-1].rsplit("cursor ", 1)[1].strip()
        pages.append(d.invoke("share-probe", {}, cursor=cursor).text)
    assert len(pages) > 1
    body = "".join(page.split("\n… truncated at")[0] for page in pages)
    assert body == "".join(serialize_block(pin_block(line)) for line in session.invocation_sharing("C" * 8))


def test_without_a_session_refuses_permit_exceeded(certified_work):
    from science.config import ReadContext

    decls, handlers = synthetic_decls_and_handlers()
    d = Dispatcher(decls, handlers, ReadContext.open(build_fixture_world(certified_work)))
    refusal = refused(lambda: d.invoke("share-probe", {"corpus_id": CID}))
    assert refusal.code == "permit-exceeded" and refusal.message == "no writer session on this surface"


def test_new_refusal_codes_construct():
    for code in ("pin-unsourced", "world-mismatch", "adopt-conflict"):
        assert code in CODES and Refusal(code, "m").code == code


def test_sharing_replay_reads_the_lines_the_door_wrote(rig):
    from science.sharing import SharingRegistry, replay

    d, session, cfg = rig
    d.invoke("share-probe", {"corpus_id": CID}, invocation_id="B" * 8)
    registry = SharingRegistry(cfg.operations_root.parent / "sharing")
    (written,) = replay(registry, cfg.operations_root, artifacts=False)
    assert written == session.invocation_sharing("B" * 8)[0]
    binding = registry.bindings()[PROBE_WORLD]
    assert binding.confirmed_locations == (PROBE_LOCATION,) and binding.pairs[0].bound_since == written.at
    assert replay(registry, cfg.operations_root, artifacts=False) == ()


def _tail_handler(d, *, count=2, text="historical retention " * 120):
    from science.report import Finding, KeyVals

    tail = (KeyVals("retention predecessor", (("kept", "configuration"),)), Finding(text))

    def sharing(ctx, writer, *, corpus_id):
        for transition in ("bound", "mounted")[:count]:
            writer.record_sharing(probe_evidence(corpus_id), transition=transition, verdict="validated")
        return tail

    d._handlers["share-probe"] = sharing
    return tail


def _tail_path(cfg, session, iid):
    return cfg.operations_root / "tails" / session.session_id / f"{iid}.json"


def test_tail_follows_every_pin_and_replays_historically(rig):
    d, session, cfg = rig
    tail = _tail_handler(d, text="retained at adoption")
    first = d.invoke("share-probe", {"corpus_id": CID}, invocation_id="tail")
    prefix = "".join(serialize_block(pin_block(line)) for line in session.invocation_sharing("tail"))
    assert first.text == prefix + "".join(map(serialize_block, tail))
    assert first.text.count("[pin]") == 2
    assert _close(cfg, session, "tail") == {"done": []}
    d._handlers["share-probe"] = lambda *a, **k: pytest.fail("must replay")
    assert d.invoke("share-probe", {"corpus_id": CID}, invocation_id="tail").text == first.text


def test_pin_and_tail_cursors_continue_through_a_fresh_dispatcher(rig):
    from science.cursor import decode

    d, session, cfg = rig
    tail = _tail_handler(d)
    d._decls["share-probe"] = dataclasses.replace(d._decls["share-probe"], output_budget=MIN_OUTPUT_BUDGET)
    page = d.invoke("share-probe", {"corpus_id": CID}, invocation_id="pages").text
    fresh = Dispatcher(tuple(d._decls.values()), {}, d._ctx)
    pieces, positions = [], []
    while "continue with cursor " in page:
        pieces.append(page.split("\n… truncated at")[0])
        token = page.rsplit("cursor ", 1)[1].strip()
        cursor = decode(token)
        positions.append((cursor.block, cursor.offset))
        expected = d.invoke("share-probe", {}, cursor=token).text
        page = fresh.invoke("share-probe", {}, cursor=token).text
        assert page == expected
    pieces.append(page)
    assert any(block < 2 and offset > 0 for block, offset in positions)
    assert any(block >= 2 and offset > 0 for block, offset in positions)
    assert "".join(pieces) == "".join(serialize_block(pin_block(line)) for line in session.invocation_sharing("pages")) + "".join(map(serialize_block, tail))


@pytest.mark.parametrize("failure", ["serialize", "replace", "directory-fsync"])
def test_tail_write_failure_closes_done_and_retry_preserves_available_commentary(rig, monkeypatch, failure):
    import os
    import stat
    from science import report

    d, session, cfg = rig
    tail = _tail_handler(d, text="historical commentary")
    original_fsync = os.fsync

    def fail(*args, **kwargs):
        raise OSError("injected sidecar failure")

    def fsync(fd):
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            fail()
        original_fsync(fd)

    with monkeypatch.context() as patch:
        if failure == "serialize":
            patch.setattr(report, "tail_to_json", fail)
        elif failure == "replace":
            patch.setattr(report.os, "replace", fail)
        else:
            patch.setattr(report.os, "fsync", fsync)
        with pytest.raises(OSError, match="injected sidecar failure"):
            d.invoke("share-probe", {"corpus_id": CID}, invocation_id="failure")
    assert _close(cfg, session, "failure") == {"done": []}
    assert _tail_path(cfg, session, "failure").exists() == (failure == "directory-fsync")
    prefix = "".join(serialize_block(pin_block(line)) for line in session.invocation_sharing("failure"))
    expected = prefix + ("".join(map(serialize_block, tail)) if failure == "directory-fsync" else "")
    assert d.invoke("share-probe", {"corpus_id": CID}, invocation_id="failure").text == expected


def test_tail_syncs_session_tails_and_operations_directories_on_every_write(rig, monkeypatch):
    import os
    import stat
    from pathlib import Path
    from science import report

    d, session, cfg = rig
    _tail_handler(d, text="short")
    synced = []
    original = os.fsync

    def fsync(fd):
        if stat.S_ISDIR(os.fstat(fd).st_mode):
            synced.append(Path(f"/proc/self/fd/{fd}").resolve())
        original(fd)

    monkeypatch.setattr(report.os, "fsync", fsync)
    expected = [cfg.operations_root / "tails" / session.session_id, cfg.operations_root / "tails", cfg.operations_root]
    for iid in ("first", "second"):
        synced.clear()
        d.invoke("share-probe", {"corpus_id": CID}, invocation_id=iid)
        assert [path for path in synced if path in expected] == expected


def test_lost_tail_makes_cursor_stale_and_replay_renders_all_pins(rig):
    d, session, cfg = rig
    _tail_handler(d)
    d._decls["share-probe"] = dataclasses.replace(d._decls["share-probe"], output_budget=MIN_OUTPUT_BUDGET)
    first = d.invoke("share-probe", {"corpus_id": CID}, invocation_id="lost").text
    cursor = first.rsplit("cursor ", 1)[1].strip()
    _tail_path(cfg, session, "lost").unlink()
    assert refused(lambda: d.invoke("share-probe", {}, cursor=cursor)).code == "stale-cursor"
    d._decls["share-probe"] = dataclasses.replace(d._decls["share-probe"], output_budget=16000)
    assert d.invoke("share-probe", {"corpus_id": CID}, invocation_id="lost").text == "".join(
        serialize_block(pin_block(line)) for line in session.invocation_sharing("lost"))


def test_an_absent_1a_tail_continues_and_replays_as_pins_only(rig):
    d, session, cfg = rig
    _tail_handler(d, text="unused")
    handler = d._handlers["share-probe"]

    def pins(ctx, writer, **inputs):
        handler(ctx, writer, **inputs)
        return ()

    d._handlers["share-probe"] = pins
    d._decls["share-probe"] = dataclasses.replace(d._decls["share-probe"], output_budget=MIN_OUTPUT_BUDGET)
    first = d.invoke("share-probe", {"corpus_id": CID}, invocation_id="old").text
    cursor = first.rsplit("cursor ", 1)[1].strip()
    expected = d.invoke("share-probe", {}, cursor=cursor).text
    _tail_path(cfg, session, "old").unlink()
    assert d.invoke("share-probe", {}, cursor=cursor).text == expected
    assert d.invoke("share-probe", {"corpus_id": CID}, invocation_id="old").text == first


@pytest.mark.parametrize("raw", [None, {}, [{"kind": "pin", "corpus": CID}],
                                 [{"kind": "finding", "text": 3}],
                                 [{"kind": "keyvals", "title": "x", "pairs": [["kept", 3]]}]])
def test_tail_reader_rejects_non_commentary_or_malformed_blocks(raw):
    from science.report import tail_from_json
    with pytest.raises(ValueError):
        tail_from_json(raw)


@pytest.fixture
def mixed_sharing(adopted):
    from helpers.commons import a_identity
    from helpers.synthetic import side_evidence_handler
    from science.config import ReadContext
    from science.session import open_session

    cfg = adopted.b
    decls, handlers = synthetic_decls_and_handlers()
    handlers["share-probe"] = side_evidence_handler
    session = open_session(cfg)
    d = Dispatcher(decls, handlers, ReadContext.open(cfg), session=session)
    try:
        yield d, session, a_identity(adopted.a)["corpus_id"]
    finally:
        session.close()


def test_report_lists_every_event_in_ledger_order(mixed_sharing):
    from science.report import sharing_block

    d, session, cid = mixed_sharing
    d._decls["share-probe"] = dataclasses.replace(d._decls["share-probe"], output_budget=8192)
    output = d.invoke("share-probe", {"corpus_id": cid}, invocation_id="mixed")
    headlines = [line.split()[0] for line in output.text.splitlines() if line.startswith("[")]
    assert headlines == ["[pin]", "[artifact]", "[confirmation]", "[pin]"]
    events = session.invocation_sharing_events("mixed")
    assert output.text == "".join(serialize_block(sharing_block(event)) for event in events)
    assert len(session.invocation_sharing("mixed")) == 2


def test_mixed_replayed_outcome_matches(mixed_sharing):
    d, _, cid = mixed_sharing
    d._decls["share-probe"] = dataclasses.replace(d._decls["share-probe"], output_budget=8192)
    first = d.invoke("share-probe", {"corpus_id": cid}, invocation_id="mixed-replay").text
    assert "[artifact]" in first and "[confirmation]" in first
    d._handlers["share-probe"] = lambda *args, **kwargs: pytest.fail("replay invoked its handler")
    assert d.invoke("share-probe", {"corpus_id": cid}, invocation_id="mixed-replay").text == first


def test_mixed_continuation_page_matches_fresh_report(mixed_sharing):
    from science.report import sharing_block

    d, session, cid = mixed_sharing
    d._decls["share-probe"] = dataclasses.replace(d._decls["share-probe"], output_budget=MIN_OUTPUT_BUDGET)
    pages = [d.invoke("share-probe", {"corpus_id": cid}, invocation_id="mixed-page").text]
    d._handlers["share-probe"] = lambda *args, **kwargs: pytest.fail("continuation invoked its handler")
    while "continue with cursor " in pages[-1]:
        cursor = pages[-1].rsplit("cursor ", 1)[1].strip()
        pages.append(d.invoke("share-probe", {}, cursor=cursor).text)
    assert len(pages) > 1
    events = session.invocation_sharing_events("mixed-page")
    assert "".join(page.split("\n… truncated at")[0] for page in pages) == "".join(
        serialize_block(sharing_block(event)) for event in events
    )


def test_a_handler_cannot_forge_artifact_or_confirmation_blocks(mixed_sharing):
    from science.report import sharing_block

    d, session, cid = mixed_sharing
    authentic = d._handlers["share-probe"]
    d.invoke("share-probe", {"corpus_id": cid}, invocation_id="authentic")
    artifact, confirmation = [sharing_block(event) for event in session.invocation_sharing_events("authentic")[1:3]]
    for iid, block in [("forged-artifact", artifact), ("forged-confirmation", confirmation)]:
        def forged(ctx, writer, **inputs):
            authentic(ctx, writer, **inputs)
            return (block,)

        d._handlers["share-probe"] = forged
        with pytest.raises(AuditViolation, match="sharing tails"):
            d.invoke("share-probe", {"corpus_id": cid}, invocation_id=iid)
        assert len(session.invocation_sharing_events(iid)) == 4
