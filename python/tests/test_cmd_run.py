from helpers.analysis import refreeze_spec
from helpers.analysis import spec_inputs
import pytest

from science.refusal import Refused
from helpers.world import (build_belief_world, fixture_bundle, hold_fixture_dataset, open_rig)


@pytest.fixture
def rig(certified_work, monkeypatch):
    import science.commands.run as run_module
    from beliefs.recipe import MINIMAL_POLICY
    from beliefs.confinement import host_prerequisites
    if host_prerequisites() is not None:
        monkeypatch.setattr(run_module, "POLICY", MINIMAL_POLICY)
        monkeypatch.setattr(run_module, "host_prerequisites", lambda: None)
    cfg = build_belief_world(certified_work)
    ref = hold_fixture_dataset(cfg, "data.txt", b"x\n", "expression")
    with open_rig(cfg, ("spec", "run")) as (d, ctx):
        spec_out = d.invoke("spec", spec_inputs(cfg, target="proposition:p1", dataset=ref))
        spec_ref = next(t for t in spec_out.text.split() if t.startswith("analysis-spec:"))
        yield d, ctx, spec_ref, ref


def test_run_mints_one_run_record(rig, certified_work):
    from beliefs.runrecord import decode_run_closure

    d, ctx, spec_ref, ref = rig
    code, entrypoint, targets = fixture_bundle(certified_work)
    out = d.invoke("run", {"spec": spec_ref, "dataset": ref, "code": str(code),
                           "entrypoint": entrypoint, "targets": list(targets)})
    assert "[run] run:" in out.text
    view = ctx.write_view()
    (node,) = [n for n in view.iter_stored() if n.kind == "run"]
    closure = decode_run_closure(node)
    for name, digest in closure.result.outputs:
        assert f"\noutput: {name} {digest}\n" in out.text


def test_run_refuses_without_bubblewrap_before_any_act(certified_work, monkeypatch):
    import science.commands.run as run_module
    monkeypatch.setattr(run_module, "host_prerequisites", lambda: "bubblewrap (bwrap) is not on PATH")
    cfg = build_belief_world(certified_work)
    with open_rig(cfg, ("run",)) as (d, ctx):
        with pytest.raises(Refused) as caught:
            d.invoke("run", {"spec": "analysis-spec:" + "0" * 64, "dataset": "dataset:x", "code": "/nowhere",
                             "entrypoint": "e", "targets": ["t"]})
        assert "bubblewrap" in caught.value.refusal.message
        view = ctx.write_view()
        assert not any(n.kind == "run" for n in view.iter_stored())


def test_run_refuses_a_missing_code_directory(rig):
    d, _, spec_ref, ref = rig
    with pytest.raises(Refused) as caught:
        d.invoke("run", {"spec": spec_ref, "dataset": ref, "code": "/does/not/exist",
                         "entrypoint": "analysis/workflow/Snakefile", "targets": ["outputs/outcome.txt"]})
    assert caught.value.refusal.code == "invalid-input"


def test_kernel_run_refusal_is_the_refusal_envelope(rig, certified_work):
    """A wrong entrypoint reaches the boundary, which refuses with its reason;
    the invocation closes with that envelope."""
    d, _, spec_ref, ref = rig
    code, _, targets = fixture_bundle(certified_work)
    with pytest.raises(Refused) as caught:
        d.invoke("run", {"spec": spec_ref, "dataset": ref, "code": str(code),
                         "entrypoint": "analysis/workflow/Missing", "targets": list(targets)})
    assert caught.value.refusal.code == "invalid-input"  # prepare() refuses before the boundary


def test_boundary_refusal_is_kernel_refused_and_closes_the_invocation(rig, certified_work):
    """A definition the entrypoint does not embody reaches the boundary, which
    refuses; the dispatcher's kernel path renders it and closes the ledger."""
    d, _, spec_ref, ref = rig
    code, entrypoint, targets = fixture_bundle(certified_work)
    (code / "workflow" / "Snakefile").write_text("rule nothing:\n    output: 'outputs/other.txt'\n    shell: 'touch {output}'\n")
    with pytest.raises(Refused) as caught:
        d.invoke("run", {"spec": spec_ref, "dataset": ref, "code": str(code),
                         "entrypoint": entrypoint, "targets": list(targets)}, invocation_id="K" * 8)
    assert caught.value.refusal.code == "kernel-refused"
    assert caught.value.refusal.data["kind"] == "RunRefused"
    with pytest.raises(Refused) as again:  # the refusal replays from the ledger
        d.invoke("run", {"spec": spec_ref, "dataset": ref, "code": str(code),
                         "entrypoint": entrypoint, "targets": list(targets)}, invocation_id="K" * 8)
    assert again.value.refusal.code == "kernel-refused"


