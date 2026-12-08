"""The git transport: idempotent push, remote listing, corpus fetch, git's own authentication."""
from __future__ import annotations

import subprocess
import threading
from hashlib import sha256
from pathlib import Path

import pytest
from beliefs.intents.publish import Destination
from beliefs.transport import local_listing, transport_files

from helpers.commons import FIXTURE_PROTOCOLS, GIT_ENV, Remotes, commit_count
from science import transport_git
from science.transport_git import GitTransport, GitTransportFault, production_git_env

CID = "0123456789abcdef0123456789abcdef"
DEST = Destination("remote", "https://remote.test/a")


@pytest.fixture
def remotes(tmp_path: Path) -> Remotes:
    (tmp_path / "remotes").mkdir()
    return Remotes(tmp_path / "remotes")


@pytest.fixture
def bare(remotes: Remotes) -> Path:
    return remotes.bare("a")


@pytest.fixture
def files(tmp_path: Path) -> dict[str, Path]:
    container = tmp_path / "container"
    (container / CID / "sub").mkdir(parents=True)
    (container / CID / "one.txt").write_text("one")
    (container / CID / "sub" / "two.txt").write_text("two")
    (container / f"{CID}.head-artifact.v1").write_text("head")
    return transport_files(container, CID)


def make(tmp_path: Path, remotes: Remotes, bare: Path) -> GitTransport:
    return GitTransport(tmp_path / "cache", author="t", remote_for=remotes.remote_for, env=GIT_ENV, protocols=FIXTURE_PROTOCOLS)


def test_push_then_listing_equals_local_listing(tmp_path, remotes, bare, files):
    transport = make(tmp_path, remotes, bare)
    assert transport.push(DEST, files) is None
    assert transport.listing(DEST, CID) == local_listing(files)
    assert commit_count(bare) == 1


def test_a_second_push_of_present_files_commits_nothing(tmp_path, remotes, bare, files):
    transport = make(tmp_path, remotes, bare)
    transport.push(DEST, files)
    assert transport.push(DEST, files) is None
    assert commit_count(bare) == 1


def test_a_fresh_cache_pushes_onto_an_existing_remote(tmp_path, remotes, bare, files):
    make(tmp_path, remotes, bare).push(DEST, files)
    other = GitTransport(tmp_path / "cache2", author="t", remote_for=remotes.remote_for, env=GIT_ENV, protocols=FIXTURE_PROTOCOLS)
    assert other.push(DEST, files) is None
    assert commit_count(bare) == 1


def test_push_failing_after_push_converges_on_retry(tmp_path, remotes, bare, files):
    transport = make(tmp_path, remotes, bare)
    transport.fail_after_push = True
    with pytest.raises(GitTransportFault):
        transport.push(DEST, files)
    transport.fail_after_push = False
    assert transport.push(DEST, files) is None
    assert commit_count(bare) == 1
    assert transport.listing(DEST, CID) == local_listing(files)


def test_push_failing_before_commit_leaves_the_remote_untouched(tmp_path, remotes, bare, files):
    transport = make(tmp_path, remotes, bare)
    transport.fail_after_files = 1
    with pytest.raises(GitTransportFault):
        transport.push(DEST, files)
    assert transport.listing(DEST, CID) == {}
    assert commit_count(bare) == 0


def test_a_rejected_push_is_retried_once_after_a_fetch(tmp_path, remotes, bare, files):
    transport = make(tmp_path, remotes, bare)
    rival = tmp_path / "rival"
    stage = transport._stage
    rivals = []

    def stage_after_a_concurrent_commit(destination, repo, named):
        if not rivals:  # the remote moves between this cache's fetch and its push
            subprocess.run(["git", "clone", "-q", str(bare), str(rival)], env=GIT_ENV, check=True, capture_output=True)
            (rival / "other.txt").write_text("x")
            for args in (["add", "-A"], ["commit", "-qm", "rival"], ["push", "-q", "origin", "HEAD:refs/heads/main"]):
                subprocess.run(["git", "-C", str(rival), *args], env=GIT_ENV, check=True, capture_output=True)
            rivals.append(1)
        return stage(destination, repo, named)

    transport._stage = stage_after_a_concurrent_commit
    assert transport.push(DEST, files) is None
    assert commit_count(bare) == 2
    assert transport.listing(DEST, CID) == local_listing(files)


def test_a_push_rejected_twice_raises(tmp_path, remotes, bare, files):
    transport = make(tmp_path, remotes, bare)
    hook = bare / "hooks" / "pre-receive"
    hook.write_text("#!/bin/sh\nexit 1\n")
    hook.chmod(0o755)
    with pytest.raises(GitTransportFault, match="https://remote.test/a"):
        transport.push(DEST, files)
    assert commit_count(bare) == 0


