"""P1: no configuration is discovered from the working
directory, and a configuration's relative paths resolve against the file."""
import io
import json
import socket
import threading
from pathlib import Path

import pytest

from helpers.world import build_fixture_world, build_fixture_world_with_contract, DOMAINS


def _relative_config(work: Path, *, build=build_fixture_world, contracts=(), extra: str = "") -> Path:
    """The fixture world's launcher TOML with every path relative to `work`."""
    cfg = build(work)
    path = work / "science.toml"
    path.write_text(
        'world_root = "world"\n'
        f'world_id = "{cfg.world.world_id}"\n'
        'corpus_roots = ["corpus"]\n'
        'operations_root = "ops"\n'
        f"domains = {list(DOMAINS)!r}\n"
        f"contracts = {list(contracts)!r}\n"
        'store_root = "store"\n'
        "coordination = 2\n"
        + ("" if "service_socket" in extra else f'service_socket = "{cfg.service_socket}"\n')
        + extra
    )
    return path


def _decoy(where: Path) -> Path:
    """A directory holding every file the predecessor discovered from cwd."""
    where.mkdir()
    (where / "science.yaml").write_text("project: decoy\n")
    (where / "science.toml").write_text('world_root = "/nowhere"\n')
    (where / "corpus.yaml").write_text("corpus: decoy\n")
    return where


def test_status_reads_the_configured_world_from_a_decoy_directory(certified_work, tmp_path, monkeypatch, capsys):
    from science.cli import main

    config = _relative_config(certified_work)
    monkeypatch.chdir(certified_work)
    assert main(["status", "--config", str(config)]) == 0
    from_home = capsys.readouterr().out
    monkeypatch.chdir(_decoy(tmp_path / "decoy"))
    assert main(["status", "--config", str(config)]) == 0
    assert capsys.readouterr().out == from_home


def test_no_config_is_discovered_from_the_working_directory(tmp_path, monkeypatch, capsys):
    from science.cli import main

    monkeypatch.chdir(_decoy(tmp_path / "decoy"))
    monkeypatch.delenv("SCIENCE_CONFIG", raising=False)
    assert main(["status"]) == 3  # refused: no --config and no SCIENCE_CONFIG
    refusal = json.loads(capsys.readouterr().err)["refusal"]
    assert refusal["code"] == "invalid-input"
    assert "SCIENCE_CONFIG" in refusal["message"]


def test_mcp_serve_reads_the_configured_world_from_a_decoy_directory(certified_work, tmp_path, monkeypatch):
    import io

    from science.mcp import serve
    from test_mcp import rpc

    config = _relative_config(certified_work)
    monkeypatch.chdir(_decoy(tmp_path / "decoy"))
    stdout = io.StringIO()
    stdin = io.BytesIO((json.dumps(rpc("tools/call", {"name": "status", "arguments": {}})) + "\n").encode())
    serve(config, stdin=stdin, stdout=stdout, stderr=io.StringIO())
    (line,) = stdout.getvalue().splitlines()
    assert "World status" in json.loads(line)["result"]["content"][0]["text"]


def test_serve_reads_the_configured_world_from_a_decoy_directory(certified_work, short_tmp, tmp_path, monkeypatch,
                                                                 capsys):
    """P1's `science serve` arm: the service launched from a decoy directory
    answers over its socket from the world the file names. The socket is an
    absolute short path: AF_UNIX caps it at 107 bytes."""
    from science.cli import main
    from science.config import load_config
    from science.serve import serve

    sock = short_tmp / "service.sock"
    config = _relative_config(certified_work, extra=f'service_socket = "{sock}"\n')
    monkeypatch.chdir(certified_work)
    assert main(["status", "--config", str(config)]) == 0
    from_home = capsys.readouterr().out
    monkeypatch.chdir(_decoy(tmp_path / "decoy"))
    loaded = load_config(config)
    server = serve(loaded, loaded.service_socket, stderr=io.StringIO())
    runner = threading.Thread(target=server.serve_forever)
    runner.start()
    try:
        with socket.socket(socket.AF_UNIX) as connection:
            connection.connect(str(sock))
            connection.sendall(json.dumps({"command": "status"}).encode() + b"\n")
            reply = json.loads(connection.makefile().readline())
    finally:
        server.shutdown()
        runner.join()
        server.server_close()
    assert reply["ok"] is True
    assert reply["text"] == from_home