def test_run_preparation_consumes_inherited_inputs(rig, certified_work):
    from dataclasses import replace
    from beliefs.root import init_store_root
    from helpers.world import FIXTURE_AUTHORITY
    from science.config import ReadContext
    from science.execution import prepare_assessment_run
    _, ctx, spec_ref, ref = rig
    inherited = ctx.config.store_root
    fresh = certified_work / "fresh"
    init_store_root(fresh, authority=FIXTURE_AUTHORITY)
    cfg = replace(ctx.config, store_root=fresh, read_store_roots=(inherited,))
    code, entrypoint, targets = fixture_bundle(certified_work)
    prepared = prepare_assessment_run(ReadContext.open(cfg), spec_ref, ref, str(code), entrypoint, targets)
    assert prepared["held_inputs"][ref]["data.txt"].is_relative_to(inherited)
    assert prepared["held_inputs"][ref]["data.txt"].read_bytes() == b"x\n"


def _forbid_engines(monkeypatch):
    from beliefs import boundary as boundary_module

    def _never_engine(*args, **kwargs):
        raise AssertionError("engine must not launch when staged input digest check refuses")

    monkeypatch.setattr(boundary_module, "run_engine", _never_engine)
    monkeypatch.setattr(boundary_module, "launch_confined", _never_engine)


def test_run_refuses_corrupted_store_bytes_before_execution_and_closes_invocation(rig, certified_work, monkeypatch):
    d, ctx, spec_ref, ref = rig
    code, entrypoint, targets = fixture_bundle(certified_work)
    ctx.held_path(ref).write_bytes(b"corrupted\n")
    _forbid_engines(monkeypatch)

    with pytest.raises(Refused) as caught:
        d.invoke("run", {"spec": spec_ref, "dataset": ref, "code": str(code),
                         "entrypoint": entrypoint, "targets": list(targets)}, invocation_id="C" * 8)
    assert caught.value.refusal.code == "kernel-refused"
    assert "does not match expected" in caught.value.refusal.data["reason"]
    view = ctx.write_view()
    assert not any(n.kind == "run" for n in view.iter_stored())
    assert sum(1 for n in view.iter_stored() if n.kind == "act-report") >= 1

    with pytest.raises(Refused) as again:
        d.invoke("run", {"spec": spec_ref, "dataset": ref, "code": str(code),
                         "entrypoint": entrypoint, "targets": list(targets)}, invocation_id="C" * 8)
    assert again.value.refusal == caught.value.refusal


def test_run_checks_staged_bytes_when_source_mutates_during_copy(rig, certified_work, monkeypatch):
    import shutil as _shutil
    from pathlib import Path
    from beliefs import boundary as boundary_module

    d, ctx, spec_ref, ref = rig
    code, entrypoint, targets = fixture_bundle(certified_work)
    held_source = ctx.held_path(ref)
    real_copy2 = _shutil.copy2

    def corrupt_during_copy(src, dst, *args, **kwargs):
        result = real_copy2(src, dst, *args, **kwargs)
        if Path(src) == held_source:
            Path(dst).write_bytes(b"corrupted-in-flight\n")
        return result

    monkeypatch.setattr(boundary_module.shutil, "copy2", corrupt_during_copy)
    _forbid_engines(monkeypatch)
    with pytest.raises(Refused) as caught:
        d.invoke("run", {"spec": spec_ref, "dataset": ref, "code": str(code),
                         "entrypoint": entrypoint, "targets": list(targets)})
    assert held_source.read_bytes() == b"x\n"
    assert caught.value.refusal.code == "kernel-refused"
    assert "does not match expected" in caught.value.refusal.data["reason"]


