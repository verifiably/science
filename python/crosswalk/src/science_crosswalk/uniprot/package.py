"""The held UniProt packages: U (`uniprot/`) and the deletion lists D (`deletions/`), each with a manifest."""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

from science_crosswalk.canonical import dataset_address, digest_of
from science_crosswalk.errors import CrosswalkError
from science_crosswalk.hgnc_source import WrittenSource
from science_crosswalk.uniprot.accession_lists import check_list_header
from science_crosswalk.uniprot.release import RELEASE_RE, listed_file, release_and_date

__all__ = [
    "DELETION_ROLES",
    "DeletionSource",
    "UniprotEntry",
    "UniprotSource",
    "read_deletions",
    "read_uniprot",
    "write_uniprot_manifest",
]

SOURCE_SCHEMA = "science-crosswalk/uniprot-source/1"
AUTHORITY = "uniprot"
HUMAN = "taxon:9606"
GLOBAL = "global"
# Each package's roles, and for each role its format revision, compression and scope.
PACKAGES: dict[str, dict[str, tuple[str, str, str]]] = {
    "uniprot": {
        "idmapping": ("uniprot-idmapping-dat/1", "gzip", HUMAN),
        "metalink": ("metalink-xml/3.0", "none", GLOBAL),
        "reldate": ("uniprot-reldate-txt/1", "none", GLOBAL),
        "secondary": ("uniprot-sec-ac-txt/1", "none", GLOBAL),
    },
    "deletions": {
        "deleted-swissprot": ("uniprot-delac-txt/1", "none", GLOBAL),
        "deleted-trembl": ("uniprot-delac-txt/1", "gzip", GLOBAL),
    },
}
DELETION_ROLES = tuple(PACKAGES["deletions"])

_DIGEST_RE = re.compile(r"sha256:[0-9a-f]{64}")
_FILE_FIELDS = frozenset({"role", "path", "source", "release", "scope", "format", "compression", "bytes", "sha256",
                          "evidence"})
_EVIDENCE_FIELDS = frozenset({"path", "sha256"})
_BLOCK = 1 << 20


@dataclass(frozen=True)
class UniprotEntry:
    """One file to list in a UniProt package manifest: its role, where it sits in the package, the URI
    it was retrieved from and the held record of that retrieval."""

    role: str
    path: str
    source: str
    evidence: str


@dataclass(frozen=True)
class UniprotSource:
    """A verified U package: every listed byte matched its digest, and UniProt's own release statement
    and file listing agree with the manifest. The two data files are named, not read."""

    address: str
    resources: tuple[str, ...]
    manifest_sha256: str
    files: tuple[dict[str, Any], ...]
    release: str
    release_date: str
    idmapping: Path
    secondary: Path


@dataclass(frozen=True)
class DeletionSource:
    """A verified D package: every listed byte matched its digest. `lists` names each deletion list by
    its role; each list states its own release, which the scan checks."""

    address: str
    resources: tuple[str, ...]
    manifest_sha256: str
    files: tuple[dict[str, Any], ...]
    release: str
    lists: tuple[tuple[str, Path], ...]


@dataclass(frozen=True)
class _Package:
    address: str
    resources: tuple[str, ...]
    manifest_sha256: str
    files: tuple[dict[str, Any], ...]
    release: str
    paths: dict[str, Path]
    md5: dict[str, str]


def _manifest_path(package: str) -> str:
    return f"{package}/source.json"


def _relative(path: object, package: str, key: str) -> str:
    if not isinstance(path, str) or not path or "\0" in path:
        raise CrosswalkError("source-path", "a path must be a non-empty string without a NUL", table="source", key=key)
    pure = PurePosixPath(path)
    if pure.is_absolute() or ".." in pure.parts or pure.as_posix() != path or pure.parts[:1] != (package,):
        raise CrosswalkError("source-path", f"{path!r} is not a relative path under {package}/", table="source",
                             key=key)
    return path


def _measure(root: Path, relative: str) -> tuple[int, str, str]:
    """A file's byte count, sha256 digest and MD5, read in blocks so that its size never reaches memory."""
    sha256, md5, size = hashlib.sha256(), hashlib.md5(usedforsecurity=False), 0
    try:
        with (root / relative).open("rb") as file:
            while block := file.read(_BLOCK):
                sha256.update(block)
                md5.update(block)
                size += len(block)
    except OSError as error:
        raise CrosswalkError("unreadable", f"{relative}: {error.strerror}", table="source", key=relative) from error
    return size, "sha256:" + sha256.hexdigest(), md5.hexdigest()