def test_a_relative_contracts_entry_resolves_against_the_file(certified_work, tmp_path, monkeypatch):
    """P1 for `contracts`: the contract document beside the file compiles into
    the profile from a decoy directory, which holds no such document."""
    from science.config import load_config

    config = _relative_config(certified_work, build=build_fixture_world_with_contract,
                              contracts=["testing.yaml"])
    monkeypatch.chdir(certified_work)
    from_home = load_config(config).profile.compiled_identity
    monkeypatch.chdir(_decoy(tmp_path / "decoy"))
    assert load_config(config).profile.compiled_identity == from_home


def _default_project_config(work: Path, extra: str = "") -> tuple[Path, object]:
    """A relative-path configuration whose `default_project` is a standing project."""
    from helpers.world import mint_projects
    from science.config import load_config

    config = _relative_config(work, extra=extra)
    (health,) = mint_projects(load_config(config), "health")
    config.write_text(config.read_text() + f'default_project = "{health}"\n')
    return config, health


def test_a_cli_read_takes_the_selection_the_file_names_from_a_decoy_directory(certified_work, tmp_path,
                                                                             monkeypatch, capsys):
    from science.cli import main

    config, _ = _default_project_config(certified_work)
    monkeypatch.chdir(certified_work)
    assert main(["project-show", "--config", str(config)]) == 0
    from_home = capsys.readouterr().out
    monkeypatch.chdir(_decoy(tmp_path / "decoy"))
    assert main(["project-show", "--config", str(config)]) == 0
    assert capsys.readouterr().out == from_home
    assert from_home.startswith("## Project: health\n")


@pytest.mark.parametrize("kind", ["serve", "mcp serve"])
def test_a_launcher_opens_under_the_selection_the_file_names_from_a_decoy_directory(
        certified_work, short_tmp, tmp_path, monkeypatch, kind):
    from test_mcp_socket import _request
    from test_selection_query import launcher

    sock = short_tmp / "service.sock"
    config, health = _default_project_config(certified_work, extra=f'service_socket = "{sock}"\n')
    monkeypatch.chdir(_decoy(tmp_path / "decoy"))
    with launcher(kind, config, sock):
        assert _request(sock, {"query": "selection"}) == {"project": str(health)}