def test_run_refuses_mismatched_observes_or_staged_path_collision_before_any_act(rig, certified_work):
    from beliefs import stored
    from beliefs.root import open_corpus
    from beliefs.spec import SpecInput
    from helpers.world import FIXTURE_AUTHORITY

    d, ctx, spec_ref, ref = rig
    code, entrypoint, targets = fixture_bundle(certified_work)
    writer = open_corpus(ctx.config.write_root, authority=FIXTURE_AUTHORITY, profile=ctx.config.profile)
    existing_spec = stored.analysis_spec_value(ctx.write_view().get(spec_ref), profile=ctx.config.profile)
    act_reports_before = sum(1 for n in ctx.write_view().iter_stored() if n.kind == "act-report")

    other_ref = hold_fixture_dataset(ctx.config, "aux.txt", b"aux\n", "auxiliary")
    with pytest.raises(Refused) as caught_mismatch:
        d.invoke("run", {"spec": spec_ref, "dataset": other_ref, "code": str(code),
                         "entrypoint": entrypoint, "targets": list(targets)})
    assert caught_mismatch.value.refusal.code == "invalid-input"
    assert sum(1 for n in ctx.write_view().iter_stored() if n.kind == "act-report") == act_reports_before

    colliding_ref = hold_fixture_dataset(ctx.config, "data.txt", b"colliding\n", "colliding")
    colliding_spec = refreeze_spec(ctx.config, existing_spec, input_roles=(
                SpecInput(role="observes", dataset=ref, mode="observation"),
                SpecInput(role="reads", dataset=colliding_ref, mode="annotation"),
            ))
    colliding_spec_ref = writer.add(stored.analysis_spec_node(colliding_spec)).id

    with pytest.raises(Refused) as caught_col:
        d.invoke("run", {"spec": colliding_spec_ref, "dataset": ref, "code": str(code),
                         "entrypoint": entrypoint, "targets": list(targets)})
    assert caught_col.value.refusal.code == "invalid-input"
    assert "collision" in caught_col.value.refusal.message
    assert sum(1 for n in ctx.write_view().iter_stored() if n.kind == "act-report") == act_reports_before


def test_run_executes_spec_over_multi_resource_package(certified_work, tmp_path, monkeypatch):
    import science.commands.run as run_module
    from beliefs.confinement import host_prerequisites
    from beliefs.recipe import MINIMAL_POLICY

    if host_prerequisites() is not None:
        monkeypatch.setattr(run_module, "POLICY", MINIMAL_POLICY)
        monkeypatch.setattr(run_module, "host_prerequisites", lambda: None)

    cfg = build_belief_world(certified_work)
    pkg_dir = tmp_path / "pkg"
    (pkg_dir / "tables").mkdir(parents=True)
    (pkg_dir / "tables" / "expression.tsv").write_bytes(b"gene\tval\nPHF19\t4.2\n")
    (pkg_dir / "tables" / "clinical.tsv").write_bytes(b"patient\tage\nP1\t62\n")
    (pkg_dir / "datapackage.json").write_bytes(b'{"name": "gse24080"}\n')

    code = certified_work / "pkg_analysis"
    (code / "workflow").mkdir(parents=True, exist_ok=True)
    (code / "workflow" / "Snakefile").write_text(
        'rule analyze:\n'
        '    input: "inputs/tables/expression.tsv", "inputs/tables/clinical.tsv"\n'
        '    output: "outputs/stats.tsv", "outputs/outcome.txt"\n'
        '    run:\n'
        '        import pathlib\n'
        '        expr = pathlib.Path(input[0]).read_text()\n'
        '        clin = pathlib.Path(input[1]).read_text()\n'
        '        assert "PHF19" in expr and "P1" in clin\n'
        '        pathlib.Path(output[0]).parent.mkdir(parents=True, exist_ok=True)\n'
        '        pathlib.Path(output[0]).write_text("n\\t1\\n")\n'
        '        pathlib.Path(output[1]).write_text("supported\\n")\n'
    )

    with open_rig(cfg, ("dataset", "spec", "run", "assess", "verify")) as (d, ctx):
        ds_out = d.invoke(
            "dataset",
            {"path": str(pkg_dir), "title": "GSE24080 package", "locator": "accession:GSE24080"},
        )
        ds_ref = next(t for t in ds_out.text.split() if t.startswith("dataset:"))
        spec_out = d.invoke("spec", spec_inputs(cfg, target="proposition:p1", dataset=ds_ref))
        spec_ref = next(t for t in spec_out.text.split() if t.startswith("analysis-spec:"))

        run_out = d.invoke(
            "run",
            {
                "spec": spec_ref,
                "dataset": ds_ref,
                "code": str(code),
                "entrypoint": "pkg_analysis/workflow/Snakefile",
                "targets": ["outputs/stats.tsv", "outputs/outcome.txt"],
            },
        )
        assert "[run] run:" in run_out.text
        run_ref = next(t for t in run_out.text.split() if t.startswith("run:"))

        assess_out = d.invoke("assess", {"run": run_ref})
        assessment_ref = next(t for t in assess_out.text.split() if t.startswith("assessment:"))

        verify_out = d.invoke(
            "verify",
            {
                "assessment": assessment_ref,
                "code": str(code),
                "entrypoint": "pkg_analysis/workflow/Snakefile",
            },
        )
        assert "[verification] verification:" in verify_out.text


