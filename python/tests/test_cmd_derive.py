import json
import shutil
from hashlib import sha256
from pathlib import Path

import pytest

from beliefs import stored
from beliefs.audit import check_lineage_basis
from beliefs.runrecord import decode_run_closure
from helpers.world import build_belief_world, open_rig, write_config_for
from science.cli import main
from science.refusal import Refused


@pytest.fixture
def rig(certified_work, monkeypatch):
    from beliefs.confinement import host_prerequisites
    from beliefs.recipe import MINIMAL_POLICY

    cfg = build_belief_world(certified_work)
    with open_rig(cfg, ("dataset", "derive")) as (d, ctx):
        if host_prerequisites() is not None:
            import science.commands.derive as derive_module

            monkeypatch.setattr(derive_module, "POLICY", MINIMAL_POLICY)
            monkeypatch.setattr(derive_module, "host_prerequisites", lambda: None)
        yield d, ctx


def _minted_ref(text: str, prefix: str) -> str:
    return next(t for t in text.split() if t.startswith(prefix))


def test_export_run_delivers_complete_held_result_after_scratch_reclamation(
    rig, certified_work, tmp_path, capsys, monkeypatch,
):
    d, ctx = rig
    source = tmp_path / "source.txt"
    source.write_text("held input\n")
    raw_id = _minted_ref(d.invoke("dataset", {"path": str(source), "title": "input"}).text, "dataset:")

    png = (
        "89504e470d0a1a0a0000000d4948445200000001000000010804000000b51c0c02"
        "0000000b4944415478da6364f80f00010501012718e3660000000049454e44ae426082"
    )
    report = b"held input\n"
    code = certified_work / "export_workflow"
    code.mkdir()
    snakefile = (
        'rule report:\n'
        '    input: "inputs/source.txt"\n'
        '    output: "report.md", "plots/figure.png"\n'
        '    run:\n'
        '        from pathlib import Path\n'
        '        Path(output[0]).parent.mkdir(parents=True, exist_ok=True)\n'
        '        Path(output[0]).write_bytes(Path(input[0]).read_bytes())\n'
        '        Path(output[1]).parent.mkdir(parents=True, exist_ok=True)\n'
        f'        Path(output[1]).write_bytes(bytes.fromhex({png!r}))\n'
    )
    (code / "Snakefile").write_text(snakefile)
    args = {
        "dataset": raw_id, "code": str(code), "entrypoint": "export_workflow/Snakefile",
        "targets": ["report.md", "plots/figure.png"], "title": "derived report",
    }
    # A later run producing identical content under different names reuses the dataset.
    first = _minted_ref(d.invoke("derive", args).text, "run:")
    (code / "Snakefile").write_text(snakefile.replace("report.md", "later/report.md"))
    second = _minted_ref(
        d.invoke("derive", {**args, "targets": ["later/report.md", "plots/figure.png"]}).text, "run:",
    )
    assert first != second
    view = ctx.write_view()
    for ref in (first, second):
        closure = decode_run_closure(view.get(ref))
        shutil.rmtree(Path(closure.occurrence.receipt.execution.scratch_mapping))
    (dataset,) = [node.id for node in view.iter_stored() if node.title == "derived report"]
    config = write_config_for(ctx.config)
    capsys.readouterr()

    def export(flag, ref, destination):
        status = main(["export-run", "--config", str(config), flag, ref, "--to", str(destination)])
        return status, capsys.readouterr()

    for flag, ref, expected_run, report_path in (
        ("--run", second, second, "later/report.md"),
        ("--dataset", dataset, first, "report.md"),
    ):
        destination = tmp_path / flag.removeprefix("--")
        status, output = export(flag, ref, destination)
        assert status == 0, output.err
        assert expected_run in output.out
        assert {p.relative_to(destination).as_posix() for p in destination.rglob("*") if p.is_file()} == {
            report_path, "plots/figure.png",
        }
        assert (destination / report_path).read_bytes() == report
        assert (destination / "plots/figure.png").read_bytes() == bytes.fromhex(png)

    held = ctx.config.store_root / sha256(report).hexdigest() / "report.md"
    assert held.read_bytes() == report
    for defect in ("tampered", "missing", "symlink"):
        held.unlink()
        if defect == "tampered":
            held.write_bytes(b"changed")
        elif defect == "symlink":
            held.symlink_to(ctx.held_resources(raw_id)["source.txt"])
        destination = tmp_path / defect
        status, output = export("--dataset", dataset, destination)
        assert status == 3, output
        assert "refusal" in json.loads(output.err)
        assert not destination.exists()
        assert not list(tmp_path.glob(".science-export-*"))
        held.unlink(missing_ok=True)
        held.write_bytes(report)

    symlink = tmp_path / "symlink-parent"
    symlink.symlink_to(tmp_path / "run", target_is_directory=True)
    for destination in (tmp_path / "run", symlink / "escape", ctx.config.store_root / "invalid"):
        status, output = export("--run", second, destination)
        assert status == 3, output
    assert not (tmp_path / "run" / "escape").exists()
    assert not (ctx.config.store_root / "invalid").exists()

    # Simulate a competing mkdir immediately before the actual atomic install.
    from atoms.fs.syscalls import linux

    install = linux.renameat2
    occupied = tmp_path / "occupied"
    inodes = []

    def compete(src_fd, src, dst_fd, dst, flags):
        if dst == b"occupied":
            occupied.mkdir()
            inodes.append(occupied.stat().st_ino)
        return install(src_fd, src, dst_fd, dst, flags)

    monkeypatch.setattr(linux, "renameat2", compete)
    status, output = export("--run", second, occupied)
    assert status == 3, output
    assert occupied.stat().st_ino == inodes[0]
    assert not list(occupied.iterdir())
    assert not list(tmp_path.glob(".science-export-*"))

    # An ancestor moved during copying must not redirect the installation.
    from science import local_export

    parent = certified_work / "export-parent"
    parent.mkdir()
    moved = ctx.config.store_root / "moved-export-parent"
    copy_output = local_export._copy_target

    def copy_and_move(*args):
        copy_output(*args)
        if not moved.exists():
            parent.rename(moved)
            parent.mkdir()

    monkeypatch.setattr(local_export, "_copy_target", copy_and_move)
    status, output = export("--run", second, parent / "export")
    assert status == 3, output
    assert json.loads(output.err)["refusal"]["data"]["reason"] == "destination-parent-changed"
    assert not list(parent.iterdir())
    assert not list(moved.iterdir())

    # A parent move at the rename boundary leaves a complete but relocated result.
    monkeypatch.setattr(local_export, "_copy_target", copy_output)
    relocated = certified_work / "relocated-export"

    def move_on_install(src_fd, src, dst_fd, dst, flags):
        install(src_fd, src, dst_fd, dst, flags)
        if dst == b"unknown":
            parent.rename(relocated)

    monkeypatch.setattr(linux, "renameat2", move_on_install)
    status, output = export("--run", second, parent / "unknown")
    assert status == 3, output
    assert json.loads(output.err)["refusal"]["code"] == "outcome-unknown"
    assert (relocated / "unknown" / "later" / "report.md").read_bytes() == report
    assert (relocated / "unknown" / "plots" / "figure.png").read_bytes() == bytes.fromhex(png)
    assert not list(relocated.glob(".science-export-*"))