def test_cli_spec_reads_the_client_source_path_with_service_in_another_directory(
        certified_work, short_tmp, tmp_path, monkeypatch, capsys):
    import os
    import signal
    import subprocess
    import sys
    import time
    from decimal import Decimal
    import beliefs
    import science
    from beliefs import stored
    from helpers.analysis import spec_inputs
    from helpers.world import build_belief_world, hold_fixture_dataset, write_config_for
    from science.cli import main
    from science.config import ReadContext
    from test_launcher_stop import _wait_for_socket

    cfg = build_belief_world(certified_work)
    data = hold_fixture_dataset(cfg, "data.txt", b"observations\n", "observations")
    inputs = spec_inputs(cfg, target="proposition:p1", dataset=data)
    client, server, home = (tmp_path / name for name in ("client", "server", "child-home"))
    for directory in (client, server, home):
        directory.mkdir()
    filename = "authoring.json"
    (client / filename).write_bytes(Path(inputs["estimand"]).read_bytes())
    (server / filename).write_text('{"schema_version": false}')
    inputs["estimand"] = filename
    sock = short_tmp / "service.sock"
    config = write_config_for(cfg, service_socket=sock)
    # No inherited environment or credentials enter the service process.
    environment = {
        "PATH": os.environ["PATH"], "HOME": str(home), "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": os.pathsep.join(str(Path(package.__file__).resolve().parents[1])
                                    for package in (science, beliefs)),
    }
    child = subprocess.Popen([sys.executable, "-m", "science.cli", "serve", "--config", str(config)],
        cwd=server, env=environment, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    try:
        _wait_for_socket(child, sock, time.monotonic() + 30)
        monkeypatch.chdir(client)
        argv = ["spec", "--config", str(config)]
        for key, value in inputs.items():
            for item in value if isinstance(value, list) else [value]:
                argv.extend(("--" + key.replace("_", "-"), str(item)))
        assert main(argv) == 0, capsys.readouterr().err
        text = capsys.readouterr().out
        assert "[analysis-spec]" in text
    finally:
        if child.poll() is None:
            child.send_signal(signal.SIGTERM)
        try:
            _, stderr = child.communicate(timeout=15)
        finally:
            if child.poll() is None:
                child.kill()
                child.communicate()
    assert child.returncode == 128 + signal.SIGTERM, stderr.decode()
    assert not sock.exists()
    spec, = [n for n in ReadContext.open(cfg).write_view().iter_stored() if n.kind == "analysis-spec"]
    assert stored.analysis_spec_value(spec, profile=cfg.profile).estimand.reference.value == Decimal("0.5")


def test_cli_payloads_resolve_in_the_callers_directory_with_service_in_another(
        certified_work, short_tmp, tmp_path, monkeypatch, capsys):
    import os
    import signal
    import subprocess
    import sys
    import time
    import beliefs
    import science
    from helpers.reservation import assignment_facet, event_facet, write_payload
    from helpers.world import write_config_for
    from science.cli import main
    from science.config import ReadContext
    from test_launcher_stop import _wait_for_socket

    cfg = build_fixture_world_with_contract(certified_work)
    client, server, home = (tmp_path / name for name in ("client", "server", "child-home"))
    for directory in (client, server, home):
        directory.mkdir()
    write_payload(client, event_facet(), name="event.json", title="The caller's event")
    write_payload(client, assignment_facet(), name="assignment.json", title="The caller's assignment")
    for name in ("event.json", "assignment.json"):
        (server / name).write_text('{"schema_version": false}')
    sock = short_tmp / "service.sock"
    config = write_config_for(cfg, service_socket=sock)
    environment = {
        "PATH": os.environ["PATH"], "HOME": str(home), "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": os.pathsep.join(str(Path(package.__file__).resolve().parents[1])
                                      for package in (science, beliefs)),
    }
    child = subprocess.Popen([sys.executable, "-m", "science.cli", "serve", "--config", str(config)],
                             cwd=server, env=environment, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.PIPE)
    try:
        _wait_for_socket(child, sock, time.monotonic() + 30)
        monkeypatch.chdir(client)
        for command, name in (("exposure-event", "event.json"), ("reservation-assignment", "assignment.json")):
            assert main([command, "--config", str(config), "--payload", name]) == 0, capsys.readouterr().err
            assert f"[{command}] {command}:" in capsys.readouterr().out
    finally:
        if child.poll() is None:
            child.send_signal(signal.SIGTERM)
        try:
            _, stderr = child.communicate(timeout=15)
        finally:
            if child.poll() is None:
                child.kill()
                child.communicate()
    assert child.returncode == 128 + signal.SIGTERM, stderr.decode()
    titles = {n.title for n in ReadContext.open(cfg).write_view().iter_stored()}
    assert {"The caller's event", "The caller's assignment"} <= titles


def _start_service(config: Path, sock: Path, server: Path, home: Path):
    import contextlib
    import os
    import signal
    import subprocess
    import sys
    import time
    import beliefs
    import science
    from test_launcher_stop import _wait_for_socket

    @contextlib.contextmanager
    def _running():
        environment = {
            "PATH": os.environ["PATH"],
            "HOME": str(home),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONPATH": os.pathsep.join(
                str(Path(package.__file__).resolve().parents[1])
                for package in (science, beliefs)
            ),
        }
        child = subprocess.Popen(
            [sys.executable, "-m", "science.cli", "serve", "--config", str(config)],
            cwd=server,
            env=environment,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
        )
        try:
            _wait_for_socket(child, sock, time.monotonic() + 30)
            yield child
        finally:
            if child.poll() is None:
                child.send_signal(signal.SIGTERM)
            try:
                _, stderr = child.communicate(timeout=15)
            finally:
                if child.poll() is None:
                    child.kill()
                    child.communicate()
        assert child.returncode == 128 + signal.SIGTERM, stderr.decode()
        assert not sock.exists()

    return _running()


