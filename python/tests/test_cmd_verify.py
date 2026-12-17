from helpers.analysis import refreeze_spec
from helpers.analysis import spec_inputs
import pytest

from science.refusal import Refused
from helpers.snapshot import snapshot
from helpers.world import (OBSERVED, build_belief_world, build_verify_rig_world, fixture_bundle, hold_fixture_dataset, mint_fixture_run, open_rig)


@pytest.fixture
def rig(certified_worker_work, monkeypatch):
    import science.commands.run as run_module
    from beliefs.confinement import host_prerequisites
    from beliefs.recipe import MINIMAL_POLICY
    snap = snapshot(certified_worker_work, "verify-rig", build_verify_rig_world)
    snap.restore()
    if host_prerequisites() is not None:
        monkeypatch.setattr(run_module, "POLICY", MINIMAL_POLICY)
    cfg, assessment_ref, bundle = snap.value
    with open_rig(cfg, ("spec", "assess", "verify")) as (d, ctx):
        yield d, ctx, assessment_ref, bundle


def test_verify_mints_a_verification_naming_the_assessment_and_both_runs(rig):
    d, ctx, assessment_ref, (code, entrypoint, _) = rig
    out = d.invoke("verify", {"assessment": assessment_ref, "code": str(code), "entrypoint": entrypoint})
    assert "[verification] verification:" in out.text
    view = ctx.write_view()
    node = next(n for n in view.iter_stored() if n.kind == "verification")
    facet = node.facets["verification"]
    assert facet["verdict"] == "passed"
    assert f"\nscope: {facet['scope']}\n" in out.text
    assert "\nverdict: passed\n" in out.text
    assert "\noutput: outputs/outcome.txt sha256:" in out.text
    assert facet["derivation"]["original"] != facet["derivation"]["replayed"]
    assert sum(1 for n in view.iter_stored() if n.kind == "run") == 2
    assert any(r.target == assessment_ref for r in node.relations)


def test_verify_refuses_an_unknown_assessment(rig):
    d, _, _, (code, entrypoint, _) = rig
    with pytest.raises(Refused) as caught:
        d.invoke("verify", {"assessment": "assessment:0000000000000000", "code": str(code), "entrypoint": entrypoint})
    assert caught.value.refusal.code == "invalid-input"


def test_a_recipe_changed_between_run_and_replay_is_refused(rig, certified_work):
    """The bundle's outcome file is rewritten between run and replay: a changed
    bundle changes the recipe identity, so the boundary refuses the replay as a
    different recipe, never a silently different result."""
    d, ctx, assessment_ref, (code, entrypoint, _) = rig
    (code / "workflow" / "Snakefile").write_text((code / "workflow" / "Snakefile").read_text().replace("supported", "refuted"))
    with pytest.raises(Refused) as caught:
        d.invoke("verify", {"assessment": assessment_ref, "code": str(code), "entrypoint": entrypoint})
    # A changed bundle changes the recipe identity: the boundary refuses the
    # replay as a different recipe, never a silently different result.
    assert caught.value.refusal.code == "kernel-refused"
    assert caught.value.refusal.data["kind"] == "RunRefused"


def test_a_disagreeing_replay_under_one_recipe_yields_failed_and_still_mints(certified_work):
    """One recipe whose stats.tsv differs on every execution: the replay
    disagrees, the equivalence rule answers failed, and the verification is a
    record either way."""
    cfg = build_belief_world(certified_work)
    ref = hold_fixture_dataset(cfg, "data.txt", b"x\n", "expression", **OBSERVED)
    bundle = fixture_bundle(certified_work, "supported", varying=True)
    with open_rig(cfg, ("spec", "assess", "verify")) as (d, ctx):
        spec_ref = next(t for t in d.invoke("spec", spec_inputs(cfg, target="proposition:p1", dataset=ref)).text.split()
                        if t.startswith("analysis-spec:"))
        run_ref = mint_fixture_run(cfg, spec_ref, ref, bundle)
        assessment_ref = next(t for t in d.invoke("assess", {"run": run_ref}).text.split() if t.startswith("assessment:"))
        code, entrypoint, _ = bundle
        out = d.invoke("verify", {"assessment": assessment_ref, "code": str(code), "entrypoint": entrypoint})
        assert "[verification] verification:" in out.text
        view = ctx.write_view()
        (node,) = [n for n in view.iter_stored() if n.kind == "verification"]
        assert node.facets["verification"]["verdict"] == "failed"
        assert sum(1 for n in view.iter_stored() if n.kind == "run") == 2