def test_derive_produces_multi_resource_package_and_mints_run_and_dataset(rig, certified_work, tmp_path):
    d, ctx = rig
    raw_dir = tmp_path / "raw_pkg"
    (raw_dir / "raw").mkdir(parents=True)
    (raw_dir / "raw" / "series_matrix.txt").write_bytes(b"probe_1\t4.2\n")
    (raw_dir / "raw" / "probe_map.tsv").write_bytes(b"probe_1\tPHF19\n")

    raw_out = d.invoke(
        "dataset",
        {"path": str(raw_dir), "title": "GSE24080 raw", "locator": "accession:GSE24080"},
    )
    raw_id = _minted_ref(raw_out.text, "dataset:")

    code = certified_work / "derive_pkg"
    (code / "workflow").mkdir(parents=True, exist_ok=True)
    (code / "workflow" / "Snakefile").write_text(
        'rule curate:\n'
        '    input: "inputs/raw/series_matrix.txt", "inputs/raw/probe_map.tsv"\n'
        '    output: "tables/expression.tsv", "tables/clinical.tsv", "datapackage.json"\n'
        '    run:\n'
        '        import pathlib\n'
        '        matrix = pathlib.Path(input[0]).read_text().strip()\n'
        '        probes = pathlib.Path(input[1]).read_text().strip()\n'
        '        cohort = config.get("cohort", "UNKNOWN")\n'
        '        pathlib.Path(output[0]).parent.mkdir(parents=True, exist_ok=True)\n'
        '        pathlib.Path(output[0]).write_text(f"gene\\tval\\n{probes}\\t{matrix}\\n")\n'
        '        pathlib.Path(output[1]).write_text(f"patient\\tcohort\\nP1\\t{cohort}\\n")\n'
        '        pathlib.Path(output[2]).write_text(\'{"name": "gse24080-curated"}\\n\')\n'
    )

    targets = ["tables/expression.tsv", "tables/clinical.tsv", "datapackage.json"]
    out = d.invoke(
        "derive",
        {
            "dataset": raw_id,
            "code": str(code),
            "entrypoint": "derive_pkg/workflow/Snakefile",
            "targets": targets,
            "title": "GSE24080 curated package",
            "parameters": ["cohort=UAMS"],
        },
    )
    assert "[run] run:" in out.text
    run_id = _minted_ref(out.text, "run:")

    view = ctx.write_view()
    assert view.holds(run_id)
    dataset_node = next(
        n for n in view.iter_stored() if n.kind == "dataset" and n.title == "GSE24080 curated package"
    )
    assert dataset_node.id.startswith("dataset:sha256:")
    assert ctx.is_held(dataset_node)
    resolved = ctx.held_resources(dataset_node.id)
    assert set(resolved) == set(targets)
    assert b"UAMS" in resolved["tables/clinical.tsv"].read_bytes()
    assert stored.lineage_basis(dataset_node) == {
        "tag": "single",
        "routes": [{"run": run_id, "ancestor": raw_id, "transforms": [raw_id]}],
    }