def test_cli_dataset_resolves_in_the_callers_directory_with_service_in_another(
        certified_work, short_tmp, tmp_path, monkeypatch, capsys):
    from hashlib import sha256
    from beliefs import stored
    from helpers.world import build_belief_world, write_config_for
    from science.cli import main
    from science.config import ReadContext

    cfg = build_belief_world(certified_work)
    before_titles = {n.title for n in ReadContext.open(cfg).write_view().iter_stored() if n.kind == "dataset"}
    client, server, home = (tmp_path / name for name in ("client", "server", "child-home"))
    for directory in (client, server, home):
        directory.mkdir()
    caller_bytes = b"caller observations\n"
    (client / "data.txt").write_bytes(caller_bytes)
    (server / "data.txt").write_bytes(b"server decoy bytes\n")
    (client / "pkg").mkdir()
    (client / "pkg" / "a.txt").write_bytes(b"caller-a\n")
    (client / "pkg" / "b.txt").write_bytes(b"caller-b\n")
    (server / "pkg").mkdir()
    (server / "pkg" / "a.txt").write_bytes(b"decoy-a\n")
    (client / "link.txt").symlink_to(client / "data.txt")

    sock = short_tmp / "service.sock"
    config = write_config_for(cfg, service_socket=sock)
    with _start_service(config, sock, server, home):
        monkeypatch.chdir(client)
        assert main(["dataset", "--config", str(config), "--path", "data.txt", "--title", "caller file"]) == 0, (
            capsys.readouterr().err
        )
        assert "[dataset] dataset:sha256:" in capsys.readouterr().out

        assert main([
            "dataset", "--config", str(config), "--path", "pkg", "--resources", "a.txt", "--title", "caller pkg",
        ]) == 0, capsys.readouterr().err
        assert "[dataset] dataset:sha256:" in capsys.readouterr().out

        # Relative symlink must not be dereferenced by caller resolution.
        assert main(["dataset", "--config", str(config), "--path", "link.txt", "--title", "symlink"]) == 3
        symlink_err = json.loads(capsys.readouterr().err)["refusal"]
        assert symlink_err["code"] == "invalid-input"

        # Empty path must not silently expand to Path.cwd().
        assert main(["dataset", "--config", str(config), "--path", "", "--title", "empty"]) == 3
        empty_err = json.loads(capsys.readouterr().err)["refusal"]
        assert empty_err["code"] == "invalid-input"
        assert empty_err["data"] == {"field": "path"}

    datasets = {
        n.title: stored.dataset_declaration(n)
        for n in ReadContext.open(cfg).write_view().iter_stored()
        if n.kind == "dataset"
    }
    assert set(datasets) - before_titles == {"caller file", "caller pkg"}
    assert [(r.name, r.digest) for r in datasets["caller file"].resources] == [
        ("data.txt", "sha256:" + sha256(caller_bytes).hexdigest()),
    ]
    assert [(r.name, r.digest) for r in datasets["caller pkg"].resources] == [
        ("a.txt", "sha256:" + sha256(b"caller-a\n").hexdigest()),
    ]


