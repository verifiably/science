"""The git transport: publishes a corpus to a git remote and reads it back.

`push` is idempotent (a name already present with the same bytes commits nothing), `listing` reports what the
remote holds, and `fetch_corpus` materializes one corpus for `adopt`. Authentication is git's own: the
transport runs git under an allowlisted environment so its credential helpers and configuration stay reachable
while no repository-location override can aim it at another repository."""
from __future__ import annotations

import fcntl
import os
import re
import subprocess
import tempfile
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from beliefs.intents.publish import Destination
from beliefs.transport import TransportAbandoned

from science.evidence import EVIDENCE_LIMIT

__all__ = ["FetchedObject", "GitTransport", "GitTransportFault", "PublishedObject", "identity_remote", "production_git_env"]

GIT_PASSTHROUGH = ("PATH", "HOME", "USER", "LANG", "LC_ALL", "SSH_AUTH_SOCK", "XDG_CONFIG_HOME", "XDG_CACHE_HOME",
                   # git's authentication and configuration variables, by name (an allowlist: a repository- or
                   # object-location override such as GIT_DIR, GIT_WORK_TREE, GIT_INDEX_FILE, GIT_OBJECT_DIRECTORY,
                   # GIT_ALTERNATE_OBJECT_DIRECTORIES, GIT_COMMON_DIR or GIT_NAMESPACE would aim the transport's
                   # commands or its object writes at another repository, and is never passed)
                   "GIT_SSH", "GIT_SSH_COMMAND", "GIT_ASKPASS", "GIT_PROXY_COMMAND", "GIT_CONFIG_GLOBAL",
                   "GIT_CONFIG_SYSTEM", "GIT_CONFIG_NOSYSTEM", "GIT_CONFIG_COUNT", "GIT_SSL_CAINFO", "GIT_SSL_CAPATH")
_HEAD_SUFFIX = ".head-artifact.v1"
_REGULAR = "100644"
_OBJECT_NAMESPACES = {"catalog": "catalog.v1", "providers": "providers.v1"}
# Settings that could change the objects or commits the transport writes, or run code around them, pinned on every
# git call (a `-c` value outranks the user's files and inherited GIT_CONFIG_COUNT pairs). Authentication settings
# (credential helpers, ssh, proxies, url rewrites) are left to git's own configuration.
_PINNED = ("core.hooksPath=/dev/null", "commit.gpgSign=false", "push.gpgSign=false", "core.autocrlf=false",
           "core.safecrlf=false", "core.eol=lf", "core.fsmonitor=false", "core.symlinks=false", "i18n.commitEncoding=UTF-8", "gc.auto=0",
           "maintenance.auto=false", "fetch.recurseSubmodules=false", "submodule.recurse=false")


class GitTransportFault(Exception):
    """A transient failure: the act or its handler sees it, and a retry may succeed."""


@dataclass(frozen=True)
class PublishedObject:
    name: str
    sha256: str
    commit: str


@dataclass(frozen=True)
class FetchedObject:
    data: bytes
    commit: str


def _object_name(kind: str, digest: str) -> str:
    if kind not in _OBJECT_NAMESPACES or re.fullmatch(r"[0-9a-f]{64}", digest) is None:
        raise GitTransportFault(f"invalid side-artifact kind or digest: {kind!r}, {digest!r}")
    return f"{_OBJECT_NAMESPACES[kind]}/{digest}"


def production_git_env(author: str) -> dict[str, str]:
    """The environment git runs under: the allowlisted variables present in `os.environ`, the counted
    `GIT_CONFIG_KEY_<n>`/`GIT_CONFIG_VALUE_<n>` pairs, no terminal prompt, and an identity derived from `author`."""
    env = {key: os.environ[key] for key in GIT_PASSTHROUGH if key in os.environ}
    for n in range(int(os.environ.get("GIT_CONFIG_COUNT", "0"))):
        for key in (f"GIT_CONFIG_KEY_{n}", f"GIT_CONFIG_VALUE_{n}"):
            if key in os.environ:
                env[key] = os.environ[key]
    env["GIT_TERMINAL_PROMPT"] = "0"
    email = f"{author}@science.invalid"
    env.update(GIT_AUTHOR_NAME=author, GIT_AUTHOR_EMAIL=email, GIT_COMMITTER_NAME=author, GIT_COMMITTER_EMAIL=email)
    return env