def _read(root: Path, relative: str) -> bytes:
    try:
        return (root / relative).read_bytes()
    except OSError as error:
        raise CrosswalkError("unreadable", f"{relative}: {error.strerror}", table="source", key=relative) from error


def _check_release(release: object, key: str) -> str:
    if not isinstance(release, str) or RELEASE_RE.fullmatch(release) is None:
        raise CrosswalkError("source-release", f"{release!r} is not an exact UniProt release such as 2026_04",
                             table="source", key=key)
    return release


def write_uniprot_manifest(root: Path, package: str, release: str, entries: Sequence[UniprotEntry]) -> WrittenSource:
    """Write `<package>/source.json` for files already placed under `root`, from their actual bytes.

    `package` is `uniprot` (U: the human idmapping file, the secondary accession list, `reldate.txt`
    and the idmapping directory's `RELEASE.metalink`) or `deletions` (D: both deletion lists), and
    `release` the one UniProtKB release every file belongs to. The package is read back and verified
    before this returns the resource names to hold and the address they will have. The manifest
    never hashes itself.
    """
    if package not in PACKAGES:
        raise CrosswalkError("source-package", f"the package is one of {sorted(PACKAGES)}, not {package!r}",
                             table="source")
    _check_release(release, "release")
    files = []
    for entry in entries:
        if entry.role not in PACKAGES[package]:
            raise CrosswalkError("source-roles", f"unknown role {entry.role!r}", table="source", key=entry.path)
        revision, compression, scope = PACKAGES[package][entry.role]
        size, sha256, _ = _measure(root, _relative(entry.path, package, entry.role))
        evidence = _read(root, _relative(entry.evidence, package, entry.role))
        files.append({
            "role": entry.role,
            "path": entry.path,
            "source": entry.source,
            "release": release,
            "scope": scope,
            "format": revision,
            "compression": compression,
            "bytes": size,
            "sha256": sha256,
            "evidence": {"path": entry.evidence, "sha256": digest_of(evidence)},
        })
    manifest = {"schema": SOURCE_SCHEMA, "authority": AUTHORITY, "package": package,
                "files": sorted(files, key=lambda listed: listed["role"])}
    _checked_files(manifest, package)
    encoded = (json.dumps(manifest, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    (root / _manifest_path(package)).write_bytes(encoded)
    source = read_uniprot(root) if package == "uniprot" else read_deletions(root)
    return WrittenSource(source.resources, source.address)


def _checked_files(manifest: object, package: str) -> list[dict[str, Any]]:
    def refuse(code: str, detail: str, key: str | None = None) -> CrosswalkError:
        return CrosswalkError(code, detail, table="source", key=key)

    if not isinstance(manifest, dict) or manifest.get("schema") != SOURCE_SCHEMA:
        raise refuse("source-schema", f"the manifest schema must be {SOURCE_SCHEMA}")
    if manifest.get("authority") != AUTHORITY or manifest.get("package") != package:
        raise refuse("source-authority", f"the manifest must be the {package} package of {AUTHORITY}")
    files = manifest.get("files")
    if set(manifest) != {"schema", "authority", "package", "files"} or not isinstance(files, list):
        raise refuse("source-fields", "the manifest holds schema, authority, package and files")
    roles = PACKAGES[package]
    for position, entry in enumerate(files):
        key = f"files[{position}]"
        if not isinstance(entry, dict) or set(entry) != _FILE_FIELDS:
            raise refuse("source-fields", f"an entry holds exactly {sorted(_FILE_FIELDS)}", key)
        evidence = entry["evidence"]
        if not isinstance(evidence, dict) or set(evidence) != _EVIDENCE_FIELDS:
            raise refuse("source-fields", "evidence holds a path and its sha256", key)
        _relative(entry["path"], package, key)
        _relative(evidence["path"], package, key)
        _check_release(entry["release"], key)
        if not isinstance(entry["role"], str) or entry["role"] not in roles:
            raise refuse("source-roles", f"the role is one of {sorted(roles)}", key)
        if (entry["format"], entry["compression"], entry["scope"]) != roles[entry["role"]]:
            raise refuse("source-format", "the role, format revision, compression and scope do not agree", key)
        if not isinstance(entry["source"], str) or not entry["source"]:
            raise refuse("source-fields", "the original source URI is required", key)
        if type(entry["bytes"]) is not int:
            raise refuse("source-fields", "bytes must be an integer", key)
        for digest in (entry["sha256"], evidence["sha256"]):
            if not isinstance(digest, str) or _DIGEST_RE.fullmatch(digest) is None:
                raise refuse("source-fields", "a digest is sha256: and 64 hex digits", key)
    if sorted(entry["role"] for entry in files) != sorted(roles):
        raise refuse("source-roles", f"the manifest lists exactly one file per role {sorted(roles)}")
    if len({entry["release"] for entry in files}) != 1:
        raise refuse("source-release", "every file of a package belongs to one release")
    paths = [path for entry in files for path in (entry["path"], entry["evidence"]["path"])]
    if len(set(paths)) != len(paths) or _manifest_path(package) in paths:
        raise refuse("source-path", "listed paths must be distinct and cannot name the manifest")
    return files


def _read_package(root: Path, package: str) -> _Package:
    """Read one package staged under `root`: check each listed file and its evidence against the
    manifest and refuse any file under the package directory that the manifest does not list."""
    raw = _read(root, _manifest_path(package))
    try:
        manifest = json.loads(raw.decode("utf-8"))
        # An escaped lone surrogate reads as JSON but has no UTF-8 spelling, as a path or in a crosswalk manifest.
        json.dumps(manifest, ensure_ascii=False).encode("utf-8")
    except (ValueError, RecursionError) as error:
        raise CrosswalkError("source-schema", f"the manifest is not UTF-8 JSON: {error}", table="source") from error
    files = _checked_files(manifest, package)
    digests = [digest_of(raw)]
    listed = {_manifest_path(package)}
    paths: dict[str, Path] = {}
    md5: dict[str, str] = {}
    for entry in files:
        size, sha256, md5[entry["role"]] = _measure(root, entry["path"])
        if size != entry["bytes"] or sha256 != entry["sha256"]:
            raise CrosswalkError("source-digest", "the file does not match its listed bytes and digest",
                                 table="source", key=entry["path"])
        evidence = entry["evidence"]
        if digest_of(_read(root, evidence["path"])) != evidence["sha256"]:
            raise CrosswalkError("source-digest", "the evidence does not match its listed digest", table="source",
                                 key=evidence["path"])
        paths[entry["role"]] = root / entry["path"]
        digests += [entry["sha256"], evidence["sha256"]]
        listed |= {entry["path"], evidence["path"]}
    for path in sorted((root / package).rglob("*")):
        relative = path.relative_to(root).as_posix()
        if (path.is_symlink() or not path.is_dir()) and relative not in listed:
            raise CrosswalkError("unlisted-file", "the package holds a file its manifest does not list",
                                 table="source", key=relative)
    return _Package(dataset_address(digests), tuple(sorted(listed)), digest_of(raw), tuple(files),
                    files[0]["release"], paths, md5)


def read_uniprot(root: Path) -> UniprotSource:
    """Read the U package staged under `root` and check it against UniProt's own evidence.

    Beyond the digests, the held `reldate.txt` must name the manifest's release, and the held
    metalink must list the idmapping file under that release with the size and MD5 the file has.
    The secondary accession list states only a date, so its header must name that list and the date
    `reldate.txt` gives the release.
    """
    package = _read_package(root, "uniprot")
    release, date = release_and_date(package.paths["reldate"].read_bytes())
    name = package.paths["idmapping"].name
    listed = listed_file(package.paths["metalink"].read_bytes(), name)
    held = next(entry for entry in package.files if entry["role"] == "idmapping")
    if release != package.release or listed.release != package.release:
        raise CrosswalkError("release-evidence", f"the manifest says release {package.release}, reldate.txt "
                             f"{release} and the metalink {listed.release}", table="source")
    if (listed.size, listed.md5) != (held["bytes"], package.md5["idmapping"]):
        raise CrosswalkError("release-evidence", "the idmapping file is not the one the metalink lists: its size "
                             "or MD5 differs", table="source", key=held["path"])
    check_list_header(package.paths["secondary"], "secondary", compressed=False, expected=date)
    return UniprotSource(package.address, package.resources, package.manifest_sha256, package.files,
                         package.release, date, package.paths["idmapping"], package.paths["secondary"])


def read_deletions(root: Path) -> DeletionSource:
    """Read the D package staged under `root`, checking every listed byte against the manifest and
    each list's header against its role and the manifest's release. The records are checked by the
    scan that reads them."""
    package = _read_package(root, "deletions")
    for entry in package.files:
        check_list_header(package.paths[entry["role"]], entry["role"], compressed=entry["compression"] == "gzip",
                          expected=package.release)
    return DeletionSource(package.address, package.resources, package.manifest_sha256, package.files,
                          package.release, tuple((role, package.paths[role]) for role in DELETION_ROLES))
