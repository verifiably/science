import json
from pathlib import Path

import pytest

from beliefs import stored
from beliefs.tree import object_path
from helpers.world import build_belief_world, open_rig, write_config_for
from science.cli import main

STUDY = {"accno": "E-MTAB-6105", "type": "study", "attributes": []}
FILES = {
    "README.md": b"provider snapshot\n",
    "studies/E-MTAB-6105.json": json.dumps(STUDY).encode(),
    "v2026-12-03/geo/series.tsv": b"accession\ttitle\nGSE137545\tmyeloma\n",
}


@pytest.fixture
def held(certified_work, tmp_path, capsys):
    """A held tree dataset with nested members, and an export runner over the CLI."""
    with open_rig(build_belief_world(certified_work), ("dataset", "dataset-declare")) as (d, ctx):
        source = tmp_path / "snapshot"
        for name, content in FILES.items():
            (source / name).parent.mkdir(parents=True, exist_ok=True)
            (source / name).write_bytes(content)
        d.invoke("dataset", {"path": str(source), "title": "sealed snapshot", "tree": True})
        node = next(n for n in ctx.write_view().iter_stored() if n.kind == "dataset" and n.title == "sealed snapshot")
        (resource,) = stored.dataset_declaration(node).resources
        config = write_config_for(ctx.config)
        capsys.readouterr()

        def export(dataset, destination, *flags):
            status = main(["export-dataset", "--config", str(config), "--dataset", dataset,
                           "--to", str(destination), *flags])
            return status, capsys.readouterr()

        yield d, ctx, node.id, resource.digest, export


def _files(root: Path) -> dict[str, bytes]:
    return {p.relative_to(root).as_posix(): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def _refused(result, tmp_path, destination, reason):
    status, output = result
    assert status == 3, output
    refusal = json.loads(output.err)["refusal"]
    assert refusal["data"]["reason"] == reason, refusal
    assert not destination.exists()
    assert not list(tmp_path.glob(".science-export-*"))
    return refusal


def test_export_dataset_installs_the_verified_tree_for_a_catalog_lookup(held, tmp_path):
    _, _, dataset, tree, export = held
    destination = tmp_path / "snapshot-export"
    status, output = export(dataset, destination, "--pretty")
    assert status == 0, output.err
    assert dataset in output.out and tree in output.out and "members" in output.out
    assert _files(destination) == FILES
    # A catalog row names a source member and a selector of the form field=value.
    source_member, source_selector = "studies/E-MTAB-6105.json", "accno=E-MTAB-6105"
    field, value = source_selector.split("=", 1)
    assert json.loads((destination / source_member).read_text())[field] == value

    again = tmp_path / "again"
    assert export(dataset, again)[0] == 0
    assert _files(again) == FILES


def test_export_dataset_refuses_an_existing_destination(held, tmp_path):
    _, _, dataset, _, export = held
    destination = tmp_path / "occupied"
    destination.mkdir()
    (destination / "keep").write_bytes(b"mine")
    status, output = export(dataset, destination)
    assert status == 3, output
    assert json.loads(output.err)["refusal"]["data"]["reason"] == "destination-exists"
    assert _files(destination) == {"keep": b"mine"}
    assert not list(tmp_path.glob(".science-export-*"))


def test_export_dataset_refuses_a_dataset_without_one_held_tree(held, tmp_path):
    d, ctx, _, _, export = held
    single = tmp_path / "single.txt"
    single.write_bytes(b"one file\n")
    d.invoke("dataset", {"path": str(single), "title": "single file"})
    d.invoke("dataset-declare", {"title": "unheld tree", "resources": ["data=sha256-tree:" + "a" * 64]})
    by_title = {n.title: n.id for n in ctx.write_view().iter_stored() if n.kind == "dataset"}

    destination = tmp_path / "out"
    _refused(export(by_title["single file"], destination), tmp_path, destination, "not-a-tree")
    status, output = export(by_title["unheld tree"], destination)
    assert status == 3, output
    refusal = json.loads(output.err)["refusal"]
    assert refusal["code"] == "invalid-input" and "not held" in refusal["message"], refusal
    status, output = export("dataset:sha256:" + "b" * 64, destination)
    assert status == 3, output
    assert not destination.exists()


@pytest.mark.parametrize("defect, reason", [
    ("tree-missing", "tree-unreadable"),
    ("tree-tampered", "tree-digest-mismatch"),
    ("member-missing", "copy-failed"),
    ("member-tampered", "digest-mismatch"),
    ("member-resized", "size-mismatch"),
    ("member-symlink", "copy-failed"),
])
def test_export_dataset_refuses_damaged_holdings_without_a_destination(held, tmp_path, defect, reason):
    _, ctx, dataset, tree, export = held
    store = ctx.config.store_root
    member = FILES["studies/E-MTAB-6105.json"]
    from hashlib import sha256

    target = store / object_path(tree if defect.startswith("tree") else "sha256:" + sha256(member).hexdigest())
    original = target.read_bytes()
    target.unlink()
    if defect == "tree-tampered":
        target.write_bytes(original.replace(b"E-MTAB-6105", b"E-MTAB-6106"))
    elif defect == "member-tampered":
        target.write_bytes(member.replace(b"6105", b"6106"))
    elif defect == "member-resized":
        target.write_bytes(member + b"\n")
    elif defect == "member-symlink":
        decoy = tmp_path / "decoy.json"
        decoy.write_bytes(member)
        target.symlink_to(decoy)

    destination = tmp_path / defect
    refusal = _refused(export(dataset, destination), tmp_path, destination, reason)
    assert refusal["code"] == "read-unavailable"


def test_export_dataset_refuses_an_unreadable_holding_lookup(held, tmp_path, monkeypatch):
    from science.config import ReadContext

    _, _, dataset, _, export = held

    def unreadable(self, address):
        raise PermissionError("store unreadable")

    monkeypatch.setattr(ReadContext, "held_resources", unreadable)
    destination = tmp_path / "out"
    status, output = export(dataset, destination)
    assert status == 3, output
    refusal = json.loads(output.err)["refusal"]
    assert refusal["code"] == "read-unavailable" and "store unreadable" in refusal["message"], refusal
    assert not destination.exists()
