from hashlib import sha256
import json

import pytest

from beliefs.session.ledger import ledger_path, open_ledger_reader
from helpers.world import add_one_more_record, open_rig, write_cli_config
from science import cli
from science.config import load_config
from science.session import open_session


@pytest.fixture
def recovery_world(certified_work):
    path = write_cli_config(certified_work)
    return path, load_config(path)


def _heads_hash(path, capsys):
    assert cli.main(["heads", "--config", str(path), "--no-resolve"]) == 0
    output = capsys.readouterr()
    return sha256(output.out.rstrip("\n").encode()).hexdigest()


def _evidence(path, actor, *lookup):
    return cli.main(["writer", "evidence", "--config", str(path), "--actor", actor, *lookup])


def test_writer_evidence_reads_committed_act_by_invocation_and_address(recovery_world, capsys, monkeypatch):
    path, cfg = recovery_world
    inputs = {"title": "Recovery evidence", "doi": "10.1000/recovery-evidence"}
    with open_rig(cfg, ("source",)) as (dispatcher, _):
        dispatcher.invoke("source", inputs, invocation_id="result-lost")
    (ledger,) = (cfg.operations_root / "sessions").glob("*/ledger.v1")
    saved = open_ledger_reader(cfg.operations_root, ledger.parent.name)
    (act,) = saved.acts()
    ((_, address),) = act.record_ids
    monkeypatch.setattr(cli.ReadContext, "open", lambda *_: pytest.fail("opened a resolving world"))
    for lookup in (("--invocation-id", "result-lost"), ("--record", address)):
        assert _evidence(path, saved.actor, *lookup) == 0
        assert json.loads(capsys.readouterr().out) == {
            "version": 1,
            "verdict": "committed",
            "actor": saved.actor,
            "invocation_id": "result-lost",
            "command": "source",
            "input_digest": sha256(json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode()).hexdigest(),
            "record_id": address,
        }
    assert _evidence(path, saved.actor, "--record", "source:" + "f" * 64) == 3
    assert json.loads(capsys.readouterr().err)["refusal"]["data"]["reason"] == "record-act-absent"


def test_writer_evidence_binds_terminal_source_reuse_without_an_act(recovery_world, capsys):
    from science.refusal import Refused

    path, cfg = recovery_world
    inputs = {"title": "Already recorded", "doi": "10.1000/recorded"}
    with open_rig(cfg, ("source",)) as (dispatcher, _):
        dispatcher.invoke("source", inputs, invocation_id="actual-mint")
        with pytest.raises(Refused):
            dispatcher.invoke("source", inputs, invocation_id="source-reuse")
    (ledger,) = (cfg.operations_root / "sessions").glob("*/ledger.v1")
    saved = open_ledger_reader(cfg.operations_root, ledger.parent.name)
    assert not saved.invocation("source-reuse").acts
    ((_, address),) = saved.acts()[0].record_ids
    add_one_more_record(cfg)
    assert _evidence(path, saved.actor, "--invocation-id", "source-reuse") == 0
    assert json.loads(capsys.readouterr().out) == {
        "version": 1,
        "verdict": "reused-source",
        "actor": saved.actor,
        "invocation_id": "source-reuse",
        "command": "source",
        "input_digest": saved.invocation("source-reuse").input_digest,
        "record_id": address,
    }


@pytest.mark.parametrize("claimed", [False, True])
def test_writer_evidence_requires_historical_snapshot_for_absence(recovery_world, capsys, claimed):
    path, cfg = recovery_world
    before = _heads_hash(path, capsys)
    session = open_session(cfg)
    try:
        if claimed:
            session.claim_invocation("before-effect", "source", "1" * 64)
    finally:
        session.close()
    assert _evidence(path, session.actor, "--invocation-id", "before-effect") == 3
    assert json.loads(capsys.readouterr().err)["refusal"]["code"] == "outcome-unknown"
    assert _evidence(path, session.actor, "--invocation-id", "before-effect", "--before-heads-sha256", before) == 0
    assert json.loads(capsys.readouterr().out)["verdict"] == "absent"
    add_one_more_record(cfg)
    assert _evidence(path, session.actor, "--invocation-id", "before-effect", "--before-heads-sha256", before) == 3
    assert json.loads(capsys.readouterr().err)["refusal"]["code"] == "outcome-unknown"


@pytest.mark.parametrize("defect", ["wrong-actor", "wrong-world", "torn-ledger"])
def test_writer_evidence_refuses_unbound_ledger(recovery_world, capsys, defect):
    path, cfg = recovery_world
    before = _heads_hash(path, capsys)
    session = open_session(cfg)
    session.close()
    actor = session.actor
    if defect == "wrong-actor":
        actor = "session:" + "f" * 32
    elif defect == "wrong-world":
        path.write_text(path.read_text().replace(cfg.world.world_id, "f" * 32))
    else:
        with ledger_path(cfg.operations_root, session.session_id).open("ab") as stream:
            stream.write(b'{"line":')
    assert _evidence(path, actor, "--invocation-id", "unknown", "--before-heads-sha256", before) == 3
    assert json.loads(capsys.readouterr().err)["refusal"]["code"] in {"outcome-unknown", "world-mismatch"}


