import json
import re
from pathlib import Path

import pytest

from science.cursor import MIN_OUTPUT_BUDGET
from science.schema import Declaration, InputSpec, WriteClass
from helpers.world import write_cli_config


def test_parser_compiles_inputs():
    from science.cli import build_parser

    decl = Declaration(
        "small",
        "p",
        WriteClass("read-only"),
        MIN_OUTPUT_BUDGET,
        (
            InputSpec("mode", "enum", True, "d", choices=("a", "b")),
            InputSpec("tag", "list-of-string", False, "d"),
            InputSpec("dry_run", "bool", False, "d"),
        ),
        (),
        Path("."),
    )
    parser = build_parser((decl,))
    ns = parser.parse_args(
        [
            "small",
            "--mode",
            "a",
            "--tag",
            "x",
            "--tag",
            "y",
            "--no-dry-run",
            "--config",
            "science.toml",
            "--invocation-id",
            "caller_id",
            "--continue",
            "scur1.cursor",
        ]
    )
    assert vars(ns) == {
        "command": "small",
        "mode": "a",
        "tag": ["x", "y"],
        "dry_run": False,
        "config": Path("science.toml"),
        "invocation_id": "caller_id",
        "cursor": "scur1.cursor",
    }
    with pytest.raises(SystemExit) as caught:
        parser.parse_args(["small", "--mode", "zz"])
    assert caught.value.code == 2


def test_protocol_options_are_scoped_to_the_verbs_that_consume_them():
    from science.cli import build_parser

    declaration = Declaration(
        "small", "p", WriteClass("read-only"), MIN_OUTPUT_BUDGET, (), (), Path(".")
    )
    parser = build_parser((declaration,))
    assert vars(parser.parse_args(["mcp", "serve", "--config", "science.toml"])) == {
        "command": "mcp",
        "mode": "serve",
        "config": Path("science.toml"),
        "project": None,
    }
    # Launcher selection is scoped to `serve` and `mcp`.
    assert vars(parser.parse_args(["serve", "--config", "science.toml"])) == {
        "command": "serve",
        "run": None,
        "config": Path("science.toml"),
        "project": None,
    }
    for argv in (
        ["build", "--config", "science.toml"],
        ["build", "--invocation-id", "caller_id"],
        ["adapters", "build", "--continue", "cursor"],
        ["mcp", "serve", "--invocation-id", "caller_id"],
        ["mcp", "serve", "--continue", "cursor"],
        ["serve", "--invocation-id", "caller_id"],
        ["serve", "--continue", "cursor"],
    ):
        with pytest.raises(SystemExit) as caught:
            parser.parse_args(argv)
        assert caught.value.code == 2


def test_status_end_to_end(certified_work, capsys):
    from science.cli import main

    cfg_path = write_cli_config(certified_work)
    assert main(["status", "--config", str(cfg_path)]) == 0
    captured = capsys.readouterr()
    assert "World status" in captured.out
    metadata = json.loads(captured.err)
    assert re.fullmatch(r"[0-9a-f]{32}", metadata["invocation_id"])
    assert captured.err == json.dumps(metadata, sort_keys=True, separators=(",", ":")) + "\n"


def test_detached_cli_reads_use_explicit_world_and_project(certified_work, capsys, monkeypatch):
    from helpers.world import mint_projects
    from science import cli
    from science.config import load_config

    path = write_cli_config(certified_work)
    cfg = load_config(path)
    mint_projects(cfg, "migration")
    monkeypatch.setattr(cli.ReadContext, "open", lambda *_: pytest.fail("opened a resolving world"))
    monkeypatch.setattr(cli, "_ambient_selection", lambda *_: pytest.fail("used ambient selection"))
    for args, expected in (
        (["status"], "World status"),
        (["record", "--address", "proposition:p1"], "proposition:p1"),
        (["project-show", "--project", "migration"], "Project: migration"),
    ):
        assert cli.main([*args, "--detached", "--config", str(path)]) == 0
        assert expected in capsys.readouterr().out
    assert cli.main(["project-show", "--detached", "--config", str(path)]) == 3
    assert json.loads(capsys.readouterr().err)["refusal"]["code"] == "invalid-input"


