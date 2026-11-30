import json
import io
import re
import socket
import threading

import pytest

from science.serve import serve
from helpers.world import build_fixture_world


@pytest.mark.parametrize("state", ["clean", "unclosed", "failing-stream"])
def test_startup_findings(certified_work, short_tmp, state):
    """An open peer produces session-unclosed, even while alive; classification
    of uncovered commits as session-outcome-unknown belongs to beliefs."""
    from science.session import open_session

    cfg = build_fixture_world(certified_work)
    peer = None
    if state != "clean":
        peer = open_session(cfg)
        peer.claim_invocation("unfinished", "test-command", "a" * 64)
        peer.close()
        peer_ledger = cfg.operations_root / "sessions" / peer.session_id / "ledger.v1"
        peer_ledger.write_text("".join(peer_ledger.read_text().splitlines(keepends=True)[:-1]))

    class FailingStream:
        def write(self, text):
            raise OSError("stderr unavailable")

    stderr = FailingStream() if state == "failing-stream" else io.StringIO()
    socket_path = short_tmp / "service.sock"
    if state == "failing-stream":
        with pytest.raises(OSError, match="stderr unavailable"):
            serve(cfg, socket_path, stderr=stderr)
        assert not socket_path.exists()
    else:
        server = serve(cfg, socket_path, stderr=stderr)
        try:
            if peer is None:
                assert stderr.getvalue() == ""
            else:
                (line,) = stderr.getvalue().splitlines()
                finding = json.loads(line)
                assert finding["code"] == "session-unclosed"
                assert finding["ref"] == peer.session_id
                assert "unfinished" in finding["detail"]
                assert re.fullmatch(r"[0-9a-f]{32}", finding["reported_by"])
                assert finding["reported_by"] != peer.session_id
        finally:
            server.server_close()
    (ledger,) = [path for path in (cfg.operations_root / "sessions").glob("*/ledger.v1")
                 if peer is None or path.parent.name != peer.session_id]
    assert json.loads(ledger.read_text().splitlines()[-1])["line"] == "session-close"


# The certified work root is long and AF_UNIX caps the socket path at 107
# bytes, so every bound socket lives under `short_tmp` instead.
def _running(cfg, sock_path, **kwargs):
    server = serve(cfg, sock_path, **kwargs)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _ask(sock_path, payload):
    with socket.socket(socket.AF_UNIX) as s:
        s.connect(str(sock_path))
        s.sendall(json.dumps(payload).encode() + b"\n")
        return json.loads(s.makefile().readline())


def test_attended_writer_status_matches_serving_session(certified_work, short_tmp, capsys):
    from beliefs.root import store_identity
    from helpers.world import write_cli_config
    from science.cli import main
    from science.config import corpus_id_at, load_config

    path = write_cli_config(certified_work, service_socket=short_tmp / "service.sock")
    cfg = load_config(path)
    server = _running(cfg, cfg.service_socket)
    try:
        (ledger,) = (cfg.operations_root / "sessions").glob("*/ledger.v1")
        opening = json.loads(ledger.read_text().splitlines()[0])
        assert _ask(cfg.service_socket, {"query": "writer"}) == {
            "actor": opening["actor"],
            "configuration_sha256": cfg.attended_configuration_sha256,
            "operations_root": str(cfg.operations_root),
            "profile_pins": {
                "science_contract": "science:" + cfg.profile.base_contract_identity,
                "domains": {ns: f"{ns}:{identity}" for ns, identity in cfg.profile.activated_contracts.items()},
            },
            "store_id": store_identity(cfg.store_root),
            "version": 1,
            "world_id": cfg.world.world_id,
            "write_corpus_id": corpus_id_at(cfg.write_root),
            "write_root": str(cfg.write_root),
        }
        assert main(["writer", "status", "--config", str(path)]) == 0
        assert json.loads(capsys.readouterr().out)["actor"] == opening["actor"]
        assert len(ledger.read_text().splitlines()) == 1
    finally:
        server.shutdown()
        server.server_close()


