from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock
from beliefs.world.view import WorldReadView

import pytest
from beliefs import creation, root, stored
from beliefs.creation import CorpusOrder, CreationOrder, OrderUnavailable, RecordCreation
from beliefs.errors import BuildContended, BuildHold, WorldReadUnavailable
from helpers.world import FIXTURE_AUTHORITY, build_belief_world, build_shared_world_with_evidence, open_rig
from science import holdings
from science.config import ReadContext
from science.refusal import Refused
from science.standing import Unavailable, capture, record_row, rows
from science.standing._order import Order
from science.world_belief import build_over


def test_order_requires_every_holder():
    x = RecordCreation("x", "ux", "one", 1, "ordinary")
    y = RecordCreation("y", "uy", "two", 2, "ordinary")
    a = CorpusOrder("a", "g", "tip", (x, y))
    b = OrderUnavailable("incomplete-view", "b", "absent")
    holders = {"x": ("a",), "y": ("a",)}
    view = Mock(spec=WorldReadView, resolve=lambda s: "x" if s == "old" else s, holders_of=holders.get,
                           get=lambda s: SimpleNamespace(id=s, uid="u" + s))
    order = Order(view, CreationOrder((a, b)))
    assert order.read == ("a",) and order.refused == (b,)
    assert order.before("old", "y") and not order.before("y", "x")
    holders["x"] = ("a", "b")
    assert not order.before("x", "y")
    for other in (replace(x, registration="other"), replace(x, uid="another")):
        assert not Order(view, CreationOrder((a, CorpusOrder("b", "g", "tip", (other,))))).before("x", "y")
    holders["x"] = ("a",)
    for origin in ("import", "publication", "fork-baseline", "replica-baseline", "move", "consolidation",
                   "unestablished"):
        assert not Order(view, CreationOrder((replace(a, records=(replace(x, origin=origin), y)),))).before("x", "y")
    assert not Order(view, CreationOrder((replace(a, records=(replace(x, settlement=2), y)),))).before("x", "y")


def test_one_capture(certified_work, monkeypatch):
    cfg, ids = build_shared_world_with_evidence(certified_work)
    prop = "proposition:shared"
    local = ReadContext.open(replace(cfg, coordination=None))
    ctx = ReadContext.open(cfg)
    with pytest.raises(Refused, match="no-epoch"):
        capture(ctx, prop)
    build_over(cfg, ctx.session_ids())
    for reader, entry in ((local, "capture_local"), (ReadContext.open(cfg), "capture_world")):
        opened = []
        original = getattr(creation, entry)

        def observe(*args):
            pair = original(*args)
            opened.append(pair.view)
            return pair

        with monkeypatch.context() as patch:
            patch.setattr(creation, entry, observe)
            result = capture(reader, prop)
            assert result.claim == reader.claim_view(prop)
            key, = result.claim.beliefs
            row, = rows(result, key)
            assert row.address == ids["assessment"]
            assert row.reason.startswith("not-admitted-verification-state")
            assert opened == [result.view]
            assert result.order.before(ids["spec"], ids["run"])
    # An unreadable history alone leaves the event inventory intact. A
    # missing carrier does not, even when this assessment is still readable.
    with monkeypatch.context() as patch:
        patch.setattr(result.order, "refused", (OrderUnavailable("history-violated", "other", "bad"),))
        assert rows(result, key) == (row,)
        patch.setattr(result.order, "refused", (OrderUnavailable("incomplete-view", "other", "absent"),))
        patch.setattr(WorldReadView, "absent", lambda _: ("other",))
        with pytest.raises(Unavailable, match="unavailable-corpus-absent"):
            rows(result, key)
        with pytest.raises(Unavailable, match="unavailable-corpus-absent"):
            record_row(result, result.view.get(row.address))
    for error in (BuildContended("occupied"), WorldReadUnavailable("busy", busy=True),
                  WorldReadUnavailable("pending")):
        def fail(*_):
            raise error
        monkeypatch.setattr(creation, "capture_world", fail)
        result = capture(ReadContext.open(cfg), prop)
        assert result.claim == reader.claim_view(prop)
        with pytest.raises(Unavailable, match=str(error)):
            rows(result, key)
        with pytest.raises(Unavailable, match=str(error)):
            capture(ReadContext.open_detached(cfg), prop, for_record=True)