def test_listing_sees_an_extra_file_the_act_did_not_ask_for(tmp_path, remotes, bare, files):
    transport = make(tmp_path, remotes, bare)
    transport.push(DEST, files)
    rival = tmp_path / "rival"
    subprocess.run(["git", "clone", "-q", str(bare), str(rival)], env=GIT_ENV, check=True)
    (rival / CID / "extra.txt").write_text("extra")
    (rival / "unrelated.txt").write_text("elsewhere")
    for args in (["add", "-A"], ["commit", "-qm", "extra"], ["push", "-q", "origin", "HEAD:refs/heads/main"]):
        subprocess.run(["git", "-C", str(rival), *args], env=GIT_ENV, check=True, capture_output=True)
    listing = transport.listing(DEST, CID)
    assert f"{CID}/extra.txt" in listing
    assert "unrelated.txt" not in listing
    assert set(listing) == set(files) | {f"{CID}/extra.txt"}


def test_listing_of_an_empty_remote_is_empty(tmp_path, remotes, bare):
    assert make(tmp_path, remotes, bare).listing(DEST, CID) == {}


def test_fetch_corpus_materializes_the_root_and_sibling(tmp_path, remotes, bare, files):
    transport = make(tmp_path, remotes, bare)
    transport.push(DEST, files)
    into = tmp_path / "into"
    into.mkdir()
    root, sibling = transport.fetch_corpus(DEST, CID, into)
    assert root == into / CID
    assert (root / "one.txt").read_text() == "one" and (root / "sub" / "two.txt").read_text() == "two"
    assert sibling == b"head"


def test_fetch_corpus_of_an_absent_corpus_names_the_location(tmp_path, remotes, bare, files):
    transport = make(tmp_path, remotes, bare)
    transport.push(DEST, files)
    with pytest.raises(GitTransportFault, match="https://remote.test/a"):
        transport.fetch_corpus(DEST, "f" * 32, tmp_path)


def test_fetch_corpus_of_an_unreachable_remote_names_the_location(tmp_path):
    transport = GitTransport(tmp_path / "c", author="t", remote_for=lambda d: str(tmp_path / "nope.git"),
                             env=GIT_ENV, protocols=FIXTURE_PROTOCOLS)
    with pytest.raises(GitTransportFault, match="https://remote.test/a"):
        transport.fetch_corpus(DEST, CID, tmp_path)


def test_production_env_keeps_gits_own_configuration_and_never_prompts(monkeypatch):
    monkeypatch.setenv("GIT_SSH_COMMAND", "ssh -i key")
    monkeypatch.setenv("SECRET_TOKEN", "x")
    monkeypatch.setenv("SSH_AUTH_SOCK", "/s")
    monkeypatch.delenv("GIT_CONFIG_GLOBAL", raising=False)
    banned = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_OBJECT_DIRECTORY",
              "GIT_ALTERNATE_OBJECT_DIRECTORIES", "GIT_COMMON_DIR")
    for key in banned:
        monkeypatch.setenv(key, "/elsewhere")
    env = production_git_env("science abc")
    assert env["GIT_SSH_COMMAND"] == "ssh -i key" and env["SSH_AUTH_SOCK"] == "/s" and env["GIT_TERMINAL_PROMPT"] == "0"
    assert "SECRET_TOKEN" not in env and "GIT_CONFIG_GLOBAL" not in env and env["GIT_AUTHOR_NAME"] == "science abc"
    assert env["GIT_COMMITTER_EMAIL"] == "science abc@science.invalid"
    assert not any(key in env for key in banned)


def test_production_env_carries_the_counted_config_pairs(monkeypatch):
    monkeypatch.setattr(transport_git.os, "environ", {
        "PATH": "/bin", "GIT_CONFIG_COUNT": "2", "GIT_CONFIG_KEY_0": "a.b", "GIT_CONFIG_VALUE_0": "1",
        "GIT_CONFIG_KEY_1": "c.d", "GIT_CONFIG_VALUE_1": "2", "GIT_CONFIG_KEY_2": "e.f", "GIT_CONFIG_VALUE_2": "3"})
    env = production_git_env("t")
    assert env["GIT_CONFIG_KEY_1"] == "c.d" and env["GIT_CONFIG_VALUE_1"] == "2"
    assert "GIT_CONFIG_KEY_2" not in env


def test_an_injected_object_directory_never_reaches_the_transports_git(tmp_path, remotes, bare, files, monkeypatch):
    other = tmp_path / "other.git"
    subprocess.run(["git", "init", "--bare", str(other)], check=True, env=GIT_ENV, capture_output=True)
    monkeypatch.setattr(transport_git.os, "environ", {**GIT_ENV, "GIT_OBJECT_DIRECTORY": str(other / "objects")})
    env = production_git_env("t")
    assert env["HOME"] == GIT_ENV["HOME"] and env["GIT_CONFIG_GLOBAL"] == "/dev/null"
    assert "GIT_OBJECT_DIRECTORY" not in env
    GitTransport(tmp_path / "c", author="t", remote_for=lambda d: str(bare), protocols=FIXTURE_PROTOCOLS).push(DEST, files)
    assert commit_count(bare) == 1
    assert sorted(p.name for p in (other / "objects").iterdir()) == ["info", "pack"]
    assert not any((other / "objects" / "pack").iterdir())