def test_verify_refuses_before_the_replay_when_the_equivalence_implementation_changed(rig, monkeypatch):
    """The original run bound the equivalence rule to one implementation; if the
    rule now resolves to another, build_verification would raise RuleUnbound
    after the replay act. The handler refuses before it."""
    import science.commands.verify as verify_module
    from beliefs.replay import EquivalenceImplementation
    from beliefs.rules import CONTENT_IDENTITY_RULE, REFERENCE_RULES
    d, ctx, assessment_ref, (code, entrypoint, _) = rig
    current = REFERENCE_RULES[CONTENT_IDENTITY_RULE]
    swapped = dict(REFERENCE_RULES)
    swapped[CONTENT_IDENTITY_RULE] = EquivalenceImplementation("impl-eq-other", current.evaluate, current.fixtures)
    monkeypatch.setattr(verify_module, "REFERENCE_RULES", swapped)
    with pytest.raises(Refused) as first:
        d.invoke("verify", {"assessment": assessment_ref, "code": str(code), "entrypoint": entrypoint},
                 invocation_id="V" * 8)
    with pytest.raises(Refused) as again:
        d.invoke("verify", {"assessment": assessment_ref, "code": str(code), "entrypoint": entrypoint},
                 invocation_id="V" * 8)
    assert first.value.refusal.code == "invalid-input"
    assert "impl-eq-other" in first.value.refusal.message
    assert again.value.refusal == first.value.refusal
    view = ctx.write_view()
    assert sum(1 for n in view.iter_stored() if n.kind == "run") == 1  # no replay was minted


def test_verify_preparation_consumes_inherited_inputs(rig, monkeypatch):
    from dataclasses import replace
    from beliefs.root import init_store_root
    from helpers.world import FIXTURE_AUTHORITY
    from science.config import ReadContext
    import science.commands.verify as verify_module
    _, ctx, assessment_ref, (code, entrypoint, _) = rig
    inherited = ctx.config.store_root
    fresh = inherited.with_name("fresh")
    init_store_root(fresh, authority=FIXTURE_AUTHORITY)
    cfg = replace(ctx.config, store_root=fresh, read_store_roots=(inherited,))
    real_prepare = verify_module.prepare_assessment_run
    class Prepared(Exception):
        pass
    def stop_after_prepare(*args, **kwargs):
        prepared = real_prepare(*args, **kwargs)
        assert prepared["held_inputs"]
        assert all(
            path.is_relative_to(inherited)
            for mapping in prepared["held_inputs"].values()
            for path in mapping.values()
        )
        raise Prepared
    monkeypatch.setattr(verify_module, "prepare_assessment_run", stop_after_prepare)
    with pytest.raises(Prepared):
        verify_module.handle(ReadContext.open(cfg), None, assessment=assessment_ref,
                             code=str(code), entrypoint=entrypoint)


def _forbid_engines(monkeypatch):
    from beliefs import boundary as boundary_module

    def _never_engine(*args, **kwargs):
        raise AssertionError("engine must not launch when staged input digest check refuses")

    monkeypatch.setattr(boundary_module, "run_engine", _never_engine)
    monkeypatch.setattr(boundary_module, "launch_confined", _never_engine)


def test_verify_refuses_corrupted_store_bytes_before_execution_and_closes_invocation(rig, monkeypatch):
    from beliefs import stored

    d, ctx, assessment_ref, (code, entrypoint, _) = rig
    assessment = stored.assessment_value(ctx.write_view().get(assessment_ref), profile=ctx.config.profile)
    spec_ref = stored.typed_ref("analysis-spec", assessment.spec)
    (role,) = stored.analysis_spec_value(ctx.write_view().get(spec_ref), profile=ctx.config.profile).input_roles
    ctx.held_path(role.dataset).write_bytes(b"corrupted-after-run\n")
    _forbid_engines(monkeypatch)

    with pytest.raises(Refused) as caught:
        d.invoke("verify", {"assessment": assessment_ref, "code": str(code), "entrypoint": entrypoint},
                 invocation_id="D" * 8)
    assert caught.value.refusal.code == "kernel-refused"
    assert "does not match expected" in caught.value.refusal.data["reason"]
    view = ctx.write_view()
    assert sum(1 for n in view.iter_stored() if n.kind == "run") == 1
    assert not any(n.kind == "verification" for n in view.iter_stored())

    with pytest.raises(Refused) as again:
        d.invoke("verify", {"assessment": assessment_ref, "code": str(code), "entrypoint": entrypoint},
                 invocation_id="D" * 8)
    assert again.value.refusal == caught.value.refusal


