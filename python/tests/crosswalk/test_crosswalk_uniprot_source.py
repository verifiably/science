"""The held UniProt packages U and D: manifests, digests and UniProt's own release evidence."""
from __future__ import annotations

import json

import pytest

from science_crosswalk import (
    CrosswalkError, UniprotEntry, dataset_address, read_deletions, read_uniprot, write_uniprot_manifest,
)
from science_crosswalk.canonical import digest_of

import synthetic_proteins
from corruption import unlocated
from synthetic_proteins import DATE, IDMAPPING_NAME, RELEASE


def test_the_uniprot_package_reads_back_with_its_release_and_its_address(make_uniprot):
    package = make_uniprot()
    source = read_uniprot(package.root)
    assert (source.release, source.release_date) == (RELEASE, DATE)
    assert source.address == package.address
    assert source.resources == package.resources == tuple(sorted([
        "uniprot/source.json", f"uniprot/{IDMAPPING_NAME}", "uniprot/RELEASE.metalink", "uniprot/reldate.txt",
        "uniprot/sec_ac.txt", *(f"uniprot/evidence/{name}.retrieval.json" for name in (
            IDMAPPING_NAME, "RELEASE.metalink", "reldate.txt", "sec_ac.txt"))]))
    # The address is the one Science gives the held resources: every file, the manifest included.
    assert source.address == dataset_address(digest_of((package.root / name).read_bytes()) for name in source.resources)
    assert source.manifest_sha256 == digest_of((package.root / "uniprot/source.json").read_bytes())
    assert (source.idmapping, source.secondary) == (package.root / f"uniprot/{IDMAPPING_NAME}",
                                                    package.root / "uniprot/sec_ac.txt")


def test_each_file_entry_states_its_role_release_scope_format_and_original_bytes(make_uniprot):
    package = make_uniprot()
    manifest = json.loads((package.root / "uniprot/source.json").read_text(encoding="utf-8"))
    assert (manifest["schema"], manifest["authority"], manifest["package"]) == (
        "science-crosswalk/uniprot-source/1", "uniprot", "uniprot")
    by_role = {entry["role"]: entry for entry in manifest["files"]}
    assert sorted(by_role) == ["idmapping", "metalink", "reldate", "secondary"]
    held = (package.root / f"uniprot/{IDMAPPING_NAME}").read_bytes()
    assert by_role["idmapping"] == {
        "role": "idmapping", "path": f"uniprot/{IDMAPPING_NAME}", "source": f"https://example.invalid/{IDMAPPING_NAME}",
        "release": RELEASE, "scope": "taxon:9606", "format": "uniprot-idmapping-dat/1", "compression": "gzip",
        "bytes": len(held), "sha256": digest_of(held),
        "evidence": {"path": f"uniprot/evidence/{IDMAPPING_NAME}.retrieval.json", "sha256": digest_of(
            (package.root / f"uniprot/evidence/{IDMAPPING_NAME}.retrieval.json").read_bytes())},
    }
    assert {entry["scope"] for role, entry in by_role.items() if role != "idmapping"} == {"global"}
    assert {entry["release"] for entry in manifest["files"]} == {RELEASE}


def test_the_deletion_package_names_both_lists_by_role(make_deletions):
    package = make_deletions()
    source = read_deletions(package.root)
    assert (source.release, source.address) == (RELEASE, package.address)
    assert source.lists == (("deleted-swissprot", package.root / "deletions/delac_sp.txt"),
                            ("deleted-trembl", package.root / "deletions/delac_tr.txt.gz"))
    compression = {entry["role"]: entry["compression"] for entry in source.files}
    assert compression == {"deleted-swissprot": "none", "deleted-trembl": "gzip"}


