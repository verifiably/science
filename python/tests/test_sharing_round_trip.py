"""Recover a disposable sharing backup from old and new dispatch ledger evidence."""
import json
import shutil

import pytest
from beliefs.session import ArtifactLine, ConfirmationLine, SharingLine

from helpers.commons import a_identity, write_commons_config
from helpers.synthetic import side_evidence_handler, synthetic_decls_and_handlers
from science.config import ReadContext, load_config
from science.dispatch import Dispatcher
from science.session import open_session
from science.sharing import SharingRegistry, SharingReplayRefused, rebuild_pairs, replay
from science.transport_git import GitTransport


def projections(root):
    names = ("pins", "pairs", "candidates", "history")
    paths = [path for name in names for path in (root / name).glob("*.json")]
    paths.extend(path for name in ("follows.json", "exports.json", "projection.v2") if (path := root / name).is_file())
    return {path.relative_to(root): path.read_bytes() for path in paths}


def test_old_and_new_sharing_replay_round_trip(adopted, tmp_path, monkeypatch):
    cfg = adopted.b
    ids = a_identity(adopted.a)
    registry = SharingRegistry(cfg.sharing_root)
    pin = registry.pin(ids["corpus_id"])
    binding = registry.bindings()[ids["world"]]
    config_path = write_commons_config(cfg)
    legacy = cfg.sharing_root / "providers"
    legacy.mkdir()
    (legacy / f"{binding.world}.json").write_text(json.dumps({
        "version": 1, "world": binding.world, "confirmed": True,
        "bound_since": binding.pairs[0].bound_since, "locations": list(binding.confirmed_locations), "via": [],
    }))
    for directory in ("pairs", "history"):
        shutil.rmtree(cfg.sharing_root / directory)
    (cfg.sharing_root / "projection.v2").unlink()

    cfg = load_config(config_path)
    registry = SharingRegistry(cfg.sharing_root)
    assert not legacy.exists()
    assert registry.pin(pin.corpus_id) == pin
    assert registry.bindings()[binding.world] == binding

    decls, handlers = synthetic_decls_and_handlers()
    handlers["share-probe"] = side_evidence_handler
    session = open_session(cfg)
    try:
        dispatcher = Dispatcher(decls, handlers, ReadContext.open(cfg), session=session)
        dispatcher.invoke("share-probe", {"corpus_id": pin.corpus_id}, invocation_id="side-evidence")
        events = session.invocation_sharing_events("side-evidence")
        assert [type(event) for event in events] == [SharingLine, ArtifactLine, ConfirmationLine, SharingLine]
        artifact = events[1]
    finally:
        session.close()

    expected = projections(cfg.sharing_root)
    operations = tmp_path / "backup-operations"
    sharing = tmp_path / "backup-sharing"
    shutil.copytree(cfg.operations_root, operations)
    shutil.copytree(cfg.sharing_root, sharing)
    for path in expected:
        (sharing / path).unlink()

    def offline(*args, **kwargs):
        pytest.fail("offline replay attempted Git transport")

    monkeypatch.setattr(GitTransport, "_run", offline)
    backup = SharingRegistry(sharing)
    rebuild_pairs(backup, operations)
    replay(backup, operations, artifacts=True)
    assert projections(sharing) == expected
    assert any(receipt.sha256 == artifact.sha256 for receipt in backup.follows())
    assert backup.pin(pin.corpus_id).source == pin.source
    assert backup.pin_confirmation(pin.corpus_id).location == binding.pairs[0].location

    missing_ops = tmp_path / "damaged-operations"
    missing_sharing = tmp_path / "damaged-sharing"
    shutil.copytree(operations, missing_ops)
    shutil.copytree(sharing, missing_sharing)
    retained = missing_ops / "sharing-evidence" / "sha256" / artifact.sha256
    exact = retained.read_bytes()
    retained.unlink()
    damaged = SharingRegistry(missing_sharing)
    with pytest.raises(SharingReplayRefused, match="side-evidence") as refusal:
        replay(damaged, missing_ops, artifacts=True)
    assert artifact.sha256 in str(refusal.value)
    retained.write_bytes(exact)
    replay(damaged, missing_ops, artifacts=True)
    assert projections(missing_sharing) == expected