def identity_remote(destination: Destination) -> str:
    """The git remote of a destination: its locator itself."""
    return destination.locator


def _in_namespace(name: str, corpus_id: str) -> bool:
    if corpus_id in _OBJECT_NAMESPACES.values():
        return False
    return name == f"{corpus_id}{_HEAD_SUFFIX}" or name.startswith(f"{corpus_id}/")


class GitTransport:
    """Each destination has a bare cache repository and a lock file beside it. Every operation holds the lock from
    fetch to its last read or push, so a publish and an inspection sharing the cache never interleave, across
    transport instances and processes. A publish writes objects with git's plumbing (no work tree, index of the
    user's, attributes, filters, hooks or signing), keeping every remote entry it does not name and refusing a
    named entry the remote holds as anything but a regular file."""
    fail_after_files: int | None = None  # test seam: raise GitTransportFault after writing this many objects, before commit
    fail_after_push: bool = False        # test seam: raise GitTransportFault after a successful push, before returning

    def __init__(self, cache: Path, *, author: str, remote_for: Callable[[Destination], str] = identity_remote,
                 env: Mapping[str, str] | None = None, git: str = "git", branch: str = "main",
                 protocols: tuple[str, ...] = ("https",)) -> None:
        self._cache = Path(cache).absolute()  # git -C would otherwise resolve a relative path twice
        self._remote_for = remote_for
        self._env = dict(production_git_env(author) if env is None else env)
        self._git = git
        self._branch = branch
        self._protocols = ":".join(protocols)

    def push(self, destination: Destination, files: Mapping[str, Path]) -> TransportAbandoned | None:
        with self._locked(destination) as repo:
            self._sync(destination, repo)
            for attempt in (1, 2):
                commit = self._stage(destination, repo, files)
                if commit is None:
                    return None
                pushed = self._run(repo, "push", "-q", "--no-verify", "origin", f"{commit}:refs/heads/{self._branch}",
                                   check=False)
                if pushed.returncode == 0:
                    if self.fail_after_push:
                        raise GitTransportFault(f"{destination.locator}: injected failure after push")
                    return None
                if attempt == 2:
                    raise GitTransportFault(f"{destination.locator}: push rejected twice: {self._message(pushed)}")
                self._sync(destination, repo)  # a concurrent commit does not touch these names: fetch and rebuild
        raise AssertionError("unreachable")

    def listing(self, destination: Destination, corpus_id: str) -> dict[str, str]:
        with self._locked(destination) as repo:
            commit = self._sync(destination, repo)
            if commit is None:
                return {}
            return {name: sha256(self._blob(repo, commit, name)).hexdigest()
                    for name in self._names(repo, commit, destination, corpus_id)}

    def fetch_corpus(self, destination: Destination, corpus_id: str, into: Path) -> tuple[Path, bytes]:
        with self._locked(destination) as repo:
            commit = self._sync(destination, repo)
            names = self._names(repo, commit, destination, corpus_id) if commit else []
            sibling = f"{corpus_id}{_HEAD_SUFFIX}"
            if commit is None or sibling not in names or len(names) == 1:
                raise GitTransportFault(f"{destination.locator}: corpus {corpus_id} is absent")
            return self._extract(repo, commit, destination, corpus_id, Path(into), names)

    def probe_corpus(self, destination: Destination, corpus_id: str, into: Path) -> tuple[str, tuple[Path, bytes] | None]:
        """Inspect one fetched commit. Only the entirely missing namespace establishes absence."""
        if re.fullmatch(r"[0-9a-f]{32}", corpus_id) is None:
            raise GitTransportFault(f"{destination.locator}: invalid corpus id {corpus_id!r}")
        with self._locked(destination) as repo:
            commit = self._sync(destination, repo)
            if commit is None:
                raise GitTransportFault(f"{destination.locator}: no fetched commit on {self._branch}")
            entries = self._entries(repo, commit)
            sibling = f"{corpus_id}{_HEAD_SUFFIX}"
            namespace = {name: entry for name, entry in entries.items()
                         if name == corpus_id or _in_namespace(name, corpus_id)}
            if not namespace:
                return commit, None
            names = []
            for name, (mode, kind, _) in namespace.items():
                if any(part in ("", ".", "..") for part in name.split("/")):
                    raise GitTransportFault(f"{destination.locator}: invalid corpus path {name!r}")
                if (name == corpus_id and kind == "tree") or (
                    name.startswith(f"{corpus_id}/") and kind == "tree"
                ):
                    continue
                if name == corpus_id or (mode, kind) != (_REGULAR, "blob"):
                    raise GitTransportFault(f"{destination.locator}: invalid mode {mode} at {name!r}")
                names.append(name)
            if sibling not in names or len(names) < 2:
                raise GitTransportFault(f"{destination.locator}: partial corpus {corpus_id} at {commit}")
            return commit, self._extract(repo, commit, destination, corpus_id, into, names)

    def _extract(self, repo: Path, commit: str, destination: Destination, corpus_id: str, into: Path,
                 names: list[str]) -> tuple[Path, bytes]:
        sibling = f"{corpus_id}{_HEAD_SUFFIX}"
        for name in names:
            if name != sibling:
                target = into / name
                if not target.resolve().is_relative_to(into.resolve()):
                    raise GitTransportFault(f"{destination.locator}: {name!r} escapes the destination")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(self._blob(repo, commit, name))
        return into / corpus_id, self._blob(repo, commit, sibling)

    def publish_object(self, destination: Destination, kind: str, data: bytes) -> PublishedObject:
        """Add one immutable object, or verify the bytes already reachable by its name."""
        digest = sha256(data).hexdigest()
        name = _object_name(kind, digest)
        if len(data) > EVIDENCE_LIMIT:
            raise GitTransportFault(f"{destination.locator}: {name} exceeds the {EVIDENCE_LIMIT}-byte limit")
        ref = f"refs/heads/{self._branch}"
        with self._locked(destination) as repo:
            for attempt in (1, 2):
                base = self._sync(destination, repo)
                entries = self._entries(repo, base) if base else {}
                self._check_entry(destination, entries, name)
                if name in entries:
                    assert base is not None
                    existing = self._object_data(repo, base, destination, name, digest)
                    if existing != data:
                        raise GitTransportFault(f"{destination.locator}: {name} disagrees with supplied bytes")
                    return PublishedObject(name, digest, base)
                oid = self._run(repo, "hash-object", "-w", "--stdin", input=data, text=False).stdout.decode().strip()
                commit = self._commit_objects(repo, base, [(name, oid)], f"publish {name}")
                pushed = self._run(repo, "push", "-q", "--no-verify", f"--force-with-lease={ref}:{base or ''}",
                                   "origin", f"{commit}:{ref}", check=False)
                if pushed.returncode == 0:
                    return PublishedObject(name, digest, commit)
                if attempt == 2:
                    raise GitTransportFault(f"{destination.locator}: push rejected twice: {self._message(pushed)}")
        raise AssertionError("unreachable")

    def fetch_object(self, destination: Destination, kind: str, sha256: str) -> FetchedObject:
        """Read and verify a side-artifact blob within one fetched commit."""
        name = _object_name(kind, sha256)
        with self._locked(destination) as repo:
            commit = self._sync(destination, repo)
            entries = self._entries(repo, commit) if commit else {}
            self._check_entry(destination, entries, name)
            if commit is None or name not in entries:
                raise GitTransportFault(f"{destination.locator}: side artifact {name} is absent")
            return FetchedObject(self._object_data(repo, commit, destination, name, sha256), commit)

    def _object_data(self, repo: Path, commit: str, destination: Destination, name: str, digest: str) -> bytes:
        size = int(self._run(repo, "cat-file", "-s", f"{commit}:{name}").stdout)
        if size > EVIDENCE_LIMIT:
            raise GitTransportFault(f"{destination.locator}: {name} exceeds the {EVIDENCE_LIMIT}-byte limit")
        data = self._blob(repo, commit, name)
        if sha256(data).hexdigest() != digest:
            raise GitTransportFault(f"{destination.locator}: {name} has a mismatched digest")
        return data

    # -- the cache -------------------------------------------------------------------------------------------

    @contextmanager
    def _locked(self, destination: Destination) -> Iterator[Path]:
        """The destination's bare cache repository, created if absent, under its exclusive lock."""
        if destination.type != "remote" or not destination.locator.startswith("https://"):
            raise GitTransportFault(f"{destination.locator}: expected a canonical https:// remote")
        key = sha256(destination.locator.encode()).hexdigest()[:16]
        self._cache.mkdir(parents=True, exist_ok=True)
        with open(self._cache / f"{key}.lock", "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            try:
                repo = self._cache / f"{key}.git"
                if not (repo / "HEAD").exists():
                    self._run(self._cache, "init", "-q", "--bare", "-b", self._branch, str(repo))
                yield repo
            finally:
                fcntl.flock(lock, fcntl.LOCK_UN)

    def _run(self, repo: Path, *args: str, check: bool = True, text: bool = True, input: str | bytes | None = None,
             env: Mapping[str, str] | None = None) -> subprocess.CompletedProcess:
        pins = [arg for setting in _PINNED for arg in ("-c", setting)]
        git_env = {**self._env, **(env or {}), "GIT_ALLOW_PROTOCOL": self._protocols}
        done = subprocess.run([self._git, *pins, "-C", str(repo), *args], env=git_env,
                              capture_output=True, text=text, input=input, check=False,
                              # a remote name need not be UTF-8: it survives the round trip through str unchanged
                              encoding="utf-8" if text else None, errors="surrogateescape" if text else None)
        if check and done.returncode != 0:
            raise GitTransportFault(f"git {args[0]} failed: {self._message(done)}")
        return done

    @staticmethod
    def _message(done: subprocess.CompletedProcess) -> str:
        err = done.stderr if isinstance(done.stderr, str) else done.stderr.decode(errors="replace")
        return err.strip()

    def _sync(self, destination: Destination, repo: Path) -> str | None:
        """Fetch the remote into the cache; the fetched branch's commit, or None when the remote has no branch."""
        remote = self._remote_for(destination)
        if self._run(repo, "remote", "get-url", "origin", check=False).returncode == 0:
            self._run(repo, "remote", "set-url", "origin", remote)
        else:
            self._run(repo, "remote", "add", "origin", remote)
        # --prune: a branch the remote no longer has must not survive as a stale remote-tracking ref
        fetched = self._run(repo, "fetch", "-q", "--prune", "--no-tags", "origin", check=False)
        if fetched.returncode != 0:
            raise GitTransportFault(f"{destination.locator}: unreachable: {self._message(fetched)}")
        return self._fetched(repo)

    def _stage(self, destination: Destination, repo: Path, files: Mapping[str, Path]) -> str | None:
        """The commit placing the named files' bytes over the fetched remote tree, or None when that tree already
        holds them all. A named entry the remote holds as anything but a regular file refuses."""
        for name in files:
            if any(part in ("", ".", "..") for part in name.split("/")):
                raise GitTransportFault(f"{destination.locator}: refused to stage {name!r}: not a plain relative path")
            parts = name.split("/")
            for depth in range(1, len(parts)):
                if "/".join(parts[:depth]) in files:
                    raise GitTransportFault(f"{destination.locator}: refused to stage {name!r}: "
                                            f"{'/'.join(parts[:depth])!r} is also named as a file")
        base = self._fetched(repo)
        entries = self._entries(repo, base) if base else {}
        for name in files:
            self._check_entry(destination, entries, name)
        objects = []
        for written, (name, source) in enumerate(files.items(), start=1):
            blob = self._run(repo, "hash-object", "-w", "--no-filters", "--", str(Path(source).resolve()))
            objects.append((name, blob.stdout.strip()))
            if written == self.fail_after_files:
                raise GitTransportFault("injected failure before commit")
        if all(entries.get(name) == (_REGULAR, "blob", oid) for name, oid in objects):
            return None
        corpus_id = next(iter(files)).split("/")[0].removesuffix(_HEAD_SUFFIX)
        return self._commit_objects(repo, base, objects, f"publish {corpus_id}")

    def _commit_objects(self, repo: Path, base: str | None, objects: list[tuple[str, str]], message: str) -> str:
        with tempfile.TemporaryDirectory(dir=repo) as scratch:
            index = {"GIT_INDEX_FILE": str(Path(scratch) / "index")}
            if base:
                self._run(repo, "read-tree", base, env=index)
            listed = "".join(f"{_REGULAR} {oid}\t{name}\0" for name, oid in objects)
            self._run(repo, "update-index", "-z", "--index-info", input=listed, env=index)
            tree = self._run(repo, "write-tree", env=index).stdout.strip()
        parents = ("-p", base) if base else ()
        return self._run(repo, "commit-tree", "--no-gpg-sign", tree, *parents, "-m", message).stdout.strip()

    def _fetched(self, repo: Path) -> str | None:
        """The commit of the cache's last fetch of the remote branch, or None when the remote had none."""
        probe = self._run(repo, "rev-parse", "--verify", "--quiet", f"refs/remotes/origin/{self._branch}^{{commit}}",
                          check=False)
        return probe.stdout.strip() if probe.returncode == 0 else None

    def _entries(self, repo: Path, commit: str) -> dict[str, tuple[str, str, str]]:
        """Every entry of a commit's tree, directories included: name to (mode, type, object id)."""
        listed = self._run(repo, "ls-tree", "-r", "-t", "-z", "--full-tree", commit).stdout
        entries = {}
        for line in filter(None, listed.split("\0")):
            meta, name = line.split("\t", 1)
            mode, kind, oid = meta.split()
            entries[name] = (mode, kind, oid)
        return entries

    @staticmethod
    def _check_entry(destination: Destination, entries: Mapping[str, tuple[str, str, str]], name: str) -> None:
        parts = name.split("/")
        for depth in range(1, len(parts)):
            parent = "/".join(parts[:depth])
            if parent in entries and entries[parent][1] != "tree":
                raise GitTransportFault(f"{destination.locator}: refused to stage {name!r}: the remote holds "
                                        f"{parent!r} as mode {entries[parent][0]}, not a directory")
        if name in entries and entries[name][0] != _REGULAR:
            raise GitTransportFault(f"{destination.locator}: refused to stage {name!r}: the remote holds it as mode "
                                    f"{entries[name][0]}, not a regular file")

    # -- remote reads --------------------------------------------------------------------------------------

    def _names(self, repo: Path, commit: str, destination: Destination, corpus_id: str) -> list[str]:
        """The names in the corpus namespace of the fetched commit; a name the remote could use to escape it refuses."""
        tree = self._run(repo, "ls-tree", "-r", "--name-only", "-z", commit)
        names = [name for name in tree.stdout.split("\0") if name and _in_namespace(name, corpus_id)]
        for name in names:
            if any(part in ("", ".", "..") for part in name.split("/")):
                raise GitTransportFault(f"{destination.locator}: hostile remote path {name!r}")
        return names

    def _blob(self, repo: Path, commit: str, name: str) -> bytes:
        return self._run(repo, "cat-file", "blob", f"{commit}:{name}", text=False).stdout