@pytest.mark.parametrize(("arguments", "table"), [
    ({"reldate_bytes": synthetic_proteins.reldate_bytes("2026_03")}, "source"),
    ({"reldate_bytes": synthetic_proteins.reldate_bytes() + b"UniProtKB/TrEMBL Release 2026_03 of 01-Oct-2026\n"},
     "reldate"),
    ({"reldate_bytes": b"no release is named here\n"}, "reldate"),
    ({"metalink_bytes": synthetic_proteins.metalink_bytes(synthetic_proteins.idmapping_bytes(), release="2026_03")},
     "source"),
    ({"metalink_bytes": synthetic_proteins.metalink_bytes(b"other bytes")}, "source"),
    ({"metalink_bytes": synthetic_proteins.metalink_bytes(synthetic_proteins.idmapping_bytes(), name="OTHER.gz")},
     "metalink"),
    ({"metalink_bytes": b'<!DOCTYPE metalink [<!ENTITY a "b">]>' + synthetic_proteins.metalink_bytes(
        synthetic_proteins.idmapping_bytes())}, "metalink"),
    ({"metalink_bytes": b"<metalink"}, "metalink"),
    ({"metalink_bytes": synthetic_proteins.metalink_bytes(synthetic_proteins.idmapping_bytes()).replace(
        b"<version>2026_04</version>", b"")}, "metalink"),
], ids=["reldate names another release", "reldate names two releases", "reldate names none",
        "the metalink is of another release", "the metalink lists other bytes", "the metalink omits the file",
        "the metalink declares an entity", "the metalink is not XML", "the metalink names no release"])
def test_a_package_whose_release_evidence_disagrees_is_refused(make_uniprot, arguments, table):
    with pytest.raises(CrosswalkError) as caught:
        make_uniprot(**arguments)
    assert (caught.value.code, caught.value.table) == ("release-evidence", table)


def test_a_manifest_release_must_be_an_exact_release(make_uniprot):
    with pytest.raises(CrosswalkError) as caught:
        make_uniprot(release="current")
    assert caught.value.code == "source-release"


def test_a_changed_file_or_evidence_is_refused(make_uniprot, make_deletions):
    package = make_uniprot()
    path = package.root / "uniprot/sec_ac.txt"
    path.write_bytes(path.read_bytes() + b"Q9ZZZ4                        P69905\n")
    with pytest.raises(CrosswalkError) as caught:
        read_uniprot(package.root)
    assert (caught.value.code, caught.value.key) == ("source-digest", "uniprot/sec_ac.txt")
    deletions = make_deletions()
    evidence = deletions.root / "deletions/evidence/delac_sp.txt.retrieval.json"
    evidence.write_bytes(b"{}\n")
    with pytest.raises(CrosswalkError) as caught:
        read_deletions(deletions.root)
    assert (caught.value.code, caught.value.key) == ("source-digest", "deletions/evidence/delac_sp.txt.retrieval.json")


@pytest.mark.parametrize("stray", ["uniprot/extra.txt", "uniprot/evidence/note.json", "uniprot/deep/er/file"])
def test_a_file_the_manifest_does_not_list_is_refused(make_uniprot, stray):
    package = make_uniprot()
    (package.root / stray).parent.mkdir(parents=True, exist_ok=True)
    (package.root / stray).write_text("x\n", encoding="utf-8")
    with pytest.raises(CrosswalkError) as caught:
        read_uniprot(package.root)
    assert (caught.value.code, caught.value.key) == ("unlisted-file", stray)


def test_a_missing_file_or_manifest_is_refused(make_uniprot, make_deletions):
    package = make_uniprot()
    (package.root / "uniprot/reldate.txt").unlink()
    with pytest.raises(CrosswalkError) as caught:
        read_uniprot(package.root)
    assert (caught.value.code, caught.value.key) == ("unreadable", "uniprot/reldate.txt")
    deletions = make_deletions()
    (deletions.root / "deletions/source.json").unlink()
    with pytest.raises(CrosswalkError) as caught:
        read_deletions(deletions.root)
    assert caught.value.code == "unreadable"


def test_a_package_is_never_read_as_the_other(make_uniprot, make_deletions):
    with pytest.raises(CrosswalkError):
        read_deletions(make_uniprot().root)
    with pytest.raises(CrosswalkError):
        read_uniprot(make_deletions().root)