def test_attended_writer_status_refuses_a_different_configured_store(certified_work, short_tmp, capsys):
    from beliefs.root import init_store_root
    from helpers.world import FIXTURE_AUTHORITY, write_cli_config
    from science.cli import main
    from science.config import load_config

    path = write_cli_config(certified_work, service_socket=short_tmp / "service.sock")
    cfg = load_config(path)
    other_store = certified_work / "other-store"
    init_store_root(other_store, authority=FIXTURE_AUTHORITY)
    other = path.with_name("other.toml")
    other.write_text("\n".join(
        f"store_root = {json.dumps(str(other_store))}" if line.startswith("store_root =") else line
        for line in path.read_text().splitlines()
    ) + "\n")
    assert load_config(other).store_root == other_store
    server = _running(cfg, cfg.service_socket)
    try:
        assert main(["writer", "status", "--config", str(other)]) == 3
        assert json.loads(capsys.readouterr().err)["refusal"]["code"] == "writer-mismatch"
        assert main(["writer", "status", "--config", str(path)]) == 0
        assert json.loads(capsys.readouterr().out)["store_id"] is not None
    finally:
        server.shutdown()
        server.server_close()


def test_attended_writer_fence_refuses_before_invocation_claim(certified_work, short_tmp):
    from beliefs.session.ledger import open_ledger_reader

    cfg = build_fixture_world(certified_work)
    path = short_tmp / "service.sock"
    old = _running(cfg, path)
    try:
        old_actor = _ask(path, {"query": "writer"})["actor"]
    finally:
        old.shutdown()
        old.server_close()
    new = _running(cfg, path)
    try:
        actor = _ask(path, {"query": "writer"})["actor"]
        assert actor != old_actor
        session_id = actor.removeprefix("session:")
        request = {
            "command": "source",
            "inputs": {"title": "Writer fencing", "doi": "10.1000/writer-fencing"},
            "invocation_id": "writer-fence",
        }
        for expected, refusal in ((old_actor, "writer-mismatch"), ("malformed", "invalid-input"),
                                  (None, "invalid-input")):
            reply = _ask(path, {**request, "expected_writer": expected})
            assert not reply["ok"]
            assert reply["refusal"]["code"] == refusal
            assert open_ledger_reader(cfg.operations_root, session_id).invocation("writer-fence") is None
        assert _ask(path, {**request, "expected_writer": actor})["ok"]
        assert len(open_ledger_reader(cfg.operations_root, session_id).invocation("writer-fence").acts) == 1
    finally:
        new.shutdown()
        new.server_close()


def test_cli_forwards_expected_writer_only_on_migration_writes(certified_work, short_tmp, capsys):
    from helpers.world import write_cli_config
    from science.cli import main
    from science.config import load_config

    path = write_cli_config(certified_work, service_socket=short_tmp / "service.sock")
    cfg = load_config(path)
    server = _running(cfg, cfg.service_socket)
    try:
        args = ["--config", str(path), "--expect-writer", "session:" + "f" * 32]
        assert main(["source", "--title", "Fenced", "--doi", "10.1000/fenced", *args]) == 3
        assert json.loads(capsys.readouterr().err)["refusal"]["code"] == "writer-mismatch"
        with pytest.raises(SystemExit) as usage:
            main(["status", *args])
        assert usage.value.code == 2
    finally:
        server.shutdown()
        server.server_close()


def test_service_round_trip_and_cli_routing(certified_work, short_tmp):
    from helpers.synthetic import synthetic_decls_and_handlers
    cfg = build_fixture_world(certified_work)
    decls, handlers = synthetic_decls_and_handlers()
    sock_path = short_tmp / "service.sock"
    server = _running(cfg, sock_path, declarations=decls, handlers=handlers)
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.connect(str(sock_path))
            s.sendall(json.dumps({"command": "mint-claim", "inputs": {"slug": "hi"},
                                  "invocation_id": None, "cursor": None}).encode() + b"\n")
            reply = json.loads(s.makefile().readline())
        assert reply["ok"] and "proposition:hi" in reply["text"]
        assert len(reply["invocation_id"]) == 32
    finally:
        server.shutdown()
        server.server_close()