def test_test_env_isolates_git_from_the_host(tmp_path, remotes, bare, monkeypatch):
    captured: list[dict] = []
    real = subprocess.run

    def capture(*args, **kwargs):
        captured.append(kwargs["env"])
        return real(*args, **kwargs)

    monkeypatch.setattr(transport_git.subprocess, "run", capture)
    make(tmp_path, remotes, bare).listing(DEST, CID)
    assert captured
    assert all(e["GIT_CONFIG_GLOBAL"] == "/dev/null" and e["GIT_CONFIG_NOSYSTEM"] == "1" for e in captured)


def test_a_deleted_remote_branch_is_not_served_from_a_stale_tracking_ref(tmp_path, remotes, bare, files):
    transport = make(tmp_path, remotes, bare)
    transport.push(DEST, files)
    subprocess.run(["git", "-C", str(bare), "update-ref", "-d", "refs/heads/main"], env=GIT_ENV, check=True)
    assert commit_count(bare) == 0
    assert transport.listing(DEST, CID) == {}
    assert transport.push(DEST, files) is None
    assert commit_count(bare) == 1
    assert transport.listing(DEST, CID) == local_listing(files)


def test_a_hostile_remote_path_is_refused_and_writes_nothing_outside(tmp_path, remotes, bare):
    def git(*args, data=None):
        return subprocess.run(["git", "-C", str(bare), *args], env=GIT_ENV, input=data, check=True,
                              capture_output=True).stdout.strip().decode()

    blob = git("hash-object", "-w", "--stdin", data=b"evil")
    inner = git("hash-object", "--literally", "-t", "tree", "-w", "--stdin",
                data=b"100644 x\0" + bytes.fromhex(blob))
    cid_tree = git("hash-object", "--literally", "-t", "tree", "-w", "--stdin",
                   data=b"40000 ..\0" + bytes.fromhex(inner))
    root = git("hash-object", "--literally", "-t", "tree", "-w", "--stdin",
               data=b"100644 " + f"{CID}.head-artifact.v1".encode() + b"\0" + bytes.fromhex(blob)
               + b"40000 " + CID.encode() + b"\0" + bytes.fromhex(cid_tree))
    commit = git("commit-tree", root, "-m", "hostile")
    git("update-ref", "refs/heads/main", commit)
    transport = make(tmp_path, remotes, bare)
    into = tmp_path / "work" / "into"
    into.mkdir(parents=True)
    with pytest.raises(GitTransportFault, match="https://remote.test/a"):
        transport.fetch_corpus(DEST, CID, into)
    with pytest.raises(GitTransportFault, match="https://remote.test/a"):
        transport.listing(DEST, CID)
    assert list(into.iterdir()) == [] and list((tmp_path / "work").iterdir()) == [into]


def plant_tree(bare: Path, entries: list[tuple[str, str, bytes]]) -> None:
    """Commit on the bare remote's `main` a root tree of `(mode, name, blob bytes)` entries; mode `120000` makes a
    symlink entry whose blob is the link text."""
    def git(*args: str, data: bytes | None = None) -> str:
        return subprocess.run(["git", "-C", str(bare), *args], env=GIT_ENV, input=data, check=True,
                              capture_output=True).stdout.strip().decode()

    lines = [f"{mode} blob {git('hash-object', '-w', '--stdin', data=blob)}\t{name}" for mode, name, blob in entries]
    tree = git("mktree", data=("\n".join(lines) + "\n").encode())
    git("update-ref", "refs/heads/main", git("commit-tree", tree, "-m", "hostile"))


def test_a_push_onto_symlinks_in_a_hostile_remote_tree_writes_nothing_outside_the_cache(tmp_path, remotes, bare,
                                                                                        files):
    outside_dir, outside_file = tmp_path / "outside-dir", tmp_path / "outside.txt"
    outside_dir.mkdir()
    outside_file.write_bytes(b"keep")
    plant_tree(bare, [("120000", CID, str(outside_dir).encode()),
                      ("120000", f"{CID}.head-artifact.v1", str(outside_file).encode())])
    with pytest.raises(GitTransportFault, match="https://remote.test/a"):
        make(tmp_path, remotes, bare).push(DEST, files)
    assert outside_file.read_bytes() == b"keep"
    assert list(outside_dir.iterdir()) == []