def test_verify_refuses_when_run_closure_recorded_corrupted_digest_and_holding_is_restored(
    certified_work, monkeypatch
):
    from science.config import ReadContext

    cfg = build_belief_world(certified_work)
    ref = hold_fixture_dataset(cfg, "data.txt", b"declared\n", "expression", **OBSERVED)
    bundle = fixture_bundle(certified_work, "supported")
    held_file = ReadContext.open(cfg).held_path(ref)

    with open_rig(cfg, ("spec", "assess", "verify")) as (d, ctx):
        spec_ref = next(
            t for t in d.invoke("spec", spec_inputs(cfg, target="proposition:p1", dataset=ref)).text.split()
            if t.startswith("analysis-spec:")
        )
        held_file.write_bytes(b"corrupted\n")
        run_ref = mint_fixture_run(cfg, spec_ref, ref, bundle, expected_inputs=None)
        assessment_ref = next(
            t for t in d.invoke("assess", {"run": run_ref}).text.split()
            if t.startswith("assessment:")
        )
        held_file.write_bytes(b"declared\n")

        _forbid_engines(monkeypatch)
        code, entrypoint, _ = bundle
        with pytest.raises(Refused) as caught:
            d.invoke("verify", {"assessment": assessment_ref, "code": str(code), "entrypoint": entrypoint})
        assert caught.value.refusal.code == "kernel-refused"
        assert "does not match recipe input" in caught.value.refusal.data["reason"]
        view = ctx.write_view()
        assert sum(1 for n in view.iter_stored() if n.kind == "run") == 1
        assert not any(n.kind == "verification" for n in view.iter_stored())


def test_verify_refuses_colliding_multi_input_spec_cleanly_as_invalid_input(rig):
    from beliefs import stored
    from beliefs.root import open_corpus
    from beliefs.spec import SpecInput
    from helpers.world import FIXTURE_AUTHORITY

    d, ctx, assessment_ref, (code, entrypoint, _) = rig
    view = ctx.write_view()
    existing_assessment = stored.assessment_value(view.get(assessment_ref), profile=ctx.config.profile)
    existing_spec = stored.analysis_spec_value(
        view.get(stored.typed_ref("analysis-spec", existing_assessment.spec)),
        profile=ctx.config.profile,
    )
    other_ref = hold_fixture_dataset(ctx.config, "data.txt", b"colliding\n", "colliding")
    two_role_spec = refreeze_spec(ctx.config, existing_spec, input_roles=(
                existing_spec.input_roles[0],
                SpecInput(role="reads", dataset=other_ref, mode="annotation"),
            ))
    writer = open_corpus(ctx.config.write_root, authority=FIXTURE_AUTHORITY, profile=ctx.config.profile)
    writer.add(stored.analysis_spec_node(two_role_spec))
    synthetic = stored.assessment_node(
        "multiinput000001",
        title="synthetic multi-input assessment",
        spec=two_role_spec.identity,
        run=stored.typed_ref("run", existing_assessment.run),
        proposition=existing_assessment.proposition,
        outcome=existing_assessment.outcome,
        interpretation_rule=existing_assessment.interpretation_rule,
        target=two_role_spec.assessed_target,
    )
    from beliefs.errors import EligibilityUnmet
    from nodes.core.corpus import Corpus
    # The native authoring gate correctly rejects this spec/run mismatch.
    # Raw audit evidence still exercises verify's pre-execution collision guard.
    with pytest.raises(EligibilityUnmet, match="standing-route-mismatch"):
        writer.add(synthetic)
    Corpus(ctx.config.write_root).add(synthetic)
    synthetic_assessment = synthetic.id

    with pytest.raises(Refused) as caught:
        d.invoke("verify", {"assessment": synthetic_assessment, "code": str(code), "entrypoint": entrypoint})
    assert caught.value.refusal.code == "invalid-input"
    assert "collision" in caught.value.refusal.message