def test_service_refusal_carries_envelope_and_replays(certified_work, short_tmp):
    from helpers.synthetic import synthetic_decls_and_handlers
    cfg = build_fixture_world(certified_work)
    decls, handlers = synthetic_decls_and_handlers()
    sock_path = short_tmp / "service.sock"
    server = _running(cfg, sock_path, declarations=decls, handlers=handlers)
    try:
        req = {"command": "overreach", "inputs": {}, "invocation_id": "K" * 8,
               "cursor": None}
        first = _ask(sock_path, req)
        again = _ask(sock_path, req)
        assert not first["ok"]
        assert set(first["refusal"]) == {"code", "message", "data"}
        assert first["invocation_id"] == "K" * 8
        assert again == first  # code, message, data, id — all replay exactly
    finally:
        server.shutdown()
        server.server_close()


def test_malformed_requests_get_structured_refusals_on_one_connection(certified_work, short_tmp):
    """Bad JSON and bad shapes all come back as invalid-input replies over a
    SINGLE connection — the handler loop survives every malformed line and
    still serves a valid request afterwards."""
    from helpers.synthetic import synthetic_decls_and_handlers
    cfg = build_fixture_world(certified_work)
    decls, handlers = synthetic_decls_and_handlers()
    sock_path = short_tmp / "service.sock"
    server = _running(cfg, sock_path, declarations=decls, handlers=handlers)
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.connect(str(sock_path))
            reader = s.makefile()
            for raw in (b"{not json",
                        b'["not", "an", "object"]',
                        b'{"command": 7, "inputs": {}}',
                        b'{"command": "mint-claim", "inputs": ["list"]}',
                        b'{"command": "mint-claim", "inputs": {}, "cursor": 3}',
                        b'{"command": "mint-claim", "inputs": {}, "stray": true}'):
                s.sendall(raw + b"\n")
                reply = json.loads(reader.readline())
                assert reply["ok"] is False
                assert reply["refusal"]["code"] == "invalid-input"
            s.sendall(json.dumps({"command": "mint-claim",
                                  "inputs": {"slug": "after"}}).encode() + b"\n")
            final = json.loads(reader.readline())
            reader.close()  # makefile holds the socket open past the with-block
        assert final["ok"] and "proposition:after" in final["text"]
    finally:
        server.shutdown()
        server.server_close()


def test_server_close_failure_still_closes_session(certified_work, short_tmp, monkeypatch):
    """The finally holds: even when socket teardown raises, the session's
    ledger ends with session-close."""
    import socketserver
    cfg = build_fixture_world(certified_work)
    server = serve(cfg, short_tmp / "service.sock")

    def boom(self):
        raise OSError("teardown failed")

    monkeypatch.setattr(socketserver.ThreadingUnixStreamServer, "server_close", boom)
    with pytest.raises(OSError):
        server.server_close()
    ledgers = list((cfg.operations_root / "sessions").glob("*/ledger.v1"))
    assert len(ledgers) == 1
    last = json.loads(ledgers[0].read_text().splitlines()[-1])
    assert last["line"] == "session-close"


def test_setup_failure_after_the_session_opens_closes_it(certified_work, short_tmp):
    """A socket whose parent is a regular file fails after the session opened —
    the constructor must close it on the way out, which the ledger's
    session-close line proves."""
    cfg = build_fixture_world(certified_work)
    blocker = short_tmp / "not-a-directory"
    blocker.write_text("")
    with pytest.raises(OSError):
        serve(cfg, blocker / "service.sock")  # the parent mkdir raises
    ledgers = list((cfg.operations_root / "sessions").glob("*/ledger.v1"))
    assert len(ledgers) == 1
    last = json.loads(ledgers[0].read_text().splitlines()[-1])
    assert last["line"] == "session-close"