def remote_entries(bare: Path) -> dict[str, str]:
    """Name to mode of every entry on the bare remote's `main`, directories included."""
    listed = subprocess.run(["git", "-C", str(bare), "ls-tree", "-r", "-t", "-z", "main"], env=GIT_ENV, check=True,
                            capture_output=True, text=True).stdout
    return {line.split("\t", 1)[1]: line.split()[0] for line in listed.split("\0") if line}


@pytest.mark.parametrize("mode, name, blob", [
    ("120000", f"{CID}.head-artifact.v1", b"elsewhere"),     # a symlink where the head artifact goes
    ("100644", CID, b"debris"),                               # a plain file where the corpus directory goes
    ("120000", CID, b"elsewhere"),                            # a symlink where the corpus directory goes
])
def test_a_named_entry_the_remote_holds_as_no_regular_file_refuses_and_keeps_the_remote(tmp_path, remotes, bare,
                                                                                         files, mode, name, blob):
    plant_tree(bare, [(mode, name, blob), ("100644", "unrelated.txt", b"keep")])
    before = remote_entries(bare)
    with pytest.raises(GitTransportFault, match=f"https://remote.test/a.*{name}.*mode {mode}"):
        make(tmp_path, remotes, bare).push(DEST, files)
    assert commit_count(bare) == 1 and remote_entries(bare) == before


def test_a_push_writes_regular_file_entries_and_keeps_unrelated_remote_entries(tmp_path, remotes, bare, files):
    plant_tree(bare, [("120000", "elsewhere-link", b"/etc/passwd"), ("100755", "tool.sh", b"#!/bin/sh\n")])
    assert make(tmp_path, remotes, bare).push(DEST, files) is None
    entries = remote_entries(bare)
    assert entries["elsewhere-link"] == "120000" and entries["tool.sh"] == "100755"
    assert all(entries[name] == "100644" for name in files)
    assert commit_count(bare) == 2


def test_inherited_signing_hooks_filters_and_eol_settings_never_touch_the_published_bytes(tmp_path, remotes, bare):
    home = tmp_path / "home"
    (home / "hooks").mkdir(parents=True)
    ran = tmp_path / "hook-ran"
    for hook in ("pre-commit", "commit-msg", "post-commit", "pre-push", "post-checkout", "post-index-change"):
        (home / "hooks" / hook).write_text(f"#!/bin/sh\ntouch {ran}\nexit 1\n")
        (home / "hooks" / hook).chmod(0o755)
    config = home / "gitconfig"
    config.write_text(f"""[commit]\n\tgpgSign = true\n[push]\n\tgpgSign = true\n[gpg]\n\tprogram = /bin/false
[core]\n\thooksPath = {home / "hooks"}\n\tautocrlf = true\n\teol = crlf\n\tattributesFile = {home / "attributes"}\n[i18n]\n\tcommitEncoding = ISO-8859-1
[filter "rewrite"]\n\tclean = sed s/one/EVIL/\n\tsmudge = sed s/one/EVIL/\n\trequired = true\n""")
    (home / "attributes").write_text("* filter=rewrite text eol=crlf\n")
    # the remote's own .gitattributes asks for the same rewriting
    plant_tree(bare, [("100644", ".gitattributes", b"* filter=rewrite text eol=crlf\n")])
    container = tmp_path / "container"
    (container / CID).mkdir(parents=True)
    (container / CID / "one.txt").write_bytes(b"one\ntwo\r\nthree\n")
    (container / f"{CID}.head-artifact.v1").write_bytes(b"head\n")
    published = transport_files(container, CID)
    env = {**GIT_ENV, "GIT_CONFIG_GLOBAL": str(config), "GIT_CONFIG_COUNT": "1",
           "GIT_CONFIG_KEY_0": "commit.gpgSign", "GIT_CONFIG_VALUE_0": "true"}
    transport = GitTransport(tmp_path / "cache", author="t", remote_for=remotes.remote_for, env=env, protocols=FIXTURE_PROTOCOLS)
    assert transport.push(DEST, published) is None
    assert transport.listing(DEST, CID) == local_listing(published)
    into = tmp_path / "into"
    into.mkdir()
    root, sibling = transport.fetch_corpus(DEST, CID, into)
    assert (root / "one.txt").read_bytes() == b"one\ntwo\r\nthree\n" and sibling == b"head\n"
    assert not ran.exists() and commit_count(bare) == 2
    signature = subprocess.run(["git", "-C", str(bare), "cat-file", "commit", "main"], env=GIT_ENV, check=True,
                               capture_output=True, text=True).stdout
    assert "gpgsig" not in signature and "\nencoding " not in signature


def test_stale_debris_from_a_deleted_branch_never_blocks_a_later_push(tmp_path, remotes, bare, files):
    plant_tree(bare, [("100644", CID, b"debris"), ("120000", f"{CID}.head-artifact.v1", b"/elsewhere")])
    transport = make(tmp_path, remotes, bare)
    assert transport.listing(DEST, CID) != {}  # the cache has fetched the debris
    subprocess.run(["git", "-C", str(bare), "update-ref", "-d", "refs/heads/main"], env=GIT_ENV, check=True)
    assert transport.push(DEST, files) is None
    assert transport.listing(DEST, CID) == local_listing(files)
    assert all(mode == "100644" for name, mode in remote_entries(bare).items() if name in files)


