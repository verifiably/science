from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import subprocess
import sys
from threading import Event

import pytest

from science import evidence
from science.evidence import EvidenceCorrupt, EvidenceMissing, EvidenceStore, EvidenceTooLarge, StoredObject


DATA = b"catalog fixture"
DIGEST = sha256(DATA).hexdigest()
LIMIT = 4_194_304


def test_install_then_read(tmp_path):
    store = EvidenceStore(tmp_path)
    assert store.install(DATA) == StoredObject(DIGEST, len(DATA))
    assert store.stat(DIGEST, len(DATA)) is None
    assert store.read(DIGEST, len(DATA)) == DATA
    assert (tmp_path / "sharing-evidence" / "sha256" / DIGEST).read_bytes() == DATA


def test_install_syncs_existing_and_new_directories(tmp_path, monkeypatch):
    store = EvidenceStore(tmp_path)
    parent = tmp_path / "sharing-evidence"
    directories = [parent / "sha256", parent, tmp_path]
    synced = []
    real_sync = evidence._fsync_directory

    def record(path):
        real_sync(path)
        synced.append(path)

    monkeypatch.setattr(evidence, "_fsync_directory", record)
    store.install(DATA)
    assert synced[:3] == directories
    first_syncs = synced.copy()
    synced.clear()
    store.install(DATA)
    assert synced == first_syncs


def test_install_syncs_directories_created_by_stalled_installer(tmp_path, monkeypatch):
    root = tmp_path / "new" / "operations"
    first_store = EvidenceStore(root)
    directory = root / "sharing-evidence" / "sha256"
    stalled = Event()
    resume = Event()
    real_link = os.link
    real_sync = evidence._fsync_directory
    synced = []

    def stall_first_link(source, target):
        if not stalled.is_set():
            stalled.set()
            assert resume.wait(5)
        real_link(source, target)

    def record(path):
        real_sync(path)
        synced.append(path)

    monkeypatch.setattr(os, "link", stall_first_link)
    monkeypatch.setattr(evidence, "_fsync_directory", record)
    with ThreadPoolExecutor(max_workers=1) as worker:
        first = worker.submit(first_store.install, DATA)
        try:
            assert stalled.wait(5)
            assert EvidenceStore(root).install(DATA) == StoredObject(DIGEST, len(DATA))
            assert synced[:5] == [directory, directory.parent, root, root.parent, tmp_path]
        finally:
            resume.set()
        assert first.result(timeout=5) == StoredObject(DIGEST, len(DATA))
    assert list(directory.iterdir()) == [directory / DIGEST]


def test_install_converges_across_processes(tmp_path):
    script = """
import sys
from pathlib import Path
from science.evidence import EvidenceStore
sys.stdin.buffer.read(1)
print(EvidenceStore(Path(sys.argv[1])).install(bytes.fromhex(sys.argv[2])).sha256)
"""
    env = {"PATH": os.environ["PATH"], "HOME": str(tmp_path)}
    args = [sys.executable, "-c", script, str(tmp_path), DATA.hex()]
    with subprocess.Popen(args, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as first:
        with subprocess.Popen(args, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as second:
            try:
                for process in (first, second):
                    process.stdin.write(b"x")
                    process.stdin.flush()
                for process in (first, second):
                    stdout, _ = process.communicate(timeout=10)
                    assert process.returncode == 0
                    assert stdout.strip().decode() == DIGEST
            finally:
                for process in (first, second):
                    if process.poll() is None:
                        process.kill()
    directory = tmp_path / "sharing-evidence" / "sha256"
    assert list(directory.iterdir()) == [directory / DIGEST]


@pytest.mark.parametrize("stream", [False, True])
def test_install_enforces_limit_before_writing(tmp_path, stream):
    store = EvidenceStore(tmp_path)
    data = b"x" * LIMIT
    if stream:
        source = BytesIO(data + b"xx")
        with pytest.raises(EvidenceTooLarge):
            store.install_stream(source)
        assert source.tell() == LIMIT + 1
    else:
        with pytest.raises(EvidenceTooLarge, match=sha256(data + b"x").hexdigest()):
            store.install(data + b"x")
    assert list(tmp_path.iterdir()) == []
    result = store.install_stream(BytesIO(data)) if stream else store.install(data)
    assert result == StoredObject(sha256(data).hexdigest(), LIMIT)


def test_install_preserves_existing_corrupt_object(tmp_path):
    store = EvidenceStore(tmp_path)
    store.install(DATA)
    path = tmp_path / "sharing-evidence" / "sha256" / DIGEST
    wrong = b"x" * len(DATA)
    path.write_bytes(wrong)
    assert store.stat(DIGEST, len(DATA)) is None
    with pytest.raises(EvidenceCorrupt, match=DIGEST):
        store.install(DATA)
    assert path.read_bytes() == wrong
    assert list(path.parent.iterdir()) == [path]


def test_install_interrupted_after_temp_fsync(tmp_path, monkeypatch):
    store = EvidenceStore(tmp_path)

    def interrupted(_source, _target):
        raise OSError("interrupted before install")

    monkeypatch.setattr(os, "link", interrupted)
    with pytest.raises(OSError, match="interrupted"):
        store.install(DATA)
    assert list((tmp_path / "sharing-evidence" / "sha256").iterdir()) == []


@pytest.mark.parametrize("method", ["stat", "read"])
def test_missing_and_truncated_objects(tmp_path, method):
    store = EvidenceStore(tmp_path)
    check = getattr(store, method)
    with pytest.raises(EvidenceMissing, match=DIGEST):
        check(DIGEST, len(DATA))
    store.install(DATA)
    (tmp_path / "sharing-evidence" / "sha256" / DIGEST).write_bytes(DATA[:-1])
    with pytest.raises(EvidenceCorrupt, match=DIGEST):
        check(DIGEST, len(DATA))


def test_read_refuses_symlink_and_invalid_digest(tmp_path):
    store = EvidenceStore(tmp_path)
    store.install(DATA)
    path = tmp_path / "sharing-evidence" / "sha256" / DIGEST
    target = tmp_path / "other"
    path.rename(target)
    path.symlink_to(target)
    with pytest.raises(EvidenceCorrupt, match=DIGEST):
        store.read(DIGEST, len(DATA))
    with pytest.raises(EvidenceCorrupt, match="invalid digest"):
        store.read("../../other", len(DATA))


def test_install_syncs_new_ancestor_entries(tmp_path, monkeypatch):
    root = tmp_path / "new" / "operations"
    synced = []
    real_sync = evidence._fsync_directory

    def record(path):
        real_sync(path)
        synced.append(path)

    monkeypatch.setattr(evidence, "_fsync_directory", record)
    EvidenceStore(root).install(DATA)
    assert synced[:5] == [root / "sharing-evidence" / "sha256", root / "sharing-evidence", root, root.parent, tmp_path]


def test_install_under_a_search_only_ancestor(tmp_path):
    ancestor = tmp_path / "search-only"
    root = ancestor / "operations"
    root.mkdir(parents=True)
    store = EvidenceStore(root)
    ancestor.chmod(0o100)
    try:
        if os.access(ancestor, os.R_OK, effective_ids=True):
            pytest.skip("the effective user can override directory permissions")
        assert store.install(DATA) == StoredObject(DIGEST, len(DATA))
        assert store.read(DIGEST, len(DATA)) == DATA
    finally:
        ancestor.chmod(0o700)