def test_detached_cli_refuses_pending_world_after_writer_open(certified_work, capsys, monkeypatch):
    from atoms.coordinator import commit
    from beliefs.root import log_seam, open_world
    from helpers.world import FIXTURE_AUTHORITY
    from science.cli import main
    from science.config import load_config
    from science.serve import serve

    path = write_cli_config(certified_work)
    cfg = load_config(path)
    world = open_world(cfg.world, authority=FIXTURE_AUTHORITY)
    corpus = world.registry().admissions[0].corpus_id
    server = serve(cfg, cfg.service_socket)

    def interrupt_settlement(*args, **kwargs):
        raise OSError("test stopped before settlement")

    try:
        with monkeypatch.context() as fault:
            fault.setattr(commit, "append_entry", interrupt_settlement)
            with pytest.raises(Exception, match="test stopped before settlement"):
                world.retire(corpus)
        chain = cfg.world.world_root / ".#~chain"
        before = {entry.name: entry.read_bytes() for entry in chain.iterdir()}
        assert log_seam().inspect_detached(cfg.world.world_root).pending
        for args in (["status"], ["record", "--address", "proposition:p1"],
                     ["project-show", "--project", "migration"]):
            assert main([*args, "--detached", "--config", str(path)]) == 3
            refusal = json.loads(capsys.readouterr().err)["refusal"]
            assert refusal["data"] == {"kind": "WorldReadUnavailable"}
            assert {entry.name: entry.read_bytes() for entry in chain.iterdir()} == before
    finally:
        server.server_close()


def test_detached_record_cannot_settle_pending_write_corpus(certified_work, capsys, monkeypatch):
    from atoms.coordinator import execute
    from atoms.core.recovery import CommitDecision, TransactionState
    from beliefs.root import log_seam, open_corpus
    from helpers.world import FIXTURE_AUTHORITY, fixture_proposition_node
    from nodes.core.errors import ExecutionError
    from science.cli import main
    from science.config import load_config

    path = write_cli_config(certified_work)
    cfg = load_config(path)
    writer = open_corpus(cfg.write_root, authority=FIXTURE_AUTHORITY, profile=cfg.profile)

    def interrupt_after_commit(lease, approved, table, chain_fd):
        with lease._store.transaction() as txn:
            txn.set_commit_decision(approved.txid, CommitDecision.COMMITTED)
            txn.set_transaction_state(approved.txid, TransactionState.COMMITTED)
        raise RuntimeError("test stopped before settlement")

    with monkeypatch.context() as fault:
        fault.setattr(execute, "finalize_commit", interrupt_after_commit)
        with pytest.raises(ExecutionError, match="test stopped before settlement"):
            writer.add(fixture_proposition_node("interrupted"))
    chain = cfg.write_root / ".#~chain"
    before = {entry.name: entry.read_bytes() for entry in chain.iterdir()}
    assert log_seam().inspect_detached(cfg.write_root).pending
    assert main(["record", "--detached", "--config", str(path), "--address", "proposition:p1"]) == 0
    assert "proposition:p1" in capsys.readouterr().out
    assert {entry.name: entry.read_bytes() for entry in chain.iterdir()} == before


def test_refusal_exits_3(certified_work, capsys):
    from science.cli import main

    cfg_path = write_cli_config(certified_work)
    assert main([
        "status", "--config", str(cfg_path), "--invocation-id", "caller_id",
        "--continue", "scur1.garbage",
    ]) == 3
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        '{"invocation_id":"caller_id","refusal":{"code":"unknown-cursor",'
        '"data":{},"message":"cursor does not parse"}}\n'
    )


def test_missing_config_exits_3(capsys, monkeypatch):
    from science.cli import main

    monkeypatch.delenv("SCIENCE_CONFIG", raising=False)
    assert main(["status"]) == 3
    captured = capsys.readouterr()
    refusal = json.loads(captured.err)
    assert re.fullmatch(r"[0-9a-f]{32}", refusal["invocation_id"])
    assert refusal["refusal"] == {
        "code": "invalid-input",
        "message": "no --config and no SCIENCE_CONFIG",
        "data": {},
    }
    assert captured.err == json.dumps(refusal, sort_keys=True, separators=(",", ":")) + "\n"


def test_usage_error_exits_2():
    from science.cli import main

    with pytest.raises(SystemExit) as caught:
        main(["status", "--unknown"])
    assert caught.value.code == 2


