"""Durable content-addressed evidence held outside the sharing ledger."""
from __future__ import annotations

import errno
import os
import re
import stat
import tempfile
from dataclasses import dataclass
from hashlib import sha256 as hash_bytes
from pathlib import Path
from typing import BinaryIO

__all__ = [
    "EVIDENCE_LIMIT", "EvidenceCorrupt", "EvidenceMissing", "EvidenceStore",
    "EvidenceTooLarge", "StoredObject",
]

EVIDENCE_LIMIT = 4_194_304
_DIGEST = re.compile(r"[0-9a-f]{64}")


class EvidenceTooLarge(ValueError):
    """Intake exceeded the evidence byte limit."""


class EvidenceMissing(FileNotFoundError):
    """A ledger reference names an object absent from the evidence store."""


class EvidenceCorrupt(ValueError):
    """An object disagrees with its ledger reference or is not a regular file."""


@dataclass(frozen=True)
class StoredObject:
    sha256: str
    size: int


def _fsync_directory(path: Path) -> None:
    fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def _check_metadata(info: os.stat_result, digest: str, size: int) -> None:
    if not stat.S_ISREG(info.st_mode):
        raise EvidenceCorrupt(f"{digest}: evidence is not a regular file")
    if info.st_size != size:
        raise EvidenceCorrupt(f"{digest}: expected {size} bytes, found {info.st_size}")


class EvidenceStore:
    """Install exact bytes before recording their reference in the ledger."""

    def __init__(self, operations_root: Path) -> None:
        self._root = Path(operations_root).resolve()
        self._directory = self._root / "sharing-evidence" / "sha256"

    def install(self, data: bytes) -> StoredObject:
        digest = hash_bytes(data).hexdigest()
        if len(data) > EVIDENCE_LIMIT:
            raise EvidenceTooLarge(f"{digest}: evidence exceeds {EVIDENCE_LIMIT} bytes")
        self._directory.mkdir(parents=True, exist_ok=True)
        target = self._directory / digest
        fd, temporary = tempfile.mkstemp(dir=self._directory, prefix=".install-")
        try:
            with os.fdopen(fd, "wb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            try:
                os.link(temporary, target)
            except FileExistsError:
                self.read(digest, len(data))
        finally:
            os.unlink(temporary)
        for directory in (self._directory, self._directory.parent, self._root):
            _fsync_directory(directory)
        # An installer with the same permissions could have created entries in
        # writable ancestors. The first non-writable ancestor is provisioned
        # outside the installer's write authority and may be search-only.
        for directory in self._root.parents:
            if not os.access(directory, os.W_OK, effective_ids=True):
                break
            _fsync_directory(directory)
        return StoredObject(digest, len(data))

    def install_stream(self, stream: BinaryIO) -> StoredObject:
        data = bytearray()
        while len(data) <= EVIDENCE_LIMIT:
            chunk = stream.read(min(65_536, EVIDENCE_LIMIT + 1 - len(data)))
            if chunk == b"":
                return self.install(bytes(data))
            data.extend(chunk)
        prefix_digest = hash_bytes(data).hexdigest()
        raise EvidenceTooLarge(f"prefix sha256 {prefix_digest}: evidence exceeds {EVIDENCE_LIMIT} bytes")

    def _path(self, digest: str, size: int) -> Path:
        if not _DIGEST.fullmatch(digest):
            raise EvidenceCorrupt(f"{digest!r}: invalid digest")
        if type(size) is not int or not 0 <= size <= EVIDENCE_LIMIT:
            raise EvidenceCorrupt(f"{digest}: invalid size {size!r}")
        return self._directory / digest

    def stat(self, sha256: str, size: int) -> None:
        path = self._path(sha256, size)
        try:
            info = path.lstat()
        except FileNotFoundError as error:
            raise EvidenceMissing(f"{sha256}: missing evidence") from error
        _check_metadata(info, sha256, size)

    def read(self, sha256: str, size: int) -> bytes:
        path = self._path(sha256, size)
        try:
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
        except FileNotFoundError as error:
            raise EvidenceMissing(f"{sha256}: missing evidence") from error
        except OSError as error:
            if error.errno == errno.ELOOP:
                raise EvidenceCorrupt(f"{sha256}: evidence is a symbolic link") from error
            raise
        try:
            _check_metadata(os.fstat(fd), sha256, size)
            with os.fdopen(fd, "rb", closefd=False) as stream:
                data = stream.read(size + 1)
        finally:
            os.close(fd)
        if len(data) != size or hash_bytes(data).hexdigest() != sha256:
            raise EvidenceCorrupt(f"{sha256}: evidence size or digest changed")
        return data