def test_overlong_socket_path_refuses_before_the_session(certified_work, short_tmp):
    """Past the AF_UNIX limit, `bind` raises a bare `OSError: AF_UNIX path too
    long`. Refuse first, naming the path and the limit — and before the session
    exists, so nothing leaks into the ledger."""
    from science.refusal import Refused
    from science.serve import MAX_SOCKET_PATH_BYTES
    cfg = build_fixture_world(certified_work)
    long_sock = short_tmp / ("s" * 200 + ".sock")
    with pytest.raises(Refused) as caught:
        serve(cfg, long_sock)
    assert caught.value.refusal.code == "invalid-input"
    assert str(MAX_SOCKET_PATH_BYTES) in caught.value.refusal.message
    assert not (cfg.operations_root / "sessions").exists()


def test_existing_socket_refuses_startup(certified_work, short_tmp):
    from science.refusal import Refused
    cfg = build_fixture_world(certified_work)
    sock_path = short_tmp / "service.sock"
    sock_path.parent.mkdir(parents=True, exist_ok=True)
    sock_path.touch()  # a stale socket is the operator's to remove
    with pytest.raises(Refused):
        serve(cfg, sock_path)
    # The refusal precedes session opening, so nothing leaked into the ledger.
    assert not (cfg.operations_root / "sessions").exists()


def test_cli_write_without_service_refuses(certified_work, short_tmp, capsys):
    """No socket: exit 3 with the same JSON refusal wire as every command."""
    import argparse
    from science.cli import _via_service
    from helpers.synthetic import MINT_CLAIM
    from helpers.world import write_cli_config
    cfg_path = write_cli_config(certified_work, operations_root=short_tmp / "ops")
    ns = argparse.Namespace(config=str(cfg_path), invocation_id=None, cursor=None)
    code = _via_service(ns, MINT_CLAIM, {"slug": "x"})
    assert code == 3
    payload = json.loads(capsys.readouterr().err)
    assert payload["refusal"]["code"] == "permit-exceeded"
    assert "science serve" in payload["refusal"]["message"]
    assert payload["invocation_id"]


def test_cli_write_routes_through_service(certified_work, short_tmp, capsys):
    """The success path end to end: CLI -> socket -> dispatcher -> reply."""
    import argparse
    from science.cli import _via_service
    from science.config import load_config
    from helpers.synthetic import MINT_CLAIM, synthetic_decls_and_handlers
    from helpers.world import write_cli_config
    cfg_path = write_cli_config(certified_work, operations_root=short_tmp / "ops")
    cfg = load_config(cfg_path)
    decls, handlers = synthetic_decls_and_handlers()
    server = _running(cfg, cfg.operations_root / "service.sock",
                      declarations=decls, handlers=handlers)
    try:
        ns = argparse.Namespace(config=str(cfg_path), invocation_id=None, cursor=None)
        code = _via_service(ns, MINT_CLAIM, {"slug": "via"})
        captured = capsys.readouterr()
        assert code == 0
        assert "proposition:via" in captured.out
        assert json.loads(captured.err)["invocation_id"]
    finally:
        server.shutdown()
        server.server_close()


def test_cli_write_routes_to_the_configured_socket(certified_work, short_tmp, capsys):
    """Both ends read `service_socket` from the same config, so a service bound
    at the named path is the one the CLI reaches."""
    import argparse
    from science.cli import _via_service
    from science.config import load_config
    from helpers.synthetic import MINT_CLAIM, synthetic_decls_and_handlers
    from helpers.world import write_cli_config
    named = short_tmp / "named.sock"
    cfg_path = write_cli_config(certified_work, operations_root=short_tmp / "ops",
                                service_socket=named)
    cfg = load_config(cfg_path)
    assert cfg.service_socket == named
    decls, handlers = synthetic_decls_and_handlers()
    server = _running(cfg, cfg.service_socket, declarations=decls, handlers=handlers)
    try:
        ns = argparse.Namespace(config=str(cfg_path), invocation_id=None, cursor=None)
        assert _via_service(ns, MINT_CLAIM, {"slug": "named"}) == 0
        assert "proposition:named" in capsys.readouterr().out
    finally:
        server.shutdown()
        server.server_close()
    assert not (short_tmp / "ops" / "service.sock").exists()


