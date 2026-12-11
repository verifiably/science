import os
import stat
from hashlib import sha256

import pytest

from science import local_export
from science.local_export import ExportTarget, install, require_target_paths
from science.refusal import Refused


def _target(path, content: bytes) -> ExportTarget:
    path.write_bytes(content)
    return ExportTarget(path, "sha256:" + sha256(content).hexdigest(), "member", len(content))


@pytest.mark.parametrize("names", [[], ["a", "a"], ["a", "a/b"], ["a\\b"], ["../a"]])
def test_require_target_paths_refuses_unsafe_name_sets(names):
    with pytest.raises(Refused) as caught:
        require_target_paths(names)
    assert caught.value.refusal.code == "invalid-input"
    assert caught.value.refusal.data["reason"] == "invalid-output-path"


def test_require_target_paths_accepts_nested_distinct_names():
    require_target_paths(["a/b", "a/c", "d"])


def test_install_reports_outcome_unknown_when_finishing_fails_after_the_rename(tmp_path, monkeypatch):
    check = local_export._require_current_parent

    def fail_once_installed(destination, parent_fd, *, installed):
        if installed:
            raise OSError("finishing failed")
        check(destination, parent_fd, installed=installed)

    monkeypatch.setattr(local_export, "_require_current_parent", fail_once_installed)
    destination = tmp_path / "out"
    with pytest.raises(Refused) as caught:
        install(destination, {"x/data": _target(tmp_path / "held", b"held bytes")})
    assert caught.value.refusal.code == "outcome-unknown"
    assert caught.value.refusal.data["reason"] == "export-finalization-failed"
    assert (destination / "x/data").read_bytes() == b"held bytes"
    assert not list(tmp_path.glob(".science-export-*"))


def test_install_refuses_a_holding_that_grows_during_the_copy(tmp_path, monkeypatch):
    fstat = os.fstat

    def stale_size(descriptor):
        info = fstat(descriptor)
        if not stat.S_ISREG(info.st_mode):
            return info
        fields = list(info)
        fields[stat.ST_SIZE] -= 1
        return os.stat_result(fields)

    target = _target(tmp_path / "held", b"held bytes")
    monkeypatch.setattr(local_export.os, "fstat", stale_size)
    destination = tmp_path / "out"
    with pytest.raises(Refused) as caught:
        install(destination, {"data": ExportTarget(target.source, target.digest, "member")})
    assert caught.value.refusal.code == "read-unavailable"
    assert caught.value.refusal.data["reason"] == "copy-failed"
    assert "grew" in caught.value.refusal.message
    assert not destination.exists()
    assert not list(tmp_path.glob(".science-export-*"))
