from dataclasses import dataclass
from pathlib import Path

import pytest

from science.cursor import MIN_OUTPUT_BUDGET, ReadCursor, decode, encode
from science.dispatch import Dispatcher
from science.refusal import Refusal, Refused
from science.report import ReadResult, Text
from science.schema import Declaration, InputSpec, WriteClass


@dataclass(frozen=True)
class StubContext:
    """The read context shape the dispatcher now relies on: a dataclass carrying `selection`."""
    selection: object = None


def make_decl(name="lots", budget=MIN_OUTPUT_BUDGET, inputs=(), write_class="read-only"):
    return Declaration(name, "p", WriteClass(write_class), budget, tuple(inputs), (), Path("."))


def lots_handler(ctx, **inputs):
    return tuple(Text(f"row {i} " + "x" * 60) for i in range(200))


def small_handler(ctx, *, corpus=None):
    return (Text(f"corpus={corpus}"),)


def build():
    decls = (
        make_decl("lots", inputs=(InputSpec("corpus", "string", False, "d", "d"),)),
        make_decl("small", inputs=(InputSpec("corpus", "string", False, "d"),)),
    )
    return Dispatcher(decls, {"lots": lots_handler, "small": small_handler}, read_context=StubContext())


def cursor_from(text):
    return text.rsplit("cursor ", 1)[1].strip()


def test_unknown_command_refused_with_supplied_invocation_id():
    with pytest.raises(Refused) as caught:
        build().invoke("nope", {}, invocation_id="caller_id")
    assert caught.value.refusal.code == "unknown-command"
    assert caught.value.invocation_id == "caller_id"


def test_unknown_command_is_resolved_before_inputs_are_validated():
    with pytest.raises(Refused) as caught:
        build().invoke("nope", [], invocation_id="caller_id")
    assert caught.value.refusal.code == "unknown-command"
    assert caught.value.invocation_id == "caller_id"


def test_handler_refusal_id_is_bound_to_the_calling_invocation():
    dispatcher = build()

    def refusing_handler(ctx, **inputs):
        raise Refused(Refusal("kernel-refused", "handler refused"), "foreign_id")

    dispatcher._handlers["small"] = refusing_handler
    with pytest.raises(Refused) as caught:
        dispatcher.invoke("small", {}, invocation_id="caller_id")
    assert caught.value.refusal.code == "kernel-refused"
    assert caught.value.invocation_id == "caller_id"


def test_read_invocation_renders_and_mints_id():
    out = build().invoke("small", {"corpus": "c1"})
    assert "corpus=c1" in out.text
    assert len(out.invocation_id) == 32


def test_pagination_round_trip_through_cursor():
    dispatcher = build()
    data = {"example": "read evidence"}
    dispatcher._handlers["lots"] = lambda ctx, **inputs: ReadResult(lots_handler(ctx, **inputs), data)
    first = dispatcher.invoke("lots", {})
    assert "continue with cursor scur1." in first.text
    second = dispatcher.invoke("lots", {}, cursor=cursor_from(first.text))
    assert second.text and second.text != first.text
    assert first.data == second.data == data


def test_continuation_reexecutes_the_read_handler():
    calls = []

    def handler(ctx, **inputs):
        calls.append(inputs)
        return lots_handler(ctx, **inputs)

    dispatcher = build()
    dispatcher._handlers["lots"] = handler
    first = dispatcher.invoke("lots", {})
    dispatcher.invoke("lots", {}, cursor=cursor_from(first.text))
    assert calls == [{"corpus": "d"}, {"corpus": "d"}]


def test_continuation_recanonicalizes_before_handler_execution():
    dispatcher = build()
    first = dispatcher.invoke("lots", {})
    dispatcher._handlers["lots"] = lambda *args, **kwargs: pytest.fail("handler must not run")
    with pytest.raises(Refused) as caught:
        dispatcher.invoke("lots", {"stray": "value"}, cursor=cursor_from(first.text),
                          invocation_id="caller_id")
    assert caught.value.refusal.code == "invalid-input"
    assert caught.value.invocation_id == "caller_id"


def test_stale_cursor_refused_when_world_moves():
    dispatcher = build()
    first = dispatcher.invoke("lots", {})
    # Keep the cursor's position valid, so only the report digest detects the change.
    dispatcher._handlers["lots"] = lambda ctx, **inputs: (Text("changed"), *lots_handler(ctx, **inputs)[1:])
    with pytest.raises(Refused) as caught:
        dispatcher.invoke("lots", {}, cursor=cursor_from(first.text), invocation_id="caller_id")
    assert caught.value.refusal.code == "stale-cursor"
    assert caught.value.invocation_id == "caller_id"


def test_input_mismatch_on_altered_inputs():
    dispatcher = build()
    first = dispatcher.invoke("lots", {})
    with pytest.raises(Refused) as caught:
        dispatcher.invoke("lots", {"corpus": "other"}, cursor=cursor_from(first.text),
                          invocation_id="caller_id")
    assert caught.value.refusal.code == "input-mismatch"
    assert caught.value.invocation_id == "caller_id"