def test_derive_preserves_nested_member_path_for_single_resource_input(rig, certified_work, tmp_path):
    d, ctx = rig
    raw_dir = tmp_path / "single_nested"
    (raw_dir / "tables").mkdir(parents=True)
    raw_bytes = b"patient\tage\nP1\t62\n"
    (raw_dir / "tables" / "raw_clinical.tsv").write_bytes(raw_bytes)

    raw_out = d.invoke(
        "dataset",
        {"path": str(raw_dir), "title": "nested single", "locator": "accession:GSE24080"},
    )
    raw_id = _minted_ref(raw_out.text, "dataset:")

    code = certified_work / "derive_nested"
    (code / "workflow").mkdir(parents=True, exist_ok=True)
    (code / "workflow" / "Snakefile").write_text(
        'rule clean:\n'
        '    input: "inputs/tables/raw_clinical.tsv"\n'
        '    output: "tables/clinical.tsv"\n'
        '    run:\n'
        '        import pathlib\n'
        '        text = pathlib.Path(input[0]).read_text()\n'
        '        pathlib.Path(output[0]).parent.mkdir(parents=True, exist_ok=True)\n'
        '        pathlib.Path(output[0]).write_text(text + "P2\\t55\\n")\n'
    )

    out = d.invoke(
        "derive",
        {
            "dataset": raw_id,
            "code": str(code),
            "entrypoint": "derive_nested/workflow/Snakefile",
            "targets": ["tables/clinical.tsv"],
            "title": "cleaned single",
        },
    )
    run_id = _minted_ref(out.text, "run:")
    closure = decode_run_closure(ctx.write_view().get(run_id))
    (recipe_input,) = closure.recipe.inputs
    assert recipe_input.role == "transforms"
    assert recipe_input.dataset == raw_id
    assert recipe_input.content == "sha256:" + sha256(raw_bytes).hexdigest()