@pytest.mark.parametrize(("package", "release", "change", "code"), [
    ("proteins", RELEASE, lambda entries: entries, "source-package"),
    ("uniprot", "2026-04", lambda entries: entries, "source-release"),
    ("uniprot", RELEASE, lambda entries: entries[:3], "source-roles"),
    ("uniprot", RELEASE, lambda entries: [*entries, entries[0]], "source-roles"),
    ("uniprot", RELEASE, lambda entries: [UniprotEntry("deleted-swissprot", *_rest(entries[0])), *entries[1:]],
     "source-roles"),
    ("uniprot", RELEASE, lambda entries: [UniprotEntry("idmapping", "../outside.gz", "u", entries[0].evidence),
                                          *entries[1:]], "source-path"),
    ("uniprot", RELEASE, lambda entries: [UniprotEntry("idmapping", entries[0].path, "", entries[0].evidence),
                                          *entries[1:]], "source-fields"),
])
def test_a_manifest_that_misstates_the_package_is_not_written(make_uniprot, tmp_path, package, release, change, code):
    held = make_uniprot()
    (held.root / "uniprot/source.json").unlink()
    entries = [UniprotEntry(role, f"uniprot/{name}", f"https://example.invalid/{name}",
                            f"uniprot/evidence/{name}.retrieval.json")
               for role, name in (("idmapping", IDMAPPING_NAME), ("metalink", "RELEASE.metalink"),
                                  ("reldate", "reldate.txt"), ("secondary", "sec_ac.txt"))]
    with pytest.raises(CrosswalkError) as caught:
        write_uniprot_manifest(held.root, package, release, change(entries))
    assert caught.value.code == code
    assert not (held.root / "uniprot/source.json").exists()


def _rest(entry):
    return entry.path, entry.source, entry.evidence


@pytest.mark.parametrize("package", ["uniprot", "deletions"])
def test_every_one_place_corruption_of_a_manifest_is_refused_by_name(make_uniprot, make_deletions, package):
    held = make_uniprot() if package == "uniprot" else make_deletions()
    path = held.root / package / "source.json"
    document = json.loads(path.read_text(encoding="utf-8"))

    def read(changed):
        path.write_text(json.dumps(changed), encoding="utf-8")
        return read_uniprot(held.root) if package == "uniprot" else read_deletions(held.root)

    bare, refused = unlocated(document, read)
    assert bare == []
    assert refused > 300


# --- what each manifest and metalink check refuses by its own code ---------------------------------

def _metalink(old: bytes, new: bytes) -> bytes:
    held = synthetic_proteins.metalink_bytes(synthetic_proteins.idmapping_bytes())
    assert held.count(old) == 1
    return held.replace(old, new)


_SIZE = b"<size>%d</size>" % len(synthetic_proteins.idmapping_bytes())
_MD5 = synthetic_proteins.metalink_bytes(synthetic_proteins.idmapping_bytes()).split(b'<hash type="md5">')[2][:32]


@pytest.mark.parametrize("metalink", [
    _metalink(_SIZE, b"<size>12x</size>"),
    _metalink(_SIZE, b""),
    _metalink(b'<hash type="md5">' + _MD5 + b"</hash>", b""),
    _metalink(b'<hash type="md5">' + _MD5 + b"</hash>", b'<hash type="md5">' + _MD5 + b'</hash><hash type="md5">' + _MD5 + b"</hash>"),
    _metalink(_MD5, _MD5.upper() if _MD5.upper() != _MD5 else b"G" * 32),
], ids=["the size is not a number", "no size", "no MD5", "two MD5 values", "the MD5 is not lower-case hex"])
def test_a_metalink_entry_without_one_size_and_one_md5_is_refused(make_uniprot, metalink):
    with pytest.raises(CrosswalkError) as caught:
        make_uniprot(metalink_bytes=metalink)
    assert (caught.value.code, caught.value.table) == ("release-evidence", "metalink")


@pytest.mark.parametrize(("change", "code"), [
    (lambda manifest: manifest.update(schema="science-crosswalk/uniprot-source/2"), "source-schema"),
    (lambda manifest: manifest.update(authority="hgnc"), "source-authority"),
    (lambda manifest: manifest.update(package="deletions"), "source-authority"),
    (lambda manifest: manifest["files"][0].update(format="uniprot-idmapping-dat/2"), "source-format"),
    (lambda manifest: manifest["files"][0].update(compression="none"), "source-format"),
    (lambda manifest: manifest["files"][0].update(scope="global"), "source-format"),
    (lambda manifest: manifest["files"][0].update(bytes=float(manifest["files"][0]["bytes"])), "source-fields"),
    (lambda manifest: manifest["files"][0].update(sha256=manifest["files"][0]["sha256"].upper()), "source-fields"),
    (lambda manifest: manifest["files"][0]["evidence"].update(
        sha256=manifest["files"][0]["evidence"]["sha256"] + "\n"), "source-fields"),
    (lambda manifest: manifest["files"][1].update(release="2026_03"), "source-release"),
    (lambda manifest: manifest["files"][1]["evidence"].update(manifest["files"][0]["evidence"]), "source-path"),
    (lambda manifest: manifest["files"][1]["evidence"].update(path="uniprot/source.json"), "source-path"),
], ids=["another schema", "another authority", "the other package", "another format revision", "another compression",
        "another scope", "bytes as a decimal", "a digest in another case", "a digest with a line end",
        "one file of another release", "one evidence file listed twice", "the manifest listed as evidence"])