def test_serve_verb_binds_the_configured_socket(certified_work, short_tmp, monkeypatch):
    """`science serve` builds its server at `config.service_socket`, the same
    path `_via_service` connects to."""
    import science.serve as serve_module
    from science.cli import main
    from helpers.world import write_cli_config
    named = short_tmp / "named.sock"
    cfg_path = write_cli_config(certified_work, service_socket=named)
    bound = []

    class FakeServer:
        def serve_forever(self):
            bound.append("served")

        def server_close(self):
            bound.append("closed")

    def fake_build(config, socket_path, declarations=None, handlers=None, stderr=None, project=None):
        bound.append(socket_path)
        return FakeServer()

    monkeypatch.setattr(serve_module, "serve", fake_build)
    assert main(["serve", "--config", str(cfg_path)]) == 0
    assert bound == [named, "served", "closed"]


def test_clean_close_removes_the_socket_it_bound(certified_work, short_tmp):
    cfg = build_fixture_world(certified_work)
    sock = short_tmp / "service.sock"
    server = serve(cfg, sock)
    assert sock.exists()
    server.server_close()
    assert not sock.exists()  # the next launcher can start


def test_close_leaves_a_socket_that_is_no_longer_the_one_bound(certified_work, short_tmp):
    cfg = build_fixture_world(certified_work)
    sock = short_tmp / "service.sock"
    server = serve(cfg, sock)
    sock.unlink()
    sock.touch()  # someone else's file now sits at the path
    server.server_close()
    assert sock.exists()


def test_lost_bind_race_raises_the_bind_error_and_still_closes_once(short_tmp):
    """Something else binds the path between `check_socket_path` and `bind`:
    `server_bind` raises before `bound_ident` is ever set on the instance, and
    the `server_close` that `TCPServer.__init__` calls on its way out must not
    mask the bind failure with an `AttributeError` — and `on_close` still runs,
    exactly once."""
    import errno

    from science.serve import service_server

    sock_path = short_tmp / "service.sock"
    foreign = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    foreign.bind(str(sock_path))
    closed = []
    try:
        with pytest.raises(OSError) as caught:
            service_server(None, sock_path, on_close=lambda: closed.append(1))
        assert caught.value.errno == errno.EADDRINUSE
        assert closed == [1]
        assert sock_path.exists()  # the foreign socket's file survives
    finally:
        foreign.close()