def test_cli_run_derive_and_verify_resolve_code_in_the_callers_directory_with_service_in_another(
        certified_work, short_tmp, tmp_path, monkeypatch, capsys):
    from hashlib import sha256
    from beliefs import stored
    from beliefs.confinement import host_prerequisites
    from helpers.analysis import spec_inputs
    from helpers.world import OBSERVED, build_belief_world, fixture_bundle, hold_fixture_dataset, open_rig, write_config_for
    from science.cli import main
    from science.config import ReadContext

    reason = host_prerequisites()
    if reason is not None:
        pytest.skip(f"confinement unavailable: {reason}")

    cfg = build_belief_world(certified_work)
    raw = hold_fixture_dataset(cfg, "data.txt", b"observations\n", "observations", **OBSERVED)
    with open_rig(cfg, ("spec",)) as (d, _):
        spec_ref = next(
            token
            for token in d.invoke("spec", spec_inputs(cfg, target="proposition:p1", dataset=raw)).text.split()
            if token.startswith("analysis-spec:")
        )

    client, server, home = (tmp_path / name for name in ("client", "server", "child-home"))
    for directory in (client, server, home):
        directory.mkdir()
    _, analysis_entry, analysis_targets = fixture_bundle(client, "supported")
    fixture_bundle(server, "falsified")

    def _write_prod(root: Path, payload: str) -> str:
        workflow = root / "prod" / "workflow"
        workflow.mkdir(parents=True)
        (workflow / "Snakefile").write_text(
            "rule derive_out:\n"
            '    input: "inputs/data.txt"\n'
            '    output: "outputs/derived.txt"\n'
            "    run:\n"
            "        from pathlib import Path\n"
            '        Path(output[0]).parent.mkdir(parents=True, exist_ok=True)\n'
            f"        Path(output[0]).write_text({payload!r})\n"
        )
        return "prod/workflow/Snakefile"

    prod_entry = _write_prod(client, "caller derived\n")
    _write_prod(server, "server decoy derived\n")

    sock = short_tmp / "service.sock"
    config = write_config_for(cfg, service_socket=sock)
    with _start_service(config, sock, server, home):
        monkeypatch.chdir(client)
        assert main([
            "derive", "--config", str(config), "--dataset", raw, "--code", "prod",
            "--entrypoint", prod_entry, "--targets", "outputs/derived.txt", "--title", "caller derived",
        ]) == 0, capsys.readouterr().err
        derive_out = capsys.readouterr().out
        derive_run = next(token for token in derive_out.split() if token.startswith("run:"))

        assert main([
            "verify", "--config", str(config), "--run", derive_run, "--code", "prod",
            "--entrypoint", prod_entry,
        ]) == 0, capsys.readouterr().err
        assert "[verification]" in capsys.readouterr().out

        assert main([
            "run", "--config", str(config), "--spec", spec_ref, "--dataset", raw, "--code", "analysis",
            "--entrypoint", analysis_entry, "--targets", analysis_targets[0], "--targets", analysis_targets[1],
        ]) == 0, capsys.readouterr().err
        run_ref = next(token for token in capsys.readouterr().out.split() if token.startswith("run:"))

        assert main(["assess", "--config", str(config), "--run", run_ref]) == 0, capsys.readouterr().err
        assessment_ref = next(token for token in capsys.readouterr().out.split() if token.startswith("assessment:"))

        assert main([
            "verify", "--config", str(config), "--assessment", assessment_ref, "--code", "analysis",
            "--entrypoint", analysis_entry,
        ]) == 0, capsys.readouterr().err
        assert "[verification]" in capsys.readouterr().out

    view = ReadContext.open(cfg).write_view()
    derived = next(n for n in view.iter_stored() if n.kind == "dataset" and n.title == "caller derived")
    assert [(r.name, r.digest) for r in stored.dataset_declaration(derived).resources] == [
        ("outputs/derived.txt", "sha256:" + sha256(b"caller derived\n").hexdigest()),
    ]
    assessment = stored.assessment_value(view.get(assessment_ref), profile=cfg.profile)
    assert assessment.outcome == "supported"
    verifications = [stored.verification_value(n) for n in view.iter_stored() if n.kind == "verification"]
    assert len(verifications) == 2
    assert all(v.verdict == "passed" for v in verifications)