@pytest.mark.parametrize("invocation_id", ["has space", 7])
def test_bad_invocation_id_refused(invocation_id):
    with pytest.raises(Refused) as caught:
        build().invoke("small", {}, invocation_id=invocation_id)
    assert caught.value.refusal.code == "invalid-input"
    assert len(caught.value.invocation_id) == 32


def test_forged_mid_character_offset_refused():
    dispatcher = build()
    dispatcher._handlers["lots"] = lambda ctx, **inputs: (Text("é" * 4000),)
    first = dispatcher.invoke("lots", {})
    cursor = decode(cursor_from(first.text))
    forged = encode(ReadCursor(cursor.command, cursor.input_digest, cursor.report_digest,
                               cursor.block, cursor.offset + 1))
    with pytest.raises(Refused) as caught:
        dispatcher.invoke("lots", {}, cursor=forged, invocation_id="caller_id")
    assert caught.value.refusal.code == "stale-cursor"
    assert caught.value.invocation_id == "caller_id"


def test_malformed_cursor_refusal_carries_invocation_id():
    with pytest.raises(Refused) as caught:
        build().invoke("lots", {}, cursor="not-a-cursor", invocation_id="caller_id")
    assert caught.value.refusal.code == "unknown-cursor"
    assert caught.value.invocation_id == "caller_id"


def test_write_on_a_sessionless_surface_refuses_before_the_handler():
    """A CLI read invocation opens no session; a write there is
    refused, not executed against a missing one."""
    executed = []
    write = make_decl("write", write_class="coordination")
    dispatcher = Dispatcher(
        (write,),
        {"write": lambda ctx, writer: executed.append(True) or ()},
        read_context=StubContext(),
    )

    with pytest.raises(Refused) as caught:
        dispatcher.invoke("write", {}, invocation_id="caller_id")

    assert caught.value.refusal.code == "permit-exceeded"
    assert caught.value.invocation_id == "caller_id"
    assert not executed


def test_publishes_class_requires_the_publication_permit():
    """the publish act family has landed, so the permit decides;
    no declaration-time refusal remains."""
    from beliefs.permit import RequiredCapabilities
    publish = make_decl("pub", write_class="publishes")
    dispatcher = Dispatcher((publish,), {"pub": lambda ctx, writer: ()},
                            read_context=StubContext(), session=object())
    assert dispatcher._required(publish) == RequiredCapabilities.publishes()


@pytest.mark.parametrize("cmd", ["derive", "run", "verify"])
def test_workflow_write_continuation_validates_resubmitted_inputs(certified_work, cmd, monkeypatch):
    from helpers.world import build_fixture_world_with_contract, fixture_proposition_node
    from science.config import ReadContext
    from science.session import open_session
    import science.workflow_environment as wf_env

    cfg = build_fixture_world_with_contract(certified_work)
    decl = Declaration(
        cmd,
        "fixture workflow write",
        WriteClass("mints", ("proposition",), {"proposition": "corpus-write"}),
        MIN_OUTPUT_BUDGET,
        (
            InputSpec("code", "string", True, "code"),
            InputSpec("cores", "int", False, "cores", default=1),
            InputSpec("workflow_environment", "string", False, "env"),
        ),
        (),
        Path("."),
    )

    def handler(ctx, writer, *, code, cores=1, workflow_environment=None):
        nodes = [writer.add(fixture_proposition_node(f"{cmd}-{i}-" + "x" * 60)) for i in range(40)]
        from science.report import record_block
        return tuple(record_block(n) for n in nodes)

    key_a = "a" * 64
    key_b = "b" * 64
    env_calls: list[object] = []
    monkeypatch.setattr(wf_env, "open_environment", lambda *a, **kw: env_calls.append(("open", a)))
    monkeypatch.setattr(wf_env, "prepare_environment", lambda *a, **kw: env_calls.append(("prep", a)))

    session = open_session(cfg)
    try:
        dispatcher = Dispatcher((decl,), {cmd: handler}, ReadContext.open(cfg), session=session)
        first = dispatcher.invoke(cmd, {"code": "/wf", "workflow_environment": key_a}, invocation_id="W" * 8)
        assert "continue with cursor scur1." in first.text
        cursor = cursor_from(first.text)

        # 1. Empty inputs -> cursor-only paging succeeds without opening venv.
        page_empty = dispatcher.invoke(cmd, {}, cursor=cursor)
        assert page_empty.text and page_empty.text != first.text

        # 2. Complete matching payload (with default omitted) -> succeeds.
        page_match = dispatcher.invoke(cmd, {"code": "/wf", "workflow_environment": key_a}, cursor=cursor)
        assert page_match.text == page_empty.text

        # 3. Partial non-empty payload missing required field -> invalid-input.
        with pytest.raises(Refused) as partial:
            dispatcher.invoke(cmd, {"workflow_environment": key_a}, cursor=cursor)
        assert partial.value.refusal.code == "invalid-input"

        # 4. Complete mismatching payloads (changed key or removed key) -> input-mismatch.
        for mismatched in ({"code": "/wf", "workflow_environment": key_b}, {"code": "/wf"}):
            with pytest.raises(Refused) as caught:
                dispatcher.invoke(cmd, mismatched, cursor=cursor)
            assert caught.value.refusal.code == "input-mismatch"

        assert env_calls == []
    finally:
        session.close()