def test_writer_evidence_preserves_pending_world_bytes(recovery_world, capsys, monkeypatch):
    from atoms.coordinator import commit
    from beliefs.root import log_seam, open_world
    from helpers.world import FIXTURE_AUTHORITY

    path, cfg = recovery_world
    before = _heads_hash(path, capsys)
    session = open_session(cfg)
    session.close()
    world = open_world(cfg.world, authority=FIXTURE_AUTHORITY)

    def interrupt_settlement(*args, **kwargs):
        raise OSError("stopped before world settlement")

    with monkeypatch.context() as fault:
        fault.setattr(commit, "append_entry", interrupt_settlement)
        with pytest.raises(Exception, match="stopped before world settlement"):
            world.retire(session.corpus_id)
    chain = cfg.world.world_root / ".#~chain"
    pending = {entry.name: entry.read_bytes() for entry in chain.iterdir()}
    assert log_seam().inspect_detached(cfg.world.world_root).pending
    monkeypatch.setattr(cli.ReadContext, "open", lambda *_: pytest.fail("opened a resolving world"))
    assert _evidence(path, session.actor, "--invocation-id", "unknown", "--before-heads-sha256", before) == 3
    assert json.loads(capsys.readouterr().err)["refusal"]["code"] == "outcome-unknown"
    assert {entry.name: entry.read_bytes() for entry in chain.iterdir()} == pending


@pytest.mark.parametrize("boundary,verdict", [
    ("before-claim", "absent"),
    ("after-claim", "absent"),
    ("intent", "outcome-unknown"),
    ("registration", "outcome-unknown"),
    ("committed", "outcome-unknown"),
    ("act", "committed"),
])
def test_writer_evidence_after_service_loss(recovery_world, certified_work, short_tmp, capsys, boundary, verdict):
    import os
    from pathlib import Path
    import select
    import signal
    import socket
    import subprocess
    import sys
    import time

    from beliefs.root import log_seam

    path, cfg = recovery_world
    address = cfg.service_socket
    before = _heads_hash(path, capsys)
    home = short_tmp / "home"
    home.mkdir()
    env = {"PATH": os.environ["PATH"], "HOME": str(home), "PYTHONDONTWRITEBYTECODE": "1"}
    launcher = Path(__file__).parent / "helpers" / "attended_crash.py"
    log_path = short_tmp / "child.log"

    def await_socket(child):
        deadline = time.monotonic() + 15
        while not address.is_socket() and child.poll() is None and time.monotonic() < deadline:
            time.sleep(0.02)
        assert address.is_socket() and child.poll() is None, log_path.read_text()
        return address.stat()

    def actor():
        assert cli.main(["writer", "status", "--config", str(path)]) == 0
        return json.loads(capsys.readouterr().out)["actor"]

    def stop(child):
        if child.poll() is None:
            child.terminate()
            try:
                child.wait(timeout=5)
            except subprocess.TimeoutExpired:
                child.kill()
        child.wait(timeout=5)

    read_fd, write_fd = os.pipe()
    with log_path.open("w") as log:
        try:
            old = subprocess.Popen(
                [sys.executable, str(launcher), "--config", str(path),
                 "--write-root", str(cfg.write_root), "--disposable", str(certified_work),
                 "--command", "source", "--boundary", boundary, "--control-fd", str(write_fd)],
                stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                env=env, pass_fds=(write_fd,),
            )
        finally:
            os.close(write_fd)
        try:
            bound = await_socket(old)
            original_actor = actor()
            with socket.socket(socket.AF_UNIX) as client:
                client.settimeout(10)
                client.connect(str(address))
                client.sendall(json.dumps({
                    "command": "source", "invocation_id": "interrupted-source",
                    "inputs": {"title": "Crash fixture", "doi": "10.1000/crash-fixture"},
                    "expected_writer": original_actor,
                }).encode() + b"\n")
                assert select.select([read_fd], [], [], 15)[0], log_path.read_text()
                assert os.read(read_fd, 128).strip().decode() == boundary, log_path.read_text()
                old.kill()
                assert old.wait(timeout=10) == -signal.SIGKILL
                assert client.recv(1) == b""
            assert address.is_socket() and os.path.samestat(address.stat(), bound)
            address.unlink()
        finally:
            os.close(read_fd)
            stop(old)

        ledger = open_ledger_reader(cfg.operations_root, original_actor.removeprefix("session:"))
        invocation = ledger.invocation("interrupted-source")
        assert not ledger.closed
        assert (invocation is None) == (boundary == "before-claim")
        assert bool(ledger.acts()) == (boundary == "act")
        before_start = log_seam().inspect_detached(cfg.write_root)
        if boundary == "registration":
            assert before_start.pending
        replacement = subprocess.Popen(
            [sys.executable, "-m", "science.cli", "serve", "--config", str(path)],
            stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT, env=env,
        )
        try:
            await_socket(replacement)
            new_actor = actor()
            assert new_actor != original_actor
            new_ledger = open_ledger_reader(cfg.operations_root, new_actor.removeprefix("session:"))
            after_start = log_seam().inspect_detached(cfg.write_root)
            code = _evidence(path, original_actor, "--invocation-id", "interrupted-source",
                             "--before-heads-sha256", before)
            captured = capsys.readouterr()
            if verdict == "outcome-unknown":
                assert code == 3
                assert json.loads(captured.err)["refusal"]["code"] == verdict
            else:
                assert code == 0
                outcome = json.loads(captured.out)
                assert outcome["verdict"] == verdict and outcome["actor"] == original_actor
            assert log_seam().inspect_detached(cfg.write_root) == after_start
            assert not new_ledger.acts()
            if verdict == "absent":
                assert cli.main(["source", "--config", str(path), "--title", "Crash fixture",
                                 "--doi", "10.1000/crash-fixture", "--expect-writer", new_actor]) == 0
                refreshed = open_ledger_reader(cfg.operations_root, new_actor.removeprefix("session:"))
                assert len(refreshed.acts()) == 1
        finally:
            stop(replacement)