def test_capture_contention(certified_work, monkeypatch):
    cfg = build_belief_world(certified_work)
    with open_rig(cfg, ("belief", "dataset")) as (dispatcher, ctx), ThreadPoolExecutor(2) as pool:
        writer = root.open_corpus(cfg.write_root, authority=FIXTURE_AUTHORITY, profile=cfg.profile)
        seam = root.log_seam()
        for phase in ("capture", "inspect_detached"):
            entered, release, started = Event(), Event(), Event()
            original = getattr(seam, phase)

            def pause(*args, **kwargs):
                entered.set()
                assert release.wait(15)
                return original(*args, **kwargs)

            def write():
                started.set()
                data = certified_work / phase
                data.write_text(phase)
                return dispatcher.invoke("dataset", {"path": str(data), "title": phase})

            with monkeypatch.context() as patch:
                if phase == "capture":
                    patch.setattr(root, "_LOG_SEAM", replace(seam, capture=pause))
                else:
                    patch.setattr(holdings, "log_seam", lambda: replace(seam, inspect_detached=pause))
                reader = dispatcher._read_context(dispatcher._decls["belief"], None)
                read = pool.submit(capture, reader, "proposition:p1")
                try:
                    assert entered.wait(10)
                    assert dispatcher._lock.locked()
                    with pytest.raises(BuildHold):
                        claim = ctx.write_view().get("proposition:p1").facets[stored.PROPOSITION_FACET]
                        raw = stored.proposition_node("extra", title="Raw", claim=claim)
                        pool.submit(writer.add, raw).result(timeout=5)
                    pending = pool.submit(write)
                    assert started.wait(5) and not pending.done()
                finally:
                    release.set()
                frozen = read.result(timeout=15)
                address = next(t for t in pending.result(timeout=15).text.split() if t.startswith("dataset:"))
                assert not frozen.view.holds(address)
            assert not dispatcher._lock.locked()
        with pytest.raises(Refused):
            capture(reader, "proposition:missing")
        assert not dispatcher._lock.locked()


@pytest.mark.parametrize("command,phase", [
    ("belief", "capture"), ("record", "capture"), ("belief", "holdings"), ("record", "holdings"),
    ("belief", "fallback"),
])
def test_command_guard(certified_work, command, phase, monkeypatch):
    from helpers.analysis import assess_target

    if phase == "fallback":
        cfg, ids = build_shared_world_with_evidence(certified_work)
        build_over(cfg, ReadContext.open(cfg).session_ids())
        prop, address = "proposition:shared", ids["assessment"]
        def busy(*args):
            raise WorldReadUnavailable("occupied", busy=True)
        monkeypatch.setattr(creation, "capture_world", busy)
    else:
        cfg = build_belief_world(certified_work)
        address, _ = assess_target(cfg, certified_work)
        prop = "proposition:p1"

    seam = root.log_seam()
    entered, release, started = Event(), Event(), Event()
    original = seam.capture if phase == "capture" else seam.inspect_detached

    def pause(*args, **kwargs):
        entered.set()
        assert release.wait(20)
        return original(*args, **kwargs)

    if phase == "capture":
        monkeypatch.setattr(root, "_LOG_SEAM", replace(seam, capture=pause))
    else:
        monkeypatch.setattr(holdings, "log_seam", lambda: replace(seam, inspect_detached=pause))

    with open_rig(cfg, ("belief", "record", "dataset")) as (dispatcher, _), ThreadPoolExecutor(3) as pool:
        data = certified_work / "writer.txt"
        data.write_text("guarded writer")
        def write():
            started.set()
            return dispatcher.invoke("dataset", {"path": str(data), "title": phase})

        args = {"proposition": prop} if command == "belief" else {"address": address}
        read = pool.submit(dispatcher.invoke, command, args)
        try:
            assert entered.wait(10)
            assert dispatcher._lock.locked()
            other = pool.submit(dispatcher.invoke, "record", {"address": prop})
            assert prop in other.result(timeout=10).text
            pending = pool.submit(write)
            assert started.wait(5) and not pending.done()
        finally:
            release.set()
        text = read.result(timeout=30).text
        assert ("standing unavailable" if phase == "fallback" else "no exposure recorded before") in text
        assert "dataset:" in pending.result(timeout=30).text
        assert not dispatcher._lock.locked()