def test_run_preserves_nested_member_path_for_single_resource_package(certified_work, tmp_path, monkeypatch):
    from hashlib import sha256
    import science.commands.run as run_module
    from beliefs.confinement import host_prerequisites
    from beliefs.recipe import MINIMAL_POLICY
    from beliefs.runrecord import decode_run_closure

    if host_prerequisites() is not None:
        monkeypatch.setattr(run_module, "POLICY", MINIMAL_POLICY)
        monkeypatch.setattr(run_module, "host_prerequisites", lambda: None)

    cfg = build_belief_world(certified_work)
    pkg_dir = tmp_path / "single_pkg"
    (pkg_dir / "tables").mkdir(parents=True)
    clin_bytes = b"patient\tage\nP1\t62\n"
    (pkg_dir / "tables" / "clinical.tsv").write_bytes(clin_bytes)

    code = certified_work / "single_nested_analysis"
    (code / "workflow").mkdir(parents=True, exist_ok=True)
    (code / "workflow" / "Snakefile").write_text(
        'rule analyze:\n'
        '    input: "inputs/tables/clinical.tsv"\n'
        '    output: "outputs/stats.tsv", "outputs/outcome.txt"\n'
        '    run:\n'
        '        import pathlib\n'
        '        clin = pathlib.Path(input[0]).read_text()\n'
        '        assert "P1" in clin\n'
        '        pathlib.Path(output[0]).parent.mkdir(parents=True, exist_ok=True)\n'
        '        pathlib.Path(output[0]).write_text("n\\t1\\n")\n'
        '        pathlib.Path(output[1]).write_text("supported\\n")\n'
    )

    with open_rig(cfg, ("dataset", "spec", "run")) as (d, ctx):
        ds_out = d.invoke(
            "dataset",
            {"path": str(pkg_dir), "title": "nested single", "locator": "accession:GSE24080"},
        )
        ds_ref = next(t for t in ds_out.text.split() if t.startswith("dataset:"))
        spec_out = d.invoke("spec", spec_inputs(cfg, target="proposition:p1", dataset=ds_ref))
        spec_ref = next(t for t in spec_out.text.split() if t.startswith("analysis-spec:"))

        run_out = d.invoke(
            "run",
            {
                "spec": spec_ref,
                "dataset": ds_ref,
                "code": str(code),
                "entrypoint": "single_nested_analysis/workflow/Snakefile",
                "targets": ["outputs/stats.tsv", "outputs/outcome.txt"],
            },
        )
        run_ref = next(t for t in run_out.text.split() if t.startswith("run:"))
        closure = decode_run_closure(ctx.write_view().get(run_ref))
        (recipe_input,) = closure.recipe.inputs
        assert recipe_input.dataset == ds_ref
        assert recipe_input.content == "sha256:" + sha256(clin_bytes).hexdigest()


def test_run_stages_reads_roles_on_multi_role_spec(certified_work, monkeypatch):
    import science.commands.run as run_module
    from beliefs import stored
    from beliefs.confinement import host_prerequisites
    from beliefs.recipe import MINIMAL_POLICY
    from helpers.world import OBSERVED

    if host_prerequisites() is not None:
        monkeypatch.setattr(run_module, "POLICY", MINIMAL_POLICY)
        monkeypatch.setattr(run_module, "host_prerequisites", lambda: None)

    cfg = build_belief_world(certified_work)
    obs_ref = hold_fixture_dataset(cfg, "obs.tsv", b"gene\tval\nPHF19\t1\n", "observed", **OBSERVED)
    aux_ref = hold_fixture_dataset(cfg, "aux.tsv", b"gene\nPHF19\n", "aux")

    code = certified_work / "multi_role_analysis"
    (code / "workflow").mkdir(parents=True, exist_ok=True)
    (code / "workflow" / "Snakefile").write_text(
        'rule analyze_both:\n'
        '    input: "inputs/obs.tsv", "inputs/aux.tsv"\n'
        '    output: "outputs/stats.tsv", "outputs/outcome.txt"\n'
        '    run:\n'
        '        import pathlib\n'
        '        obs_text = pathlib.Path(input[0]).read_text()\n'
        '        aux_text = pathlib.Path(input[1]).read_text()\n'
        '        assert "PHF19" in obs_text and "PHF19" in aux_text\n'
        '        pathlib.Path(output[0]).parent.mkdir(parents=True, exist_ok=True)\n'
        '        pathlib.Path(output[0]).write_text("n\\t1\\n")\n'
        '        pathlib.Path(output[1]).write_text("supported\\n")\n'
    )

    with open_rig(cfg, ("spec", "run", "assess", "verify")) as (d, ctx):
        spec_out = d.invoke("spec", spec_inputs(cfg, target="proposition:p1", dataset=obs_ref,
                                                reads=[f"{aux_ref}=annotation"]))
        spec_ref = next(t for t in spec_out.text.split() if t.startswith("analysis-spec:"))
        roles = stored.analysis_spec_value(ctx.write_view().get(spec_ref), profile=cfg.profile).input_roles
        assert [(r.role, r.mode) for r in roles] == [("observes", "observation"), ("reads", "annotation")]

        run_out = d.invoke(
            "run",
            {
                "spec": spec_ref,
                "dataset": obs_ref,
                "code": str(code),
                "entrypoint": "multi_role_analysis/workflow/Snakefile",
                "targets": ["outputs/stats.tsv", "outputs/outcome.txt"],
            },
        )
        run_ref = next(t for t in run_out.text.split() if t.startswith("run:"))
        assess_out = d.invoke("assess", {"run": run_ref})
        assessment_ref = next(t for t in assess_out.text.split() if t.startswith("assessment:"))
        verify_out = d.invoke(
            "verify",
            {
                "assessment": assessment_ref,
                "code": str(code),
                "entrypoint": "multi_role_analysis/workflow/Snakefile",
            },
        )
        assert "[verification] verification:" in verify_out.text