def test_a_manifest_that_misstates_itself_or_a_file_is_refused_by_its_own_code(make_uniprot, change, code):
    package = make_uniprot()
    path = package.root / "uniprot/source.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    change(manifest)
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(CrosswalkError) as caught:
        read_uniprot(package.root)
    assert (caught.value.code, caught.value.table) == (code, "source")


# --- what the lists state of themselves, checked at admission ------------------------------------

@pytest.mark.parametrize(("arguments", "code"), [
    ({"secondary_bytes": synthetic_proteins.secondary_bytes(date="01-Oct-2026")}, "release-mismatch"),
    ({"secondary_bytes": synthetic_proteins.deleted_bytes("delac_sp.txt", synthetic_proteins.DELETED_SWISSPROT)},
     "malformed-list"),
    ({"secondary_bytes": synthetic_proteins.secondary_bytes(name="delac_sp.txt")}, "malformed-list"),
    ({"secondary_bytes": b"not a list\n"}, "malformed-list"),
    ({"secondary_bytes": b""}, "malformed-list"),
], ids=["another date", "a deletion list", "another list's name", "no header", "empty"])
def test_a_uniprot_package_is_not_admitted_with_a_secondary_list_that_is_not_its_release_s(make_uniprot, arguments, code):
    with pytest.raises(CrosswalkError) as caught:
        make_uniprot(**arguments)
    assert (caught.value.code, caught.value.table) == (code, "secondary")


def _deleted(name, accessions, **changes):
    return synthetic_proteins.deleted_bytes(name, accessions, **changes)


@pytest.mark.parametrize(("arguments", "code", "table"), [
    ({"release": "2026_05", "swissprot_bytes": _deleted("delac_sp.txt", synthetic_proteins.DELETED_SWISSPROT)},
     "release-mismatch", "deleted-swissprot"),
    ({"trembl_bytes": _deleted("DELAC_TR.TXT", synthetic_proteins.DELETED_TREMBL, release="2026_03", footer=False,
                               compressed=True)}, "release-mismatch", "deleted-trembl"),
    ({"swissprot_bytes": _deleted("DELAC_TR.TXT", synthetic_proteins.DELETED_SWISSPROT)}, "malformed-list",
     "deleted-swissprot"),
    ({"swissprot_bytes": synthetic_proteins.secondary_bytes()}, "malformed-list", "deleted-swissprot"),
    ({"swissprot_bytes": b"not a list\n"}, "malformed-list", "deleted-swissprot"),
    ({"trembl_bytes": _deleted("DELAC_TR.TXT", synthetic_proteins.DELETED_TREMBL, footer=False)}, "malformed-list",
     "deleted-trembl"),
    ({"trembl_bytes": b""}, "malformed-list", "deleted-trembl"),
], ids=["the manifest names another release", "the TrEMBL list is of another release", "the other list's name",
        "the secondary list", "no header", "a list that is not compressed", "an empty compressed list"])
def test_a_deletion_package_is_not_admitted_with_a_list_that_is_not_its_release_s(make_deletions, arguments, code,
                                                                                  table):
    with pytest.raises(CrosswalkError) as caught:
        make_deletions(**arguments)
    assert (caught.value.code, caught.value.table) == (code, table)


def test_a_held_package_whose_list_changed_with_its_manifest_is_refused_when_read(make_deletions):
    # The digests agree, so only the list's own header shows it is not the release the manifest names.
    package = make_deletions()
    path = package.root / "deletions/source.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    for entry in manifest["files"]:
        entry["release"] = "2026_05"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(CrosswalkError) as caught:
        read_deletions(package.root)
    assert (caught.value.code, caught.value.table) == ("release-mismatch", "deleted-swissprot")