def test_verify_run_replays_production_run_and_mints_verification(certified_work, tmp_path):
    from beliefs import stored

    cfg = build_belief_world(certified_work)
    with open_rig(cfg, ("dataset", "derive", "verify")) as (d, ctx):
        # 1. Multi-resource derive run
        raw_dir = tmp_path / "raw_multi"
        (raw_dir / "raw").mkdir(parents=True)
        (raw_dir / "raw" / "series_matrix.txt").write_bytes(b"PHF19\t4.2\n")
        (raw_dir / "raw" / "probe_map.tsv").write_bytes(b"p1\tPHF19\n")
        raw_id = next(
            t for t in d.invoke("dataset", {"path": str(raw_dir), "title": "raw multi"}).text.split()
            if t.startswith("dataset:")
        )

        code_multi = certified_work / "derive_multi_verify"
        (code_multi / "workflow").mkdir(parents=True, exist_ok=True)
        (code_multi / "workflow" / "Snakefile").write_text(
            'rule build_pkg:\n'
            '    input: "inputs/raw/series_matrix.txt", "inputs/raw/probe_map.tsv"\n'
            '    output: "tables/expression.tsv", "tables/clinical.tsv"\n'
            '    run:\n'
            '        import pathlib\n'
            '        m = pathlib.Path(input[0]).read_text()\n'
            '        p = pathlib.Path(input[1]).read_text()\n'
            '        pathlib.Path(output[0]).parent.mkdir(parents=True, exist_ok=True)\n'
            '        pathlib.Path(output[0]).write_text(m)\n'
            '        pathlib.Path(output[1]).write_text(p)\n'
        )
        derive_out = d.invoke(
            "derive",
            {
                "dataset": raw_id,
                "code": str(code_multi),
                "entrypoint": "derive_multi_verify/workflow/Snakefile",
                "targets": ["tables/expression.tsv", "tables/clinical.tsv"],
                "title": "curated multi",
            },
        )
        derive_run_id = next(t for t in derive_out.text.split() if t.startswith("run:"))

        verify_out = d.invoke(
            "verify",
            {
                "run": derive_run_id,
                "code": str(code_multi),
                "entrypoint": "derive_multi_verify/workflow/Snakefile",
            },
        )
        assert "[verification] verification:" in verify_out.text
        verify_ref = next(t for t in verify_out.text.split() if t.startswith("verification:"))
        view = ctx.write_view()
        node = view.get(verify_ref)
        facet = node.facets["verification"]
        assert facet["verdict"] == "passed"
        assert facet["scope"] == "clean-environment"
        orig_ref, replayed_ref = stored.verification_derivation(node)
        assert orig_ref == derive_run_id
        assert replayed_ref != derive_run_id
        assert view.holds(replayed_ref)

        # 2. Single-resource nested-member derive run
        nested_dir = tmp_path / "raw_nested"
        (nested_dir / "tables").mkdir(parents=True)
        (nested_dir / "tables" / "raw_clinical.tsv").write_bytes(b"patient\tage\nP1\t62\n")
        nested_id = next(
            t for t in d.invoke("dataset", {"path": str(nested_dir), "title": "raw nested"}).text.split()
            if t.startswith("dataset:")
        )

        code_nested = certified_work / "derive_nested_verify"
        (code_nested / "workflow").mkdir(parents=True, exist_ok=True)
        (code_nested / "workflow" / "Snakefile").write_text(
            'rule clean_nested:\n'
            '    input: "inputs/tables/raw_clinical.tsv"\n'
            '    output: "tables/clinical.tsv"\n'
            '    run:\n'
            '        import pathlib\n'
            '        t = pathlib.Path(input[0]).read_text()\n'
            '        pathlib.Path(output[0]).parent.mkdir(parents=True, exist_ok=True)\n'
            '        pathlib.Path(output[0]).write_text(t)\n'
        )
        derive_nested_out = d.invoke(
            "derive",
            {
                "dataset": nested_id,
                "code": str(code_nested),
                "entrypoint": "derive_nested_verify/workflow/Snakefile",
                "targets": ["tables/clinical.tsv"],
                "title": "curated nested",
            },
        )
        derive_nested_run_id = next(t for t in derive_nested_out.text.split() if t.startswith("run:"))

        verify_nested_out = d.invoke(
            "verify",
            {
                "run": derive_nested_run_id,
                "code": str(code_nested),
                "entrypoint": "derive_nested_verify/workflow/Snakefile",
            },
        )
        verify_nested_ref = next(t for t in verify_nested_out.text.split() if t.startswith("verification:"))
        view = ctx.write_view()
        nested_node = view.get(verify_nested_ref)
        assert nested_node.facets["verification"]["verdict"] == "passed"
        assert nested_node.facets["verification"]["scope"] == "clean-environment"
        orig_nested, replayed_nested = stored.verification_derivation(nested_node)
        assert orig_nested == derive_nested_run_id
        assert replayed_nested != derive_nested_run_id