def test_run_workflow_environment_forwarding_refusal_replay_and_mismatch(rig, certified_work, monkeypatch):
    import json
    import os
    import shutil
    import sys
    from pathlib import Path
    import science.commands.run as run_module
    from science.canonical import canonicalize
    from science.loader import production_tree

    d, ctx, spec_ref, ref = rig
    decl = next(dd for dd in production_tree() if dd.name == "run")
    code, entrypoint, targets = fixture_bundle(certified_work)
    base = {
        "spec": spec_ref,
        "dataset": ref,
        "code": str(code),
        "entrypoint": entrypoint,
        "targets": list(targets),
    }
    assert "workflow_environment" not in canonicalize(decl, base)

    key_a = "1" * 64
    key_b = "2" * 64
    before_acts = sum(1 for n in ctx.write_view().iter_stored() if n.kind == "act-report")
    for bad in ("/abs/path", key_a):
        with pytest.raises(Refused) as caught:
            d.invoke("run", {**base, "workflow_environment": bad})
        assert caught.value.refusal.code == "invalid-input"
    assert sum(1 for n in ctx.write_view().iter_stored() if n.kind == "act-report") == before_acts

    entry_dir = ctx.config.operations_root / "workflow-environments" / key_a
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
    real_exec = run_module.execute_assessment_run

    def spy_exec(*args, **kwargs):
        seen_venv.append(kwargs.get("workflow_venv"))
        kwargs["workflow_venv"] = None
        return real_exec(*args, **kwargs)

    monkeypatch.setattr(run_module, "execute_assessment_run", spy_exec)
    first = d.invoke("run", {**base, "workflow_environment": key_a}, invocation_id="R" * 8)
    assert seen_venv == [entry_dir / "venv"]

    shutil.rmtree(entry_dir)
    again = d.invoke("run", {**base, "workflow_environment": key_a}, invocation_id="R" * 8)
    assert again.text == first.text

    for changed in ({**base, "workflow_environment": key_b}, base):
        with pytest.raises(Refused) as caught:
            d.invoke("run", changed, invocation_id="R" * 8)
        assert caught.value.refusal.code == "input-mismatch"


@pytest.mark.parametrize("bad_cores", [0, -1])
def test_run_refuses_non_positive_cores_before_any_act(rig, certified_work, monkeypatch, bad_cores):
    import science.commands.run as run_module

    d, ctx, spec_ref, ref = rig
    code, entrypoint, targets = fixture_bundle(certified_work)
    before_nodes = {n.id for n in ctx.write_view().iter_stored()}

    def _forbid_exec(*args, **kwargs):
        raise AssertionError("execute_assessment_run must not run for invalid cores")

    monkeypatch.setattr(run_module, "execute_assessment_run", _forbid_exec)
    with pytest.raises(Refused) as caught:
        d.invoke("run", {
            "spec": spec_ref,
            "dataset": ref,
            "code": str(code),
            "entrypoint": entrypoint,
            "targets": list(targets),
            "cores": bad_cores,
        })
    assert caught.value.refusal.code == "invalid-input"
    assert "cores" in caught.value.refusal.message
    assert {n.id for n in ctx.write_view().iter_stored()} == before_nodes