@pytest.mark.parametrize("width", [None, 28])
def test_read_dispatch_is_sessionless_and_writes_exact_text(certified_work, capsys, monkeypatch, width):
    import science.cli as cli
    from science.dispatch import Outcome

    cfg_path = write_cli_config(certified_work)

    class SessionlessDispatcher:
        def __init__(self, declarations, handlers, context, session=None, selection=None):
            assert session is None and selection is None

        def invoke(self, command, inputs, *, invocation_id=None, cursor=None, project=None, terminal_width=None):
            assert command == "status"
            assert inputs == {}
            assert re.fullmatch(r"[0-9a-f]{32}", invocation_id) and cursor is None and project is None
            assert terminal_width == width
            return Outcome("dispatcher output", invocation_id, terminal_text="terminal output" if width else None)

    monkeypatch.setattr(cli, "Dispatcher", SessionlessDispatcher)
    if width is not None:
        monkeypatch.setattr(cli.sys.stdout, "isatty", lambda: True)
        monkeypatch.setenv("COLUMNS", str(width))
    assert cli.main(["status", "--config", str(cfg_path)]) == 0
    captured = capsys.readouterr()
    assert captured.out == ("terminal output" if width else "dispatcher output")
    assert re.fullmatch(r'\{"invocation_id":"[0-9a-f]{32}"\}\n', captured.err)