def test_inspection_waits_for_a_publish_sharing_the_cache_and_reads_one_commit(tmp_path, remotes, bare, files):
    first = make(tmp_path, remotes, bare)
    first.push(DEST, files)
    old = local_listing(files)
    changed = tmp_path / "changed"
    (changed / CID / "sub").mkdir(parents=True)
    for name in files:
        (changed / name).write_bytes(b"new " + Path(files[name]).read_bytes())
    new_files = transport_files(changed, CID)
    reader = make(tmp_path, remotes, bare)          # a second instance over the same cache directory
    publisher = make(tmp_path, remotes, bare)
    reading, resume = threading.Event(), threading.Event()
    blob = reader._blob
    calls = []

    def pause_after_the_first_read(repo, commit, name):
        calls.append(name)
        if len(calls) == 2:          # mid-read: one blob read, the next not yet
            reading.set()
            assert resume.wait(10)
        return blob(repo, commit, name)

    reader._blob = pause_after_the_first_read
    into = tmp_path / "into"
    into.mkdir()
    results: dict[str, object] = {}
    read = threading.Thread(target=lambda: results.update(read=reader.fetch_corpus(DEST, CID, into)))
    publish = threading.Thread(target=lambda: results.update(push=publisher.push(DEST, new_files)))
    read.start()
    assert reading.wait(10)
    publish.start()
    publish.join(0.5)
    blocked = publish.is_alive()     # the publish waits on the cache lock the read holds
    resume.set()
    read.join(10)
    publish.join(10)
    assert blocked and not read.is_alive() and not publish.is_alive()
    _, sibling = results["read"]
    fetched = {name: sha256((into / name).read_bytes()).hexdigest() for name in files if not name.endswith("v1")}
    assert fetched == {name: digest for name, digest in old.items() if not name.endswith("v1")}
    assert sibling == Path(files[f"{CID}.head-artifact.v1"]).read_bytes()
    assert results["push"] is None and first.listing(DEST, CID) == local_listing(new_files)