def test_close_waits_for_an_in_flight_write_and_refuses_what_arrives_after(certified_work, short_tmp, capsys):
    """A write in flight when the launcher closes finishes, replies and closes
    in the ledger before the session does; a connection served before close
    began is refused afterwards, never a `SessionClosed` traceback."""
    from helpers.synthetic import mint_claim_handler, synthetic_decls_and_handlers
    cfg = build_fixture_world(certified_work)
    decls, handlers = synthetic_decls_and_handlers()
    entered, release = threading.Event(), threading.Event()

    def held(ctx, writer, *, slug):
        entered.set()
        assert release.wait(timeout=30)
        return mint_claim_handler(ctx, writer, slug=slug)

    handlers["mint-claim"] = held
    sock_path = short_tmp / "service.sock"
    server = _running(cfg, sock_path, declarations=decls, handlers=handlers)
    replies = []
    writing = threading.Thread(target=lambda: replies.append(_ask(sock_path, {
        "command": "mint-claim", "inputs": {"slug": "late"}, "invocation_id": "F" * 8, "cursor": None})))
    writing.start()
    closing = threading.Thread(target=lambda: (server.shutdown(), server.server_close()))
    try:
        assert entered.wait(timeout=30)
        with socket.socket(socket.AF_UNIX) as idle:
            idle.connect(str(sock_path))
            reader = idle.makefile()
            idle.sendall(json.dumps({"query": "selection"}).encode() + b"\n")
            assert json.loads(reader.readline()) == {"project": None}  # a handler owns the connection
            closing.start()
            closing.join(timeout=0.5)
            assert closing.is_alive(), "close returned while a write was still in flight"
            release.set()
            closing.join(timeout=30)
            assert not closing.is_alive()
            idle.sendall(json.dumps({"query": "selection"}).encode() + b"\n")
            refused = json.loads(reader.readline())
    finally:
        release.set()
        writing.join(timeout=30)
        if not closing.is_alive() and closing.ident is None:
            server.shutdown()
            server.server_close()
        closing.join(timeout=30)
    assert replies[0]["ok"] and "proposition:late" in replies[0]["text"]
    assert not refused["ok"] and refused["refusal"]["code"] == "permit-exceeded"
    assert "closing" in refused["refusal"]["message"]
    (ledger,) = (cfg.operations_root / "sessions").glob("*/ledger.v1")
    lines = [json.loads(line) for line in ledger.read_text().splitlines()]
    closes = [n for n, line in enumerate(lines)
              if line["line"] == "invocation-close" and line["invocation"] == "F" * 8]
    assert closes and lines[-1]["line"] == "session-close" and closes[0] < len(lines) - 1
    assert "Traceback" not in capsys.readouterr().err


def test_source_coreference_cli_and_refusal_replay(certified_work, short_tmp, capsys):
    from beliefs import stored
    from beliefs.root import open_corpus
    from helpers.world import FIXTURE_AUTHORITY, write_cli_config
    from science.cli import main
    from science.config import ReadContext, load_config

    sock = short_tmp / "service.sock"
    path = write_cli_config(certified_work, service_socket=sock)
    cfg = load_config(path)
    corpus = open_corpus(cfg.write_root, authority=FIXTURE_AUTHORITY, profile=cfg.profile)
    left = corpus.add(stored.source_node(title="Publisher record", identifiers={"doi": "10.1000/example"})).id
    right = corpus.add(stored.source_node(title="Index record", identifiers={"pmid": "123"})).id
    server = _running(cfg, sock)
    try:
        for iid, grounds in [("blank", "  "), ("non-nfc", "cafe\u0301"), ("surrogate", "\ud800")]:
            request = {
                "command": "source-coreference", "invocation_id": iid,
                "inputs": {"left": left, "right": right, "stance": "same", "grounds": grounds},
            }
            first = _ask(sock, request)  # json.dumps escapes the surrogate on the wire.
            assert not first["ok"] and first["invocation_id"] == iid
            assert first["refusal"]["code"] == "invalid-input"
            assert first["refusal"]["data"] == {"field": "grounds", "reason": "invalid-text"}
            assert _ask(sock, request) == first
        assert not any(node.kind == "coreference-attestation"
                       for node in ReadContext.open(cfg).write_view().iter_stored())

        argv = ["source-coreference", "--config", str(path), "--left", left, "--right", right,
                "--stance", "same", "--grounds", "Publisher and index agree.", "--invocation-id", "cli-mint"]
        assert main(argv) == 0
        first = capsys.readouterr().out
        assert main(argv) == 0
        assert capsys.readouterr().out == first
        (event,) = [node for node in ReadContext.open(cfg).write_view().iter_stored()
                    if node.kind == "coreference-attestation"]
        assert event.id in first
        assert stored.coreference_attestation_value(event).event_token == "cli-mint"
    finally:
        server.shutdown()
        server.server_close()

    (ledger,) = (cfg.operations_root / "sessions").glob("*/ledger.v1")
    lines = [json.loads(line) for line in ledger.read_text().splitlines()]
    for iid in ("blank", "non-nfc", "surrogate"):
        attempts = [line for line in lines if line.get("invocation") == iid]
        assert [line["line"] for line in attempts] == ["invocation-open", "invocation-close"]
        assert attempts[-1]["outcome"]["refusal"]["data"] == {"field": "grounds", "reason": "invalid-text"}
    assert [line["line"] for line in lines if line.get("invocation") == "cli-mint"] == [
        "invocation-open", "act", "invocation-close",
    ]


