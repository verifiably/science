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