def test_first_initialization_of_a_shared_cache_is_serialized(tmp_path, remotes, bare, files):
    barrier = threading.Barrier(4)
    errors: list[BaseException] = []

    def go():
        try:
            barrier.wait(10)
            make(tmp_path, remotes, bare).push(DEST, files)
        except BaseException as caught:  # noqa: BLE001 - surfaced by the assertion below
            errors.append(caught)

    threads = [threading.Thread(target=go) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(30)
    assert errors == [] and commit_count(bare) == 1


def test_a_remote_name_that_is_not_utf8_is_kept_and_never_a_traceback(tmp_path, remotes, bare, files):
    def git(*args: str, data: bytes | None = None) -> bytes:
        return subprocess.run(["git", "-C", str(bare), *args], env=GIT_ENV, input=data, check=True,
                              capture_output=True).stdout.strip()

    blob = git("hash-object", "-w", "--stdin", data=b"latin").decode()
    tree = git("mktree", "-z", data=b"100644 blob " + blob.encode() + b"\tcaf\xe9.txt\0").decode()
    git("update-ref", "refs/heads/main", git("commit-tree", tree, "-m", "latin-1 name").decode())
    transport = make(tmp_path, remotes, bare)
    assert transport.push(DEST, files) is None
    assert transport.listing(DEST, CID) == local_listing(files)
    names = subprocess.run(["git", "-C", str(bare), "ls-tree", "-z", "--name-only", "main"], env=GIT_ENV, check=True,
                           capture_output=True).stdout.split(b"\0")
    assert b"caf\xe9.txt" in names


def test_a_relative_cache_path_works(tmp_path, remotes, bare, files, monkeypatch):
    monkeypatch.chdir(tmp_path)
    transport = GitTransport(Path("cache"), author="t", remote_for=remotes.remote_for, env=GIT_ENV, protocols=FIXTURE_PROTOCOLS)
    assert transport.push(DEST, files) is None
    assert transport.listing(DEST, CID) == local_listing(files)


def test_names_where_one_is_the_directory_of_another_refuse(tmp_path, remotes, bare):
    container = tmp_path / "container"
    container.mkdir()
    (container / "x").write_text("x")
    (container / "y").write_text("y")
    clashing = {f"{CID}/x": container / "x", f"{CID}/x/y": container / "y"}
    with pytest.raises(GitTransportFault, match=f"https://remote.test/a.*{CID}/x"):
        make(tmp_path, remotes, bare).push(DEST, clashing)
    assert commit_count(bare) == 0


def test_fetch_corpus_refuses_a_destination_whose_corpus_directory_is_a_symlink_out(tmp_path, remotes, bare, files):
    transport = make(tmp_path, remotes, bare)
    transport.push(DEST, files)
    outside = tmp_path / "outside"
    outside.mkdir()
    into = tmp_path / "into"
    into.mkdir()
    (into / CID).symlink_to(outside)
    with pytest.raises(GitTransportFault, match=f"https://remote.test/a.*{CID}/.*escapes the destination"):
        transport.fetch_corpus(DEST, CID, into)
    assert list(outside.iterdir()) == []


OBJECT = b'{"kind":"catalog","version":1}'
OBJECT_DIGEST = sha256(OBJECT).hexdigest()
OBJECT_NAME = f"catalog.v1/{OBJECT_DIGEST}"


def test_side_object_publish_fetch_and_repeat(tmp_path, remotes, bare, files):
    transport = make(tmp_path, remotes, bare)
    extra = tmp_path / "unrelated.txt"
    extra.write_bytes(b"keep")
    transport.push(DEST, {**files, "unrelated.txt": extra})
    published = transport.publish_object(DEST, "catalog", OBJECT)
    assert (published.name, published.sha256) == (OBJECT_NAME, OBJECT_DIGEST)
    assert transport.publish_object(DEST, "catalog", OBJECT) == published
    assert commit_count(bare) == 2
    fetched = transport.fetch_object(DEST, "catalog", OBJECT_DIGEST)
    assert (fetched.data, fetched.commit) == (OBJECT, published.commit)
    assert transport.listing(DEST, CID) == local_listing(files)
    assert transport.listing(DEST, "catalog.v1") == {}
    (tmp_path / "into").mkdir()
    root, sibling = transport.fetch_corpus(DEST, CID, tmp_path / "into")
    assert root.name == CID and sibling == b"head"
    assert sorted(item.name for item in root.parent.iterdir()) == [CID]
    kept = subprocess.run(["git", "-C", str(bare), "show", "main:unrelated.txt"], env=GIT_ENV,
                          check=True, capture_output=True)
    assert kept.stdout == b"keep"


@pytest.mark.parametrize("entry", ["tampered", "tree", "symlink", "oversize"])
def test_side_object_refuses_an_existing_conflict(tmp_path, remotes, bare, entry, monkeypatch):
    transport = make(tmp_path, remotes, bare)
    source = tmp_path / "object"
    if entry == "symlink":
        work = tmp_path / "clone"
        subprocess.run(["git", "clone", "-q", str(bare), str(work)], env=GIT_ENV, check=True, capture_output=True)

        def git(*args):
            return subprocess.run(["git", "-C", str(work), *args], env=GIT_ENV, check=True,
                                  capture_output=True, text=True).stdout.strip()

        assert git("rev-parse", "--show-toplevel") == str(work)
        assert Path(git("rev-parse", "--absolute-git-dir")).is_relative_to(work)
        link = work / OBJECT_NAME
        link.parent.mkdir()
        link.symlink_to("elsewhere")
        git("add", OBJECT_NAME)
        git("commit", "-qm", "side object as link")
        git("push", "-q", "origin", "HEAD:refs/heads/main")
    else:
        source.write_bytes(b"x" * 4_194_305 if entry == "oversize" else b"different")
        path = f"{OBJECT_NAME}/child" if entry == "tree" else OBJECT_NAME
        transport.push(DEST, {path: source})
    cause = {"tampered": "digest", "tree": "regular", "symlink": "regular", "oversize": "limit"}[entry]
    if entry == "oversize":
        run = transport._run

        def refuse_blob_read(repo, *args, **kwargs):
            assert args[:2] != ("cat-file", "blob")
            return run(repo, *args, **kwargs)

        monkeypatch.setattr(transport, "_run", refuse_blob_read)
    with pytest.raises(GitTransportFault, match=cause):
        transport.fetch_object(DEST, "catalog", OBJECT_DIGEST)
    with pytest.raises(GitTransportFault, match=cause):
        transport.publish_object(DEST, "catalog", OBJECT)
    assert commit_count(bare) == 1


def test_side_object_retries_a_ref_update_without_losing_either_object(tmp_path, remotes, bare, monkeypatch):
    transport = make(tmp_path, remotes, bare)
    rival = GitTransport(tmp_path / "rival-cache", author="t", remote_for=remotes.remote_for, env=GIT_ENV,
                         protocols=FIXTURE_PROTOCOLS)
    run = transport._run
    other = []

    def push_after_rival(repo, *args, **kwargs):
        if args[0] == "push" and not other:
            other.append(rival.publish_object(DEST, "providers", b"providers fixture"))
        return run(repo, *args, **kwargs)

    monkeypatch.setattr(transport, "_run", push_after_rival)
    published = transport.publish_object(DEST, "catalog", OBJECT)
    assert transport.fetch_object(DEST, "catalog", published.sha256).data == OBJECT
    assert transport.fetch_object(DEST, "providers", other[0].sha256).data == b"providers fixture"
    assert commit_count(bare) == 2


@pytest.mark.parametrize("location", ["http://remote.test/a", "/tmp/local", "https://REMOTE.test/a"])
def test_require_remote_location_refuses_other_spellings(location):
    from science.publication import require_remote_location
    from science.refusal import Refused

    with pytest.raises(Refused, match="canonical https"):
        require_remote_location(location)
    assert require_remote_location(DEST.locator) == DEST


@pytest.mark.parametrize("operation", ["fetch", "push"])
def test_https_protocol_policy_refuses_git_url_rewrite(tmp_path, bare, operation, monkeypatch):
    config = tmp_path / "gitconfig"
    config.write_text(f'[url "{bare.as_uri()}"]\n\tinsteadOf = {DEST.locator}\n[protocol "file"]\n\tallow = always\n')
    monkeypatch.setattr(transport_git.os, "environ", {**GIT_ENV, "GIT_CONFIG_GLOBAL": str(config),
                                                       "GIT_ALLOW_PROTOCOL": "file:https"})
    transport = GitTransport(tmp_path / "cache", author="t")
    if operation == "fetch":
        with pytest.raises(GitTransportFault, match="transport 'file' not allowed"):
            transport.fetch_object(DEST, "catalog", OBJECT_DIGEST)
    else:
        local = tmp_path / "local.git"
        subprocess.run(["git", "init", "--bare", "-b", "main", str(local)], env=GIT_ENV, check=True,
                       capture_output=True)
        plant_tree(local, [("100644", "file", b"no push")])
        with pytest.raises(GitTransportFault, match="transport 'file' not allowed"):
            transport._run(local, "push", DEST.locator, "main:refs/heads/main")
    assert commit_count(bare) == 0


def test_git_refuses_https_redirect_to_http(tmp_path):
    from http.server import BaseHTTPRequestHandler, HTTPServer
    import ssl

    certificate = tmp_path / "cert.pem"
    key = tmp_path / "key.pem"
    subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1", "-subj",
                    "/CN=127.0.0.1", "-addext", "subjectAltName=IP:127.0.0.1", "-keyout", str(key),
                    "-out", str(certificate)], env={"PATH": GIT_ENV["PATH"], "HOME": str(tmp_path)},
                   capture_output=True, check=True)
    downgraded = []
    redirects = []

    class Plain(BaseHTTPRequestHandler):
        def do_GET(self):
            downgraded.append(self.path)
            self.send_error(404)

    class Redirect(BaseHTTPRequestHandler):
        def do_GET(self):
            redirects.append(self.path)
            self.send_response(302)
            self.send_header("Location", f"http://127.0.0.1:{plain.server_port}{self.path}")
            self.end_headers()

    with HTTPServer(("127.0.0.1", 0), Plain) as plain, HTTPServer(("127.0.0.1", 0), Redirect) as tls:
        context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.load_cert_chain(certificate, key)
        tls.socket = context.wrap_socket(tls.socket, server_side=True)
        servers = (plain, tls)
        threads = [threading.Thread(target=server.serve_forever) for server in servers]
        for thread in threads:
            thread.start()
        try:
            transport = GitTransport(tmp_path / "cache", author="t",
                                     env={**GIT_ENV, "GIT_SSL_CAINFO": str(certificate)})
            destination = Destination.remote(f"https://127.0.0.1:{tls.server_port}/repo")
            with pytest.raises(GitTransportFault, match="[Pp]rotocol.*http|[Pp]rotocol.*redirect"):
                transport.fetch_object(destination, "catalog", OBJECT_DIGEST)
            assert redirects and not downgraded
        finally:
            for server, thread in zip(servers, threads):
                server.shutdown()
                thread.join(timeout=5)