def test_verify_refuses_when_both_or_neither_assessment_and_run_are_given(rig):
    from beliefs import stored

    d, ctx, assessment_ref, (code, entrypoint, _) = rig
    view = ctx.write_view()
    existing_assessment = stored.assessment_value(view.get(assessment_ref), profile=ctx.config.profile)
    assessment_run_ref = stored.typed_ref("run", existing_assessment.run)
    runs_before = sum(1 for n in view.iter_stored() if n.kind == "run")

    # 1. Neither --assessment nor --run
    with pytest.raises(Refused) as caught_neither:
        d.invoke("verify", {"code": str(code), "entrypoint": entrypoint})
    assert caught_neither.value.refusal.code == "invalid-input"

    # 2. Both --assessment and --run
    with pytest.raises(Refused) as caught_both:
        d.invoke(
            "verify",
            {"assessment": assessment_ref, "run": assessment_run_ref, "code": str(code), "entrypoint": entrypoint},
        )
    assert caught_both.value.refusal.code == "invalid-input"

    # 3. Assessment run passed to --run
    with pytest.raises(Refused) as caught_shape:
        d.invoke("verify", {"run": assessment_run_ref, "code": str(code), "entrypoint": entrypoint})
    assert caught_shape.value.refusal.code == "invalid-input"
    assert "dataset-production" in caught_shape.value.refusal.message

    assert sum(1 for n in ctx.write_view().iter_stored() if n.kind == "run") == runs_before


def test_a_derived_package_is_assessed_and_verified_through_lineage_standing(certified_work, tmp_path):
    """derive -> spec -> run -> assess -> verify --assessment over a derived package:
    the package carries no empirical-observation facet of its own and inherits
    standing through its lineage-basis from the acquired raw dataset."""
    from beliefs import stored

    cfg = build_belief_world(certified_work)
    raw_file = tmp_path / "raw.tsv"
    raw_file.write_bytes(b"gene\tval\nPHF19\t1\n")

    derive_code = certified_work / "derive_for_assess"
    (derive_code / "workflow").mkdir(parents=True, exist_ok=True)
    (derive_code / "workflow" / "Snakefile").write_text(
        'rule produce:\n'
        '    input: "inputs/raw.tsv"\n'
        '    output: "data.txt"\n'
        '    run:\n'
        '        import pathlib\n'
        '        pathlib.Path(output[0]).write_text(pathlib.Path(input[0]).read_text() + "derived\\n")\n'
    )
    bundle = fixture_bundle(certified_work, "supported")
    code, entrypoint, targets = bundle

    with open_rig(cfg, ("dataset", "derive", "spec", "run", "assess", "verify")) as (d, ctx):
        raw_id = next(
            t for t in d.invoke(
                "dataset", {"path": str(raw_file), "title": "raw", "locator": "accession:GSE1"}
            ).text.split()
            if t.startswith("dataset:")
        )
        d.invoke(
            "derive",
            {
                "dataset": raw_id,
                "code": str(derive_code),
                "entrypoint": "derive_for_assess/workflow/Snakefile",
                "targets": ["data.txt"],
                "title": "derived package",
            },
        )
        derived_node = next(
            n for n in ctx.write_view().iter_stored() if n.kind == "dataset" and n.title == "derived package"
        )
        spec_ref = next(
            t for t in d.invoke(
                "spec", spec_inputs(cfg, target="proposition:p1", dataset=derived_node.id)
            ).text.split()
            if t.startswith("analysis-spec:")
        )
        run_ref = next(
            t for t in d.invoke(
                "run",
                {
                    "spec": spec_ref,
                    "dataset": derived_node.id,
                    "code": str(code),
                    "entrypoint": entrypoint,
                    "targets": list(targets),
                },
            ).text.split()
            if t.startswith("run:")
        )
        assert "empirical-observation" not in derived_node.facets
        assert "lineage-basis" in derived_node.facets

        assess_out = d.invoke("assess", {"run": run_ref})
        assessment_ref = next(t for t in assess_out.text.split() if t.startswith("assessment:"))
        view = ctx.write_view()
        assessment = stored.assessment_value(view.get(assessment_ref), profile=ctx.config.profile)
        assert stored.typed_ref("run", assessment.run) == run_ref

        verify_out = d.invoke("verify", {"assessment": assessment_ref, "code": str(code), "entrypoint": entrypoint})
        assert "[verification] verification:" in verify_out.text
        verify_ref = next(t for t in verify_out.text.split() if t.startswith("verification:"))
        node = ctx.write_view().get(verify_ref)
        assert node.facets["verification"]["verdict"] == "passed"
        assert any(r.target == assessment_ref for r in node.relations)
        original, replayed = stored.verification_derivation(node)
        assert original == run_ref
        assert replayed != run_ref