def test_mounted_source_coreference_refusals_close_and_replay_after_repair(certified_work, short_tmp, monkeypatch):
    from beliefs.errors import BuildHold, ResolutionRefused, SemanticHashStale
    from beliefs.session import ScopedWriter
    from beliefs.world.view import WorldReadView
    from helpers.research import add_source
    from helpers.world import build_two_corpus_world
    from science import world_belief
    from science.config import ReadContext

    cfg = build_two_corpus_world(certified_work)
    left = add_source(cfg, "corpus", "Publisher record", doi="10.1000/example").id
    right = add_source(cfg, "archive", "Index record", pmid="123").id
    sock = short_tmp / "service.sock"
    server = _running(cfg, sock)
    attempts = {}

    def request(iid):
        return {"command": "source-coreference", "invocation_id": iid, "inputs": {
            "left": left, "right": right, "stance": "same", "grounds": "Publisher and index agree.",
        }}

    try:
        manifest = certified_work / "archive" / "corpus.yaml"
        hidden = manifest.with_suffix(".bak")
        manifest.rename(hidden)
        try:
            attempts["manifest"] = _ask(sock, request("manifest"))
        finally:
            hidden.rename(manifest)
        assert attempts["manifest"]["refusal"]["code"] == "invalid-input"
        assert attempts["manifest"]["refusal"]["data"] == {}
        assert str(manifest.parent) in attempts["manifest"]["refusal"]["message"]
        assert _ask(sock, request("manifest")) == attempts["manifest"]

        attempts["publication"] = _ask(sock, request("publication"))
        assert attempts["publication"]["refusal"]["code"] == "no-epoch"
        assert attempts["publication"]["refusal"]["data"] == {}
        world_belief.publish_session_epoch(cfg)
        assert _ask(sock, request("publication")) == attempts["publication"]

        for owner, method, failure in [
            (world_belief, "open_world_view", ResolutionRefused),
            (WorldReadView, "get", SemanticHashStale),
            (ScopedWriter, "attest_coreference", BuildHold),
        ]:
            iid = failure.__name__

            def fail(*args, **kwargs):
                raise failure("fault at mounted command boundary")

            with monkeypatch.context() as inject:
                inject.setattr(owner, method, fail)
                attempts[iid] = _ask(sock, request(iid))
            assert attempts[iid]["refusal"] == {
                "code": "kernel-refused", "message": "fault at mounted command boundary", "data": {"kind": iid},
            }
            assert _ask(sock, request(iid)) == attempts[iid]

        for iid, reply in attempts.items():
            assert reply["ok"] is False and reply["invocation_id"] == iid
        assert not any(node.kind == "coreference-attestation"
                       for node in ReadContext.open(cfg).write_view().iter_stored())
        succeeded = _ask(sock, request("fresh-mounted"))
        assert succeeded["ok"] and "[coreference-attestation]" in succeeded["text"]
    finally:
        server.shutdown()
        server.server_close()

    (ledger,) = (cfg.operations_root / "sessions").glob("*/ledger.v1")
    lines = [json.loads(line) for line in ledger.read_text().splitlines()]
    for iid, reply in attempts.items():
        invocation = [line for line in lines if line.get("invocation") == iid]
        assert [line["line"] for line in invocation] == ["invocation-open", "invocation-close"]
        assert invocation[-1]["outcome"] == {"refusal": reply["refusal"]}