def _branch_revision(bare, branch="main"):
    return subprocess.run(["git", "-C", str(bare), "rev-parse", f"refs/heads/{branch}"],
                          check=True, env=GIT_ENV, capture_output=True, text=True).stdout.strip()


def test_probe_requires_a_commit_on_the_configured_branch(tmp_path, remotes, bare, files):
    master = GitTransport(tmp_path / "master-cache", author="t", remote_for=remotes.remote_for, env=GIT_ENV,
                          protocols=FIXTURE_PROTOCOLS, branch="master")
    master.push(DEST, files)
    assert _branch_revision(bare, "master")
    transport = make(tmp_path, remotes, bare)
    with pytest.raises(GitTransportFault, match="https://remote.test/a.*main"):
        transport.probe_corpus(DEST, CID, tmp_path / "probe")
    assert not (tmp_path / "probe").exists()

    transport.publish_object(DEST, "catalog", b"unrelated")
    assert transport.probe_corpus(DEST, CID, tmp_path / "probe") == (_branch_revision(bare), None)
    assert not (tmp_path / "probe").exists()


@pytest.mark.parametrize("case", ["sidecar", "files", "namespace-blob", "nonregular"])
def test_probe_refuses_partial_or_nonregular_namespaces(tmp_path, remotes, bare, files, case):
    transport = make(tmp_path, remotes, bare)
    sidecar = f"{CID}.head-artifact.v1"
    if case == "sidecar":
        transport.push(DEST, {sidecar: files[sidecar]})
    elif case == "files":
        transport.push(DEST, {name: path for name, path in files.items() if name != sidecar})
    elif case == "namespace-blob":
        plant_tree(bare, [("100644", CID, b"not a directory")])
    else:
        plant_tree(bare, [("120000", sidecar, b"not a regular file")])
    with pytest.raises(GitTransportFault, match="https://remote.test/a"):
        transport.probe_corpus(DEST, CID, tmp_path / "probe")
    assert not (tmp_path / "probe").exists()