def test_mcp_refuses_relative_and_malformed_host_paths_even_with_server_cwd_decoys(
        certified_work, tmp_path, monkeypatch):
    from helpers.analysis import spec_inputs
    from helpers.reservation import assignment_facet, event_facet, write_payload
    from helpers.world import build_belief_world, fixture_bundle, hold_fixture_dataset
    from science.config import ReadContext
    from science.dispatch import Dispatcher
    from science.loader import production_tree, resolve_handlers
    from science.mcp import handle_request
    from science.session import open_session
    from test_mcp import rpc

    cfg = build_belief_world(certified_work)
    raw = hold_fixture_dataset(cfg, "data.txt", b"observations\n", "observations")
    spec_args = spec_inputs(cfg, target="proposition:p1", dataset=raw)

    server = tmp_path / "server"
    server.mkdir()
    (server / "data.txt").write_bytes(b"server decoy\n")
    fixture_bundle(server, "supported")
    (server / "estimand.json").write_bytes(Path(spec_args["estimand"]).read_bytes())
    write_payload(server, event_facet(), name="event.json")
    write_payload(server, assignment_facet(), name="assignment.json")
    (server / "kept").mkdir()
    (server / "import.log").write_text("decoy\n")
    (server / "members").mkdir()
    (server / "journals").mkdir()

    monkeypatch.chdir(server)
    declarations = production_tree()
    read_context = ReadContext.open(cfg)
    before_ids = {n.id for n in read_context.write_view().iter_stored()}
    session = open_session(cfg)
    try:
        dispatcher = Dispatcher(declarations, resolve_handlers(declarations), read_context, session=session)

        def call(name, arguments, *, invocation_id=None):
            args = dict(arguments)
            if invocation_id is not None:
                args["invocation_id"] = invocation_id
            return handle_request(rpc("tools/call", {"name": name, "arguments": args}), dispatcher, declarations)["result"]

        cases = [
            ("dataset", {"path": "data.txt", "title": "decoy"}, "path"),
            ("dataset", {"path": "", "title": "empty"}, "path"),
            ("dataset", {"path": str(server / "bad\x00path"), "title": "nul"}, "path"),
            ("derive", {
                "dataset": raw, "code": "analysis", "entrypoint": "analysis/workflow/Snakefile",
                "targets": ["outputs/stats.tsv"], "title": "decoy",
            }, "code"),
            ("run", {
                "spec": "analysis-spec:missing", "dataset": raw, "code": "analysis",
                "entrypoint": "analysis/workflow/Snakefile", "targets": ["outputs/stats.tsv"],
            }, "code"),
            ("verify", {
                "run": "run:missing", "code": "analysis", "entrypoint": "analysis/workflow/Snakefile",
            }, "code"),
            ("spec", {**spec_args, "estimand": "estimand.json"}, "estimand"),
            ("exposure-event", {"payload": "event.json"}, "payload"),
            ("reservation-assignment", {"payload": "assignment.json"}, "payload"),
            ("reservation-statement", {"chain": "mm-roster", "check": "kept"}, "check"),
            ("acquire-import", {
                "log": "import.log", "members": str(server / "members"), "journals": str(server / "journals"),
                "title": "decoy", "locator": "accession:X",
            }, "log"),
            ("acquire-import", {
                "log": str(server / "import.log"), "members": "members", "journals": str(server / "journals"),
                "title": "decoy", "locator": "accession:X",
            }, "members"),
            ("acquire-import", {
                "log": str(server / "import.log"), "members": str(server / "members"), "journals": "journals",
                "title": "decoy", "locator": "accession:X",
            }, "journals"),
        ]
        for command, arguments, field in cases:
            result = call(command, arguments)
            assert result["isError"] is True, (command, field, result)
            refusal = result["structuredContent"]["refusal"]
            assert refusal["code"] == "invalid-input", (command, field, refusal)
            assert refusal["data"] == {"field": field}, (command, field, refusal)

        first = call("dataset", {"path": "data.txt", "title": "decoy"}, invocation_id="REL-REPLAY-1")
        again = call("dataset", {"path": "data.txt", "title": "decoy"}, invocation_id="REL-REPLAY-1")
        assert first == again and first["isError"] is True
        assert first["structuredContent"]["refusal"]["data"] == {"field": "path"}
    finally:
        session.close()

    after_ids = {n.id for n in ReadContext.open(cfg).write_view().iter_stored()}
    assert after_ids == before_ids