def test_derive_supports_reads_aux_datasets_and_r23_rebuild_passes_audit(rig, certified_work, tmp_path):
    d, ctx = rig
    raw_file = tmp_path / "raw_matrix.tsv"
    raw_file.write_bytes(b"gene\tval\nPHF19\t1\n")
    aux_file = tmp_path / "aux_panel.tsv"
    aux_file.write_bytes(b"gene\nPHF19\n")

    raw_id = _minted_ref(
        d.invoke("dataset", {"path": str(raw_file), "title": "raw matrix", "locator": "accession:GSE1"}).text,
        "dataset:",
    )
    aux_id = _minted_ref(
        d.invoke("dataset", {"path": str(aux_file), "title": "aux panel"}).text,
        "dataset:",
    )

    code = certified_work / "derive_aux"
    (code / "workflow").mkdir(parents=True, exist_ok=True)
    (code / "workflow" / "Snakefile").write_text(
        'rule filter_genes:\n'
        '    input: "inputs/raw_matrix.tsv", "inputs/aux_panel.tsv"\n'
        '    output: "tables/filtered.tsv"\n'
        '    run:\n'
        '        import pathlib\n'
        '        raw_text = pathlib.Path(input[0]).read_text()\n'
        '        aux_text = pathlib.Path(input[1]).read_text()\n'
        '        cohort = config.get("cohort", "")\n'
        '        pathlib.Path(output[0]).parent.mkdir(parents=True, exist_ok=True)\n'
        '        pathlib.Path(output[0]).write_text(raw_text + aux_text + cohort + "\\n")\n'
    )

    payload = {
        "dataset": raw_id,
        "reads": [aux_id],
        "code": str(code),
        "entrypoint": "derive_aux/workflow/Snakefile",
        "targets": ["tables/filtered.tsv"],
        "title": "filtered matrix",
        "parameters": ["cohort=UAMS"],
    }
    first_out = d.invoke("derive", payload)
    first_run_id = _minted_ref(first_out.text, "run:")

    second_out = d.invoke("derive", payload)
    second_run_id = _minted_ref(second_out.text, "run:")
    assert first_run_id != second_run_id

    view = ctx.write_view()
    assert view.holds(first_run_id)
    assert view.holds(second_run_id)
    (dataset_node,) = [n for n in view.iter_stored() if n.kind == "dataset" and n.title == "filtered matrix"]
    assert stored.lineage_basis(dataset_node) == {
        "tag": "single",
        "routes": [{"run": first_run_id, "ancestor": raw_id, "transforms": [raw_id]}],
    }
    result = check_lineage_basis(view, dataset_node)
    assert result.contradiction is None