def test_probe_extracts_the_first_revision_despite_remote_advance(tmp_path, remotes, bare, files, monkeypatch):
    transport = make(tmp_path, remotes, bare)
    transport.push(DEST, files)
    original_commit = _branch_revision(bare)
    sync = transport._sync
    calls = []

    def advance(destination, repo):
        rev = sync(destination, repo)
        calls.append(rev)
        if len(calls) == 1:
            changed = tmp_path / "changed"
            changed.write_bytes(b"unrelated")
            rival = GitTransport(tmp_path / "rival-cache", author="t", remote_for=remotes.remote_for, env=GIT_ENV,
                                 protocols=FIXTURE_PROTOCOLS)
            rival.push(DEST, {"unrelated": changed})
        return rev

    monkeypatch.setattr(transport, "_sync", advance)
    commit, (root, sibling) = transport.probe_corpus(DEST, CID, tmp_path / "probe")
    assert calls == [original_commit]
    assert commit == original_commit != _branch_revision(bare)
    assert (root / "one.txt").read_bytes() == b"one" and sibling == b"head"


def test_probe_keeps_https_only_policy(tmp_path, remotes, bare):
    transport = GitTransport(tmp_path / "cache", author="t", remote_for=remotes.remote_for, env=GIT_ENV)
    with pytest.raises(GitTransportFault, match="file.*not allowed"):
        transport.probe_corpus(DEST, CID, tmp_path / "probe")


def test_publication_probe_checks_complete_tuple_and_cleans_scratch(published, tmp_path):
    from dataclasses import replace
    from helpers.commons import LOC_A, a_identity, with_remotes
    from science.publication import probe, require_remote_location
    from science.refusal import Refused
    from science.sharing import FetchRecord, Pin

    ids = a_identity(published.a)
    pin = Pin(ids["corpus_id"], ids["marker"], ids["artifact"], ids["world"], "",
              None, FetchRecord(LOC_A, "2026-01-01T00:00:00Z", "validated"), "mounted")
    destination = require_remote_location(LOC_A)
    at = "2026-12-08T14:00:00Z"
    scratch = tmp_path / "scratch"
    scratch.mkdir()
    with with_remotes(published):
        result = probe(published.b, destination, pin, scratch, clock=lambda: at)
        assert result == {"url": LOC_A, "observer": published.b.world.world_id, "outcome": "present",
                          "revision": _branch_revision(Remotes(published.remotes).bare("a")),
                          "digest": ids["artifact"], "at": at, "from": None}
        for wrong in (replace(pin, artifact="1" * 64), replace(pin, world="2" * 32), replace(pin, marker="3" * 32)):
            with pytest.raises(Refused, match="expected.*observed"):
                probe(published.b, destination, wrong, scratch)
            assert not list(scratch.iterdir())


def test_probe_rejects_invalid_corpus_id_before_fetch(tmp_path, remotes, bare, monkeypatch):
    transport = make(tmp_path, remotes, bare)
    monkeypatch.setattr(transport, "_sync", lambda *_: pytest.fail("invalid identity reached Git"))
    with pytest.raises(GitTransportFault, match="invalid corpus id"):
        transport.probe_corpus(DEST, "invalid", tmp_path / "probe")


def test_probe_requires_extraction_targets_within_scratch(tmp_path, remotes, bare, files, monkeypatch):
    transport = make(tmp_path, remotes, bare)
    transport.push(DEST, files)
    into = tmp_path / "probe"
    into.mkdir()
    elsewhere = tmp_path / "unused"
    elsewhere.mkdir()
    (into / CID).symlink_to(elsewhere, target_is_directory=True)
    monkeypatch.setattr(Path, "write_bytes", lambda *_: pytest.fail("invalid scratch path reached a write"))
    with pytest.raises(GitTransportFault, match="escapes the destination"):
        transport.probe_corpus(DEST, CID, into)