def test_host_path_input_table_matches_declarations_docs_and_run_capture(tmp_path, monkeypatch):
    from science.loader import production_tree
    from science.path_inputs import (
        CALLER_PATH_INPUTS, HOST_PATH_INPUTS, RUN_CAPTURE_INPUTS, require_absolute_paths, resolve_caller_paths,
    )
    from science.refusal import Refused
    from science.run_endpoint import paths as run_paths
    from science.run_endpoint import policy as run_policy

    decls = {decl.name: decl for decl in production_tree()}
    assert run_paths.RUN_CAPTURE_INPUTS is RUN_CAPTURE_INPUTS
    assert set(RUN_CAPTURE_INPUTS) == run_policy.CONFINED | {"verify"}

    for command, spec in HOST_PATH_INPUTS.items():
        assert command in decls
        inputs = {inp.name: inp for inp in decls[command].inputs}
        for field in spec.fields:
            assert field in inputs and inputs[field].type == "string"
            doc = inputs[field].doc.lower()
            if spec.caller_relative:
                assert "caller" in doc and "absolute" in doc, (command, field, inputs[field].doc)
            else:
                assert "absolute" in doc, (command, field, inputs[field].doc)

    # Relative-by-contract inputs and absolute-or-URL commands are not rewritten by resolve_caller_paths.
    monkeypatch.chdir(tmp_path)
    untouched = resolve_caller_paths("run", {
        "code": "analysis",
        "entrypoint": "analysis/workflow/Snakefile",
        "targets": ["outputs/stats.tsv"],
    })
    assert untouched["code"] == str(tmp_path / "analysis")
    assert untouched["entrypoint"] == "analysis/workflow/Snakefile"
    assert untouched["targets"] == ["outputs/stats.tsv"]

    dataset_inputs = resolve_caller_paths("dataset", {"path": "pkg", "resources": ["a.txt"]})
    assert dataset_inputs == {"path": str(tmp_path / "pkg"), "resources": ["a.txt"]}

    acquire_inputs = resolve_caller_paths("acquire-import", {
        "log": "a.log", "members": "m", "journals": "j", "tree_name": "data",
    })
    assert acquire_inputs["tree_name"] == "data"
    assert acquire_inputs["log"] == str(tmp_path / "a.log")

    assert resolve_caller_paths("fetch", {"source": "rel.txt"}) == {"source": "rel.txt"}
    assert resolve_caller_paths("publish", {"to": "rel"}) == {"to": "rel"}
    assert resolve_caller_paths("publish-preview", {"to": "rel"}) == {"to": "rel"}
    assert resolve_caller_paths("dataset", {"path": ""}) == {"path": ""}
    assert set(CALLER_PATH_INPUTS) == {
        "acquire-import", "dataset", "derive", "exposure-event",
        "reservation-assignment", "reservation-statement", "run", "spec", "verify",
    }
    # Omitted path keys pass require_absolute_paths; non-string or relative values refuse.
    require_absolute_paths("dataset", {})
    with pytest.raises(Refused) as caught:
        require_absolute_paths("dataset", {"path": None})
    assert caught.value.refusal.code == "invalid-input"
    assert caught.value.refusal.data == {"field": "path"}