def test_derive_refuses_duplicate_staged_paths_and_malformed_parameters_before_acting(
    rig, certified_work, tmp_path
):
    d, ctx = rig
    dir1 = tmp_path / "d1"
    dir2 = tmp_path / "d2"
    (dir1 / "shared").mkdir(parents=True)
    (dir2 / "shared").mkdir(parents=True)
    (dir1 / "shared" / "table.tsv").write_bytes(b"a\n")
    (dir2 / "shared" / "table.tsv").write_bytes(b"b\n")

    ds1 = _minted_ref(d.invoke("dataset", {"path": str(dir1), "title": "ds1"}).text, "dataset:")
    ds2 = _minted_ref(d.invoke("dataset", {"path": str(dir2), "title": "ds2"}).text, "dataset:")

    code = certified_work / "derive_refuse"
    (code / "workflow").mkdir(parents=True, exist_ok=True)
    (code / "workflow" / "Snakefile").write_text(
        'rule noop:\n'
        '    output: "out.tsv"\n'
        '    run:\n'
        '        import pathlib\n'
        '        pathlib.Path(output[0]).write_text("ok\\n")\n'
    )

    before_nodes = {n.id for n in ctx.write_view().iter_stored()}
    base_args = {
        "dataset": ds1,
        "code": str(code),
        "entrypoint": "derive_refuse/workflow/Snakefile",
        "targets": ["out.tsv"],
        "title": "should refuse",
    }

    # 1. Duplicate relative resource names across transforms and reads
    with pytest.raises(Refused) as caught:
        d.invoke("derive", {**base_args, "reads": [ds2]})
    assert caught.value.refusal.code == "invalid-input"

    # 2. Duplicate dataset ref across --dataset and --reads
    with pytest.raises(Refused) as caught:
        d.invoke("derive", {**base_args, "reads": [ds1]})
    assert caught.value.refusal.code == "invalid-input"

    # 3. Malformed --parameters (no_equals, =val, duplicate key, reserved key)
    for bad_params in (["no_equals"], ["=val"], ["k=1", "k=2"], ["seed_roots=x"]):
        with pytest.raises(Refused) as caught:
            d.invoke("derive", {**base_args, "parameters": bad_params})
        assert caught.value.refusal.code == "invalid-input"

    # 4. Invalid --targets
    for bad_targets in (["../escape.tsv"], ["out.tsv", "out.tsv"]):
        with pytest.raises(Refused) as caught:
            d.invoke("derive", {**base_args, "targets": bad_targets})
        assert caught.value.refusal.code == "invalid-input"

    # 5. Non-positive --cores
    for bad_cores in (0, -1):
        with pytest.raises(Refused) as caught:
            d.invoke("derive", {**base_args, "cores": bad_cores})
        assert caught.value.refusal.code == "invalid-input"
        assert "cores" in caught.value.refusal.message

    assert {n.id for n in ctx.write_view().iter_stored()} == before_nodes


def test_derive_propagates_kernel_refusal_after_execution_begins_without_contract_violation(
    rig, certified_work, tmp_path
):
    d, ctx = rig
    raw_file = tmp_path / "raw.tsv"
    raw_file.write_bytes(b"x\n")
    raw_id = _minted_ref(d.invoke("dataset", {"path": str(raw_file), "title": "raw"}).text, "dataset:")

    code = certified_work / "derive_fail"
    (code / "workflow").mkdir(parents=True, exist_ok=True)
    (code / "workflow" / "Snakefile").write_text(
        'rule fail_exec:\n'
        '    input: "inputs/raw.tsv"\n'
        '    output: "out.tsv"\n'
        '    run:\n'
        '        raise RuntimeError("job fails after execution begins")\n'
    )

    payload = {
        "dataset": raw_id,
        "code": str(code),
        "entrypoint": "derive_fail/workflow/Snakefile",
        "targets": ["out.tsv"],
        "title": "failing derive",
    }
    with pytest.raises(Refused) as caught:
        d.invoke("derive", payload, invocation_id="F" * 8)
    assert caught.value.refusal.code == "kernel-refused"
    assert caught.value.refusal.data["kind"] == "RunRefused"
    assert caught.value.refusal.data["reason"] == "execution-failed"

    view = ctx.write_view()
    assert not any(n.kind == "dataset" and n.title == "failing derive" for n in view.iter_stored())
    assert sum(1 for n in view.iter_stored() if n.kind == "act-report") >= 1