def test_verify_workflow_environment_forwarding_refusal_replay_and_mismatch(rig, monkeypatch):
    import json
    import os
    import shutil
    import sys
    from pathlib import Path
    import science.commands.verify as verify_module
    from science.canonical import canonicalize
    from science.loader import production_tree

    d, ctx, assessment_ref, (code, entrypoint, _) = rig
    decl = next(dd for dd in production_tree() if dd.name == "verify")
    base = {"assessment": assessment_ref, "code": str(code), "entrypoint": entrypoint}
    assert "workflow_environment" not in canonicalize(decl, base)

    key_a = "3" * 64
    key_b = "4" * 64
    before_acts = sum(1 for n in ctx.write_view().iter_stored() if n.kind == "act-report")
    for bad in ("not-hex", key_a):
        with pytest.raises(Refused) as caught:
            d.invoke("verify", {**base, "workflow_environment": bad})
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
    real_replay = verify_module.replay

    def spy_replay(*args, **kwargs):
        seen_venv.append(kwargs.get("workflow_venv"))
        kwargs["workflow_venv"] = None
        return real_replay(*args, **kwargs)

    monkeypatch.setattr(verify_module, "replay", spy_replay)
    first = d.invoke("verify", {**base, "workflow_environment": key_a}, invocation_id="V" * 10)
    assert seen_venv == [entry_dir / "venv"]

    shutil.rmtree(entry_dir)
    again = d.invoke("verify", {**base, "workflow_environment": key_a}, invocation_id="V" * 10)
    assert again.text == first.text

    for changed in ({**base, "workflow_environment": key_b}, base):
        with pytest.raises(Refused) as caught:
            d.invoke("verify", changed, invocation_id="V" * 10)
        assert caught.value.refusal.code == "input-mismatch"


def test_verify_run_branch_forwards_workflow_environment(certified_work, tmp_path, monkeypatch):
    import json
    import os
    import sys
    from pathlib import Path
    import science.commands.derive as derive_module
    import science.commands.verify as verify_module
    from beliefs.confinement import host_prerequisites
    from beliefs.recipe import MINIMAL_POLICY

    cfg = build_belief_world(certified_work)
    raw_file = tmp_path / "raw.tsv"
    raw_file.write_bytes(b"v\n1\n")
    with open_rig(cfg, ("dataset", "derive", "verify")) as (d, ctx):
        if host_prerequisites() is not None:
            monkeypatch.setattr(derive_module, "POLICY", MINIMAL_POLICY)
            monkeypatch.setattr(derive_module, "host_prerequisites", lambda: None)
        raw_id = next(
            t for t in d.invoke("dataset", {"path": str(raw_file), "title": "raw"}).text.split()
            if t.startswith("dataset:")
        )
        code = certified_work / "prod_wf"
        (code / "workflow").mkdir(parents=True, exist_ok=True)
        (code / "workflow" / "Snakefile").write_text(
            'rule make:\n    input: "inputs/raw.tsv"\n    output: "out.tsv"\n'
            '    run:\n        import pathlib\n        pathlib.Path(output[0]).write_text("ok\\n")\n'
        )
        run_id = next(
            t for t in d.invoke("derive", {
                "dataset": raw_id,
                "code": str(code),
                "entrypoint": "prod_wf/workflow/Snakefile",
                "targets": ["out.tsv"],
                "title": "prod",
            }).text.split()
            if t.startswith("run:")
        )
        key_a = "5" * 64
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
        seen: list[object] = []
        real_replay = verify_module.replay

        def spy_replay(*args, **kwargs):
            seen.append(kwargs.get("workflow_venv"))
            kwargs["workflow_venv"] = None
            return real_replay(*args, **kwargs)

        monkeypatch.setattr(verify_module, "replay", spy_replay)
        out = d.invoke("verify", {
            "run": run_id,
            "code": str(code),
            "entrypoint": "prod_wf/workflow/Snakefile",
            "workflow_environment": key_a,
        })
        assert "[verification] verification:" in out.text
        assert seen == [entry_dir / "venv"]