def test_unexpected_error_exits_1(capsys, monkeypatch):
    import science.cli as cli

    monkeypatch.setattr(cli, "production_tree", lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    assert cli.main(["status"]) == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == '{"error":{"code":"internal-error","message":"Internal error"}}\n'
    assert "boom" not in captured.err


def test_build_validates_the_command_tree(capsys):
    from science.cli import main, production_tree

    assert main(["build"]) == 0
    assert capsys.readouterr().out == f"ok: {len(production_tree())} command(s)\n"


@pytest.mark.parametrize("verb", [["build"], ["adapters", "build"]])
@pytest.mark.parametrize("kind", ["declaration", "declaration-utf8", "prompt", "skill"])
def test_build_refuses_broken_source_with_path_field_and_reason(
    tmp_path, capsys, monkeypatch, verb, kind
):
    import shutil

    import science.cli as cli
    import science.loader as loader

    commands = tmp_path / "commands"
    skills = tmp_path / "skills"
    shutil.copytree(loader.COMMANDS_ROOT, commands)
    shutil.copytree(loader.REPO_ROOT / "skills", skills)
    monkeypatch.setattr(loader, "COMMANDS_ROOT", commands)
    monkeypatch.setattr(loader, "REPO_ROOT", tmp_path)

    if kind == "declaration":
        bad_path = commands / "status" / "command.toml"
        bad_path.write_text("schema_version = [unclosed\n", encoding="utf-8")
        expected_field = "command.toml"
        expected_reason = "not valid TOML"
    elif kind == "declaration-utf8":
        bad_path = commands / "status" / "command.toml"
        bad_path.write_bytes(b"\xff\xfe")
        expected_field = "command.toml"
        expected_reason = "cannot read source"
    elif kind == "prompt":
        bad_path = commands / "status" / "prompt.md"
        bad_path.write_bytes(b"\xff\xfe")
        expected_field = "prompt.md"
        expected_reason = "cannot read source"
    else:
        bad_path = skills / "status"
        bad_path.mkdir()
        expected_field = "skill"
        expected_reason = "collides with a generated command skill"

    argv = list(verb)
    sentinel = None
    if verb[0] == "adapters":
        out = tmp_path / "out"
        out.mkdir()
        sentinel = out / "sentinel"
        sentinel.write_text("keep", encoding="utf-8")
        argv.extend(["--out", str(out)])

    rc = cli.main(argv)
    captured = capsys.readouterr()
    assert rc == cli.EXIT_REFUSED
    assert captured.out == ""
    assert "Internal error" not in captured.err
    assert len(captured.err.splitlines()) == 1
    meta = json.loads(captured.err)
    assert captured.err == json.dumps(meta, sort_keys=True, separators=(",", ":")) + "\n"
    assert set(meta) == {"refusal"}
    refusal = meta["refusal"]
    assert refusal["code"] == "invalid-input"
    assert refusal["data"]["path"] == str(bad_path)
    assert refusal["data"]["field"] == expected_field
    assert expected_reason in refusal["data"]["reason"]
    assert str(bad_path) in refusal["message"]
    assert expected_field in refusal["message"]
    assert expected_reason in refusal["message"]
    if sentinel is not None:
        assert sentinel.read_text(encoding="utf-8") == "keep"


def test_declaration_error_after_invocation_id_preserves_invocation_id(
    certified_work, capsys, monkeypatch
):
    import science.cli as cli
    from science.schema import DeclarationError

    cfg_path = write_cli_config(certified_work)
    broken = certified_work / "commands" / "status"
    monkeypatch.setattr(
        cli,
        "resolve_handlers",
        lambda _decls: (_ for _ in ()).throw(DeclarationError(broken, "handler", "cannot import")),
    )
    rc = cli.main(["status", "--config", str(cfg_path), "--invocation-id", "caller_id"])
    captured = capsys.readouterr()
    assert rc == cli.EXIT_REFUSED
    assert captured.out == ""
    meta = json.loads(captured.err)
    assert meta == {
        "invocation_id": "caller_id",
        "refusal": {
            "code": "invalid-input",
            "data": {"field": "handler", "path": str(broken), "reason": "cannot import"},
            "message": f"{broken}: [handler] cannot import",
        },
    }


def test_workflow_project_cli_prechecks_refuse_before_preparation_and_service(
    certified_work, capsys, monkeypatch
):
    import science.cli as cli
    import science.workflow_environment as wf_env

    cfg_path = write_cli_config(certified_work)
    prep_calls: list[object] = []
    service_calls: list[object] = []
    monkeypatch.setattr(wf_env, "prepare_environment", lambda p, ops: prep_calls.append((p, ops)) or "a" * 64)
    monkeypatch.setattr(cli, "_via_service", lambda *a, **kw: service_calls.append((a, kw)) or 0)

    proj = certified_work / "wf-proj"
    proj.mkdir()
    base = [
        "derive",
        "--config", str(cfg_path),
        "--dataset", "dataset:d1",
        "--code", str(certified_work),
        "--entrypoint", "code/Snakefile",
        "--targets", "out.txt",
        "--title", "t",
    ]

    # 1. Mutually exclusive --workflow-project and --workflow-environment
    rc = cli.main([*base, "--workflow-project", str(proj), "--workflow-environment", "a" * 64])
    assert rc == 3
    err = capsys.readouterr().err
    assert len(err.splitlines()) == 1
    meta = json.loads(err)
    assert meta["refusal"]["code"] == "invalid-input"
    assert "workflow_environment" not in meta

    # 2. --continue with --workflow-project refuses invalid-input directing caller to --workflow-environment <key>
    rc = cli.main([*base, "--workflow-project", str(proj), "--continue", "scur1.fake"])
    assert rc == 3
    err = capsys.readouterr().err
    assert len(err.splitlines()) == 1
    meta = json.loads(err)
    assert meta["refusal"]["code"] == "invalid-input"
    assert "--workflow-environment" in meta["refusal"]["message"]
    assert "workflow_environment" not in meta

    # 3. Handle mode rejects --workflow-project before preparation
    monkeypatch.delenv("SCIENCE_CONFIG", raising=False)
    monkeypatch.setenv("VERIFIABLY_ENDPOINT", str(certified_work / "ep.sock"))
    monkeypatch.setenv("VERIFIABLY_TOKEN_FILE", str(certified_work / "tok"))
    rc = cli.main([
        "derive",
        "--dataset", "dataset:d1",
        "--code", str(certified_work),
        "--entrypoint", "code/Snakefile",
        "--targets", "out.txt",
        "--title", "t",
        "--workflow-project", str(proj),
    ])
    assert rc == 3
    err = capsys.readouterr().err
    assert len(err.splitlines()) == 1
    meta = json.loads(err)
    assert meta["refusal"]["code"] == "handle-mode"
    assert "workflow_environment" not in meta

    assert prep_calls == []
    assert service_calls == []


@pytest.mark.parametrize("outcome_mode", ["success", "service-refusal", "transport-failure", "prep-failure"])
def test_workflow_project_cli_stderr_single_json_line_and_key_reporting(
    certified_work, short_tmp, capsys, monkeypatch, outcome_mode
):
    import socket
    import threading
    import science.cli as cli
    import science.workflow_environment as wf_env
    from science.refusal import Refusal, Refused

    sock_path = short_tmp / f"svc-{outcome_mode}.sock"
    cfg_path = write_cli_config(certified_work, service_socket=sock_path)
    proj = certified_work / f"proj-{outcome_mode}"
    proj.mkdir()
    key = "a" * 64

    def fake_prepare(project, ops_root):
        if outcome_mode == "prep-failure":
            raise Refused(Refusal("invalid-input", "stale lock"))
        return key

    monkeypatch.setattr(wf_env, "prepare_environment", fake_prepare)

    received: list[dict[str, object]] = []
    server_sock = None
    thread = None
    if outcome_mode in ("success", "service-refusal"):
        server_sock = socket.socket(socket.AF_UNIX)
        server_sock.settimeout(5)
        server_sock.bind(str(sock_path))
        server_sock.listen(1)

        def serve_once():
            try:
                conn, _ = server_sock.accept()
            except OSError:
                return
            with conn:
                req = json.loads(conn.makefile().readline())
                received.append(req)
                if outcome_mode == "success":
                    reply = {"ok": True, "text": "ok\n", "invocation_id": req["invocation_id"]}
                else:
                    reply = {
                        "ok": False,
                        "invocation_id": req["invocation_id"],
                        "refusal": {"code": "invalid-input", "message": "bad", "data": {}},
                    }
                conn.sendall(json.dumps(reply).encode() + b"\n")

        thread = threading.Thread(target=serve_once, daemon=True)
        thread.start()

    try:
        rc = cli.main([
            "run",
            "--config", str(cfg_path),
            "--invocation-id", "inv-wf-1",
            "--spec", "analysis-spec:s1",
            "--dataset", "dataset:d1",
            "--code", str(certified_work),
            "--entrypoint", "code/Snakefile",
            "--targets", "out.txt",
            "--workflow-project", str(proj),
        ])
    finally:
        if thread is not None:
            thread.join(timeout=5)
        if server_sock is not None:
            server_sock.close()

    captured = capsys.readouterr()
    lines = captured.err.splitlines()
    assert len(lines) == 1, f"expected 1 stderr JSON line, got: {lines!r}"
    meta = json.loads(lines[0])
    assert meta["invocation_id"] == "inv-wf-1"

    if outcome_mode == "prep-failure":
        assert rc == 3
        assert "workflow_environment" not in meta
        assert meta["refusal"]["code"] == "invalid-input"
    elif outcome_mode == "success":
        assert rc == 0
        assert meta["workflow_environment"] == key
        assert received and received[0]["inputs"]["workflow_environment"] == key
        assert "workflow_project" not in received[0]["inputs"]
    elif outcome_mode == "service-refusal":
        assert rc == 3
        assert meta["workflow_environment"] == key
        assert meta["refusal"]["code"] == "invalid-input"
    else:
        assert rc == 3
        assert meta["workflow_environment"] == key
        assert meta["refusal"]["code"] == "permit-exceeded"


def test_exposure_and_reservation_from_mint_to_query_over_the_cli(certified_work, short_tmp, tmp_path, capsys):
    import threading
    from helpers.reservation import assignment_facet, event_facet, write_payload
    from helpers.world import build_fixture_world_with_contract, write_config_for
    from science.cli import main
    from science.config import load_config
    from science.serve import serve

    config = write_config_for(build_fixture_world_with_contract(certified_work), service_socket=short_tmp / "service.sock")

    def run(code, command, *args):
        assert main([command, "--config", str(config), *args]) == code, capsys.readouterr().err
        captured = capsys.readouterr()
        return captured.out, json.loads(captured.err)

    event_path = write_payload(tmp_path, event_facet(), name="event.json")
    loaded = load_config(config)
    server = serve(loaded, loaded.service_socket)
    runner = threading.Thread(target=server.serve_forever)
    runner.start()
    try:
        first, _ = run(0, "exposure-event", "--payload", event_path, "--invocation-id", "EVENT-ONE")
        event = re.search(r"exposure-event:[0-9a-f]{64}", first)[0]
        assert run(0, "exposure-event", "--payload", event_path, "--invocation-id", "EVENT-ONE")[0] == first
        _, line = run(3, "exposure-event", "--payload", event_path, "--invocation-id", "EVENT-TWO")
        assert line["refusal"]["code"] == "invalid-input"
        assert line["refusal"]["data"]["existing"][0]["address"] == event
        assignment_path = write_payload(tmp_path, assignment_facet(events=[event]), name="assignment.json")
        minted, _ = run(0, "reservation-assignment", "--payload", assignment_path)
        head = re.search(r"reservation-assignment:[0-9a-f]{64}", minted)[0]
        for kind, address in (("exposure-event", event), ("reservation-assignment", head)):
            assert f"{kind}:\n  address: {address}\n" in run(0, "record", "--address", address)[0]
        assert "events: 1" in run(0, "exposure-log")[0]
        assert "events: 0" in run(0, "exposure-log", "--subject", "dataset:none", "--proposition", "proposition:none")[0]
        assert f"  head: {head}\n" in run(0, "reservation-head", "--chain", "mm-roster")[0]
        assert "  head: none\n" in run(0, "reservation-head", "--chain", "mm-roster", "--scope", "proposition:p1")[0]
        assert run(3, "exposure-log", "--subject", "GSE24080")[1]["refusal"]["data"] == {"field": "subject"}
    finally:
        server.shutdown()
        runner.join()
        server.server_close()


@pytest.mark.parametrize("args,missing", [
    (["exposure-event"], "--payload"), (["reservation-assignment"], "--payload"), (["reservation-head"], "--chain"),
])
def test_exposure_and_reservation_commands_require_their_input(args, missing, capsys):
    from science.cli import main

    with pytest.raises(SystemExit) as caught:
        main(args)
    assert caught.value.code == 2 and missing in capsys.readouterr().err


def test_a_reservation_statement_is_written_and_checked_over_the_cli(certified_work, tmp_path, monkeypatch, capsys):
    from hashlib import sha256

    from helpers.reservation import assignment_facet, assignment_node, event_facet, event_node, hold_record
    from helpers.world import build_fixture_world_with_contract, write_config_for
    from science.cli import main
    from science.config import corpus_id_at

    cfg = build_fixture_world_with_contract(certified_work)
    config = write_config_for(cfg)
    monkeypatch.chdir(tmp_path)

    def run(code, *args):
        assert main(["reservation-statement", "--config", str(config), "--chain", "mm-roster", *args]) == code
        captured = capsys.readouterr()
        return captured.out, json.loads(captured.err)

    assert run(3, "--write", "kept")[1]["refusal"]["code"] == "chain-absent" and not (tmp_path / "kept").exists()
    head = hold_record(cfg.write_root, cfg.profile, assignment_node(assignment_facet(), actor="fixture")).id
    assert run(3, "--check", "kept")[1]["refusal"]["data"] == {"head": head, "files": ["mm-roster.json", "mm-roster.md"]}
    text, line = run(0, "--write", "kept")
    assert f"  head: {head}\n" in text and set(line) == {"invocation_id", "data"}
    assert sorted(path.name for path in (tmp_path / "kept").iterdir()) == ["mm-roster.json", "mm-roster.md"]
    expected = {
        "head": head,
        "files": {
            path.name: f"sha256:{sha256(path.read_bytes()).hexdigest()}"
            for path in (tmp_path / "kept").iterdir()
        },
        "examined": {
            "project": None,
            "corpora": [{"corpus_id": corpus_id_at(cfg.write_root), "publication_markers": [], "holds_head": True}],
        },
    }
    assert line["data"] == expected
    checked, metadata = run(0, "--check", "kept")
    assert checked.startswith(text)
    assert metadata["data"] == expected
    assert run(0, "--check", str(tmp_path / "kept"))[0].startswith(text)
    event = hold_record(cfg.write_root, cfg.profile, event_node(event_facet(units=[]), actor="fixture")).id
    checked, metadata = run(
        0, "--check", "kept", "--block-on", "reserved", "--block-on", "withheld", "--no-all-considered")
    assert event in checked
    assert metadata["data"] == expected
    _, line = run(3, "--check", "kept", "--block-on", "reserved", "--block-on", "unscoped")
    assert line["refusal"]["code"] == "events-unconsidered" and line["refusal"]["data"]["events"][0]["address"] == event
    assert run(3, "--check", "kept", "--all-considered")[1]["refusal"]["code"] == "events-unconsidered"
    historical, metadata = run(0, "--check", "kept", "--as-of", head)
    assert historical.count(head) == 1
    assert metadata["data"] == {"as_of": head, "files": expected["files"], "examined": expected["examined"]}

    before = {path: path.read_bytes() for path in (tmp_path / "kept").iterdir()}
    for args in (["--block-on", "open"], ["--all-considered"], ["--continue", "cursor"]):
        assert run(3, "--write", "kept", *args)[1]["refusal"]["code"] == "invalid-input"
    assert run(3, "--write", "kept", "--project", "absent")[1]["refusal"]["code"] == "unknown-project"
    assert {path: path.read_bytes() for path in (tmp_path / "kept").iterdir()} == before


@pytest.mark.parametrize("args", [["--chain", "c"], ["--chain", "c", "--write", "a", "--check", "b"], ["--check", "a"]])
def test_a_reservation_statement_takes_a_chain_and_one_directory(args, capsys):
    from science.cli import main

    with pytest.raises(SystemExit) as caught:
        main(["reservation-statement", *args])
    assert caught.value.code == 2


def test_writing_a_reservation_statement_is_unavailable_through_a_run_handle(tmp_path, monkeypatch, capsys):
    from science.cli import main

    monkeypatch.delenv("SCIENCE_CONFIG", raising=False)
    monkeypatch.setenv("VERIFIABLY_ENDPOINT", str(tmp_path / "endpoint"))
    monkeypatch.setenv("VERIFIABLY_TOKEN_FILE", str(tmp_path / "token"))
    assert main(["reservation-statement", "--chain", "c", "--write", str(tmp_path / "kept")]) == 3
    assert json.loads(capsys.readouterr().err)["refusal"]["code"] == "handle-mode" and not (tmp_path / "kept").exists()


def test_detached_reservation_statement_matches_attended_and_requires_explicit_inputs(
    certified_work, tmp_path, monkeypatch, capsys,
):
    from helpers.reservation import assignment_facet, assignment_node, event_facet, event_node, hold_record
    from helpers.world import build_fixture_world_with_contract, mint_projects, write_config_for
    from science import cli

    cfg = build_fixture_world_with_contract(certified_work)
    config = write_config_for(cfg)
    mint_projects(cfg, "mm")
    head = hold_record(cfg.write_root, cfg.profile, assignment_node(assignment_facet(), actor="fixture")).id
    hold_record(cfg.write_root, cfg.profile, event_node(event_facet(units=[]), actor="fixture"))
    monkeypatch.chdir(tmp_path)

    def run(code, *args):
        assert cli.main(["reservation-statement", "--chain", "mm-roster", *args]) == code
        captured = capsys.readouterr()
        return captured.out, json.loads(captured.err)

    attended_write, _ = run(0, "--config", str(config), "--write", "attended")
    attended_write_proj, _ = run(0, "--config", str(config), "--write", "attended-proj", "--project", "mm")
    attended_check, _ = run(0, "--config", str(config), "--check", "attended", "--project", "mm")
    attended_as_of, _ = run(0, "--config", str(config), "--check", "attended", "--as-of", head)
    attended_as_of_proj, _ = run(0, "--config", str(config), "--check", "attended", "--as-of", head, "--project", "mm")

    monkeypatch.setenv("SCIENCE_CONFIG", str(config))
    monkeypatch.setattr(cli.ReadContext, "open", lambda *_: pytest.fail("opened a resolving world"))
    monkeypatch.setattr(cli, "_ambient_selection", lambda *_: pytest.fail("used ambient selection"))

    detached_write, _ = run(0, "--detached", "--config", str(config), "--write", "detached")
    assert detached_write == attended_write
    assert "project: none" in detached_write
    for name in ("mm-roster.json", "mm-roster.md"):
        assert (tmp_path / "detached" / name).read_bytes() == (tmp_path / "attended" / name).read_bytes()

    detached_write_proj, _ = run(0, "--detached", "--config", str(config), "--write", "detached-proj", "--project", "mm")
    assert detached_write_proj == attended_write_proj

    assert run(0, "--detached", "--config", str(config), "--check", "detached", "--project", "mm")[0] == attended_check
    assert run(0, "--detached", "--config", str(config), "--check", "detached", "--as-of", head)[0] == attended_as_of
    assert (
        run(0, "--detached", "--config", str(config), "--check", "detached", "--as-of", head, "--project", "mm")[0]
        == attended_as_of_proj
    )

    for missing in (
        ["--detached", "--config", str(config), "--check", "detached"],
        ["--detached", "--check", "detached", "--project", "mm"],
        ["--detached", "--check", "detached", "--as-of", head],
        ["--detached", "--write", "no-config"],
    ):
        assert run(3, *missing)[1]["refusal"]["code"] == "invalid-input", missing
    assert not (tmp_path / "no-config").exists()


def test_detached_reservation_statement_refuses_pending_world_without_settling(
    certified_work, tmp_path, monkeypatch, capsys,
):
    from atoms.coordinator import commit
    from beliefs.root import log_seam, open_world
    from helpers.reservation import assignment_facet, assignment_node, hold_record
    from helpers.world import FIXTURE_AUTHORITY, build_fixture_world_with_contract, mint_projects, write_config_for
    from science.cli import main
    from science.serve import serve

    cfg = build_fixture_world_with_contract(certified_work)
    config = write_config_for(cfg)
    mint_projects(cfg, "mm")
    head = hold_record(cfg.write_root, cfg.profile, assignment_node(assignment_facet(), actor="fixture")).id
    kept = tmp_path / "kept"
    write_out = tmp_path / "written"
    assert main(["reservation-statement", "--config", str(config), "--chain", "mm-roster", "--write", str(kept)]) == 0
    capsys.readouterr()

    world = open_world(cfg.world, authority=FIXTURE_AUTHORITY)
    corpus = world.registry().admissions[0].corpus_id
    server = serve(cfg, cfg.service_socket)

    def interrupt_settlement(*args, **kwargs):
        raise OSError("test stopped before settlement")

    try:
        with monkeypatch.context() as fault:
            fault.setattr(commit, "append_entry", interrupt_settlement)
            with pytest.raises(Exception, match="test stopped before settlement"):
                world.retire(corpus)
        chain = cfg.world.world_root / ".#~chain"
        before = {entry.name: entry.read_bytes() for entry in chain.iterdir()}
        assert log_seam().inspect_detached(cfg.world.world_root).pending
        for args in (
            ["--check", str(kept), "--project", "mm"],
            ["--check", str(kept), "--as-of", head],
            ["--write", str(write_out)],
        ):
            assert main(["reservation-statement", "--chain", "mm-roster", *args, "--detached", "--config", str(config)]) == 3
            refusal = json.loads(capsys.readouterr().err)["refusal"]
            assert refusal["data"] == {"kind": "WorldReadUnavailable"}, args
            assert {entry.name: entry.read_bytes() for entry in chain.iterdir()} == before
            assert log_seam().inspect_detached(cfg.world.world_root).pending
        assert not write_out.exists()
    finally:
        server.server_close()


def test_detached_reservation_statement_cannot_settle_pending_write_corpus(
    certified_work, tmp_path, monkeypatch, capsys,
):
    from atoms.coordinator import execute
    from atoms.core.recovery import CommitDecision, TransactionState
    from beliefs.root import log_seam, open_corpus
    from helpers.reservation import assignment_facet, assignment_node, hold_record
    from helpers.world import (
        FIXTURE_AUTHORITY, build_fixture_world_with_contract, fixture_proposition_node, mint_projects, write_config_for,
    )
    from nodes.core.errors import ExecutionError
    from science.cli import main

    cfg = build_fixture_world_with_contract(certified_work)
    config = write_config_for(cfg)
    mint_projects(cfg, "mm")
    head = hold_record(cfg.write_root, cfg.profile, assignment_node(assignment_facet(), actor="fixture")).id
    kept = tmp_path / "kept"
    write_out = tmp_path / "written"
    assert main(["reservation-statement", "--config", str(config), "--chain", "mm-roster", "--write", str(kept)]) == 0
    capsys.readouterr()

    writer = open_corpus(cfg.write_root, authority=FIXTURE_AUTHORITY, profile=cfg.profile)

    def interrupt_after_commit(lease, approved, table, chain_fd):
        with lease._store.transaction() as txn:
            txn.set_commit_decision(approved.txid, CommitDecision.COMMITTED)
            txn.set_transaction_state(approved.txid, TransactionState.COMMITTED)
        raise RuntimeError("test stopped before settlement")

    with monkeypatch.context() as fault:
        fault.setattr(execute, "finalize_commit", interrupt_after_commit)
        with pytest.raises(ExecutionError, match="test stopped before settlement"):
            writer.add(fixture_proposition_node("interrupted"))
    chain = cfg.write_root / ".#~chain"
    before = {entry.name: entry.read_bytes() for entry in chain.iterdir()}
    assert log_seam().inspect_detached(cfg.write_root).pending
    for args in (
        ["--check", str(kept), "--project", "mm"],
        ["--check", str(kept), "--as-of", head],
        ["--write", str(write_out)],
    ):
        assert main(["reservation-statement", "--chain", "mm-roster", *args, "--detached", "--config", str(config)]) == 0
        out = capsys.readouterr().out
        assert f"head: {head}" in out or f"as of: {head}" in out
        assert {entry.name: entry.read_bytes() for entry in chain.iterdir()} == before
        assert log_seam().inspect_detached(cfg.write_root).pending


def test_record_answers_lits_one_lookup_argument_list(certified_work, capsys):
    """lit's `just corpus-source` execs `science record` once with every supported placement identifier,
    each as `--scheme=value` (lit tests/corpus/test_library.py pins the list). Sources held under any of them
    are reported, each once, and the read changes nothing."""
    from beliefs import stored
    from helpers.reservation import hold_record
    from science import cli
    from science.config import load_config

    path = write_cli_config(certified_work)
    cfg = load_config(path)
    held = {hold_record(cfg.write_root, cfg.profile, stored.source_node(title=title, identifiers=identifiers)).id
            for title, identifiers in (("Preprint revision", {"provider": "arxiv:2401.12345v2"}),
                                       ("PMC version", {"accession": "PMC1193645.2"}),
                                       ("Journal article", {"doi": "10.1000/full"}))}
    before = sorted(p.relative_to(cfg.write_root) for p in cfg.write_root.rglob("*") if p.is_file())
    argv = ["record", "--doi=10.1000/full", "--pmid=33333", "--accession=PMC1193645.2",
            "--provider=arxiv:2401.12345v2", "--config", str(path)]
    assert cli.main(argv) == 0
    out = capsys.readouterr().out
    assert {ref for ref in held if out.count(f"address: {ref}") == 1} == held
    assert "may be one work" in out
    assert sorted(p.relative_to(cfg.write_root) for p in cfg.write_root.rglob("*") if p.is_file()) == before