def test_derive_workflow_environment_forwarding_refusal_replay_and_mismatch(
    certified_work, tmp_path, monkeypatch
):
    import json
    import os
    import shutil
    import sys
    from pathlib import Path
    import science.commands.derive as derive_module
    from beliefs.recipe import CONFINED_POLICY
    from science.canonical import canonicalize, input_digest
    from science.loader import production_tree

    cfg = build_belief_world(certified_work)
    decl = next(d for d in production_tree() if d.name == "derive")
    raw_file = tmp_path / "raw.tsv"
    raw_file.write_bytes(b"x\n")

    with open_rig(cfg, ("dataset", "derive")) as (d, ctx):
        raw_id = _minted_ref(d.invoke("dataset", {"path": str(raw_file), "title": "raw"}).text, "dataset:")
        code = certified_work / "derive_env"
        (code / "workflow").mkdir(parents=True, exist_ok=True)
        (code / "workflow" / "Snakefile").write_text(
            'rule go:\n    input: "inputs/raw.tsv"\n    output: "out.tsv"\n'
            '    run:\n        import pathlib\n        pathlib.Path(output[0]).write_text("ok\\n")\n'
        )
        base = {
            "dataset": raw_id,
            "code": str(code),
            "entrypoint": "derive_env/workflow/Snakefile",
            "targets": ["out.tsv"],
            "title": "derived with env",
        }
        # Omission preserves canonical form without workflow_environment.
        assert "workflow_environment" not in canonicalize(decl, base)

        # Malformed, missing, and incomplete entries refuse invalid-input before kernel intent.
        key_a = "a" * 64
        key_b = "b" * 64
        inc_dir = cfg.operations_root / "workflow-environments" / key_b
        (inc_dir / "venv").mkdir(parents=True)
        before_acts = sum(1 for n in ctx.write_view().iter_stored() if n.kind == "act-report")
        for bad_key in ("../bad", key_a, key_b):
            with pytest.raises(Refused) as caught:
                d.invoke("derive", {**base, "workflow_environment": bad_key})
            assert caught.value.refusal.code == "invalid-input"
        assert sum(1 for n in ctx.write_view().iter_stored() if n.kind == "act-report") == before_acts

        # Prepare a ready entry and verify open_environment holds lock across execute_production_run.
        entry_dir = cfg.operations_root / "workflow-environments" / key_a
        base_py = Path(os.path.realpath(sys.executable))
        (entry_dir / "venv" / "bin").mkdir(parents=True)
        os.symlink(base_py, entry_dir / "venv" / "bin" / "python")
        (entry_dir / "venv" / "pyvenv.cfg").write_text(
            f"home = {base_py.parent}\ninclude-system-site-packages = false\n"
        )
        (entry_dir / "ready.json").write_text(
            json.dumps({
                "format_version": 1,
                "key": key_a,
                "base_executable": str(base_py),
                "base_prefix": os.path.realpath(sys.base_prefix),
            })
        )

        seen_venv: list[object] = []
        real_exec = derive_module.execute_production_run

        def spy_exec(*args, **kwargs):
            seen_venv.append(kwargs.get("workflow_venv"))
            # Use host environment inside spy to avoid needing full Snakemake venv in unit test.
            kwargs["workflow_venv"] = None
            return real_exec(*args, **kwargs)

        monkeypatch.setattr(derive_module, "execute_production_run", spy_exec)
        monkeypatch.setattr(derive_module, "POLICY", CONFINED_POLICY)
        if derive_module.host_prerequisites() is not None:
            from beliefs.recipe import MINIMAL_POLICY
            monkeypatch.setattr(derive_module, "POLICY", MINIMAL_POLICY)
            monkeypatch.setattr(derive_module, "host_prerequisites", lambda: None)

        first = d.invoke("derive", {**base, "workflow_environment": key_a}, invocation_id="E" * 8)
        assert seen_venv == [entry_dir / "venv"]

        # Removing the entry does NOT break completed invocation replay with identical key.
        shutil.rmtree(entry_dir)
        replay_out = d.invoke("derive", {**base, "workflow_environment": key_a}, invocation_id="E" * 8)
        assert replay_out.text == first.text
        assert len(seen_venv) == 1

        # Changed key or omitted key with same invocation_id yields input-mismatch.
        for changed in ({**base, "workflow_environment": key_b}, base):
            with pytest.raises(Refused) as caught:
                d.invoke("derive", changed, invocation_id="E" * 8)
            assert caught.value.refusal.code == "input-mismatch"