@pytest.mark.parametrize("bad_cores", [0, -1])
def test_verify_assessment_refuses_non_positive_cores_before_any_act(rig, monkeypatch, bad_cores):
    import science.commands.verify as verify_module

    d, ctx, assessment_ref, (code, entrypoint, _) = rig
    before_nodes = {n.id for n in ctx.write_view().iter_stored()}

    def _forbid_replay(*args, **kwargs):
        raise AssertionError("replay must not run for invalid cores")

    monkeypatch.setattr(verify_module, "replay", _forbid_replay)
    with pytest.raises(Refused) as caught:
        d.invoke("verify", {
            "assessment": assessment_ref,
            "code": str(code),
            "entrypoint": entrypoint,
            "cores": bad_cores,
        })
    assert caught.value.refusal.code == "invalid-input"
    assert "cores" in caught.value.refusal.message
    assert {n.id for n in ctx.write_view().iter_stored()} == before_nodes


def test_verify_run_refuses_non_positive_cores_before_any_act(certified_work, tmp_path, monkeypatch):
    import science.commands.derive as derive_module
    import science.commands.verify as verify_module
    from beliefs.confinement import host_prerequisites
    from beliefs.recipe import MINIMAL_POLICY

    cfg = build_belief_world(certified_work)
    raw_file = tmp_path / "raw.tsv"
    raw_file.write_bytes(b"v\n1\n")
    with open_rig(cfg, ("dataset", "derive", "verify")) as (d, ctx):
        if host_prerequisites() is not None:
            monkeypatch.setattr(derive_module, "POLICY", MINIMAL_POLICY)
            monkeypatch.setattr(derive_module, "host_prerequisites", lambda: None)
        raw_id = next(
            t for t in d.invoke("dataset", {"path": str(raw_file), "title": "raw"}).text.split()
            if t.startswith("dataset:")
        )
        code = certified_work / "prod_wf_cores"
        (code / "workflow").mkdir(parents=True, exist_ok=True)
        (code / "workflow" / "Snakefile").write_text(
            'rule make:\n    input: "inputs/raw.tsv"\n    output: "out.tsv"\n'
            '    run:\n        import pathlib\n        pathlib.Path(output[0]).write_text("ok\\n")\n'
        )
        run_id = next(
            t for t in d.invoke("derive", {
                "dataset": raw_id,
                "code": str(code),
                "entrypoint": "prod_wf_cores/workflow/Snakefile",
                "targets": ["out.tsv"],
                "title": "prod",
            }).text.split()
            if t.startswith("run:")
        )
        before_nodes = {n.id for n in ctx.write_view().iter_stored()}

        def _forbid_replay(*args, **kwargs):
            raise AssertionError("replay must not run for invalid cores")

        monkeypatch.setattr(verify_module, "replay", _forbid_replay)
        for bad_cores in (0, -1):
            with pytest.raises(Refused) as caught:
                d.invoke("verify", {
                    "run": run_id,
                    "code": str(code),
                    "entrypoint": "prod_wf_cores/workflow/Snakefile",
                    "cores": bad_cores,
                })
            assert caught.value.refusal.code == "invalid-input"
            assert "cores" in caught.value.refusal.message
        assert {n.id for n in ctx.write_view().iter_stored()} == before_nodes



