"""verify: replay an assessment or dataset-production run and mint the verification."""
from __future__ import annotations

import socket
from contextlib import nullcontext
from pathlib import Path

from beliefs import stored
from beliefs.boundary import HeldTree, RunMinted, RunRefused
from beliefs.confinement import host_prerequisites
from beliefs.errors import MalformedRecord
from beliefs.recipe import CONFINED_POLICY
from beliefs.replay import DATASET_CONTENT_EQUALITY, replay
from beliefs.rules import REFERENCE_RULES
from beliefs.runrecord import decode_run_closure
from beliefs.runrecord import run_ref as run_ref_of
from beliefs.session import KernelRefusalValue
from beliefs.spec import DATASET_EQUIVALENCE_RULE
from beliefs.verify import (
    AssessmentVerification,
    DatasetProductionVerification,
    build_verification,
    publication_node,
)

from science.closure import NO_EPOCH_VERIFICATION
from science.execution import (
    check_staged_collisions,
    load_workflow_definition,
    now,
    prepare_assessment_run,
    resolve_session_dataset,
    scratch_base_for,
    stage_binding_for,
    validate_cores,
    workflow_venv_context,
)
from science.refusal import Refusal, Refused
from science.report import Report, record_block
from science.workflow_environment import validate_key


def _refuse(message: str):
    raise Refused(Refusal("invalid-input", message))


def _complete_verification(
    ctx, writer, original, *, spec, replay_kwargs, held_rules, job_slot,
    cores: int, workflow_environment: str | None, assessment_ref: str | None = None,
) -> Report:
    port = writer.operation_port()
    with workflow_venv_context(ctx, workflow_environment) as extra_kwargs:
        with job_slot:
            outcome = replay(
                original, port=port, spec=spec, observer=writer.actor, started_at=now(),
                scratch_base=scratch_base_for(ctx, port, writer.invocation_id), cores=cores,
                **replay_kwargs, **extra_kwargs,
            )
            if isinstance(outcome, RunRefused):
                raise KernelRefusalValue(outcome)
    assert isinstance(outcome, RunMinted)
    replayed = decode_run_closure(ctx.write_view().get(run_ref_of(outcome.run.address())))
    verification = build_verification(
        original, replayed,
        specs={} if spec is None else {spec.identity: spec},
        held_rules=held_rules,
        contract_identity=ctx.pins().science_contract,
        epoch=ctx.epoch_identity(absent=NO_EPOCH_VERIFICATION),
    )
    expected, label = (
        (DatasetProductionVerification, "a dataset-production run")
        if assessment_ref is None
        else (AssessmentVerification, "an assessment run")
    )
    if not isinstance(verification, expected):
        raise RuntimeError(f"build_verification over {label} returned {type(verification).__name__}")
    node = writer.add(
        publication_node(verification) if assessment_ref is None
        else publication_node(verification, assessment_ref=assessment_ref)
    )
    return (record_block(node),)


def handle(
    ctx, writer, *, assessment=None, run=None, code, entrypoint, cores=None, workflow_environment=None
) -> Report:
    if (assessment is None) == (run is None):
        _refuse("verify requires exactly one of --assessment or --run")
    if workflow_environment is not None:
        validate_key(workflow_environment)
    validated_cores = validate_cores(cores)

    if assessment is not None:
        try:
            value = stored.assessment_value(ctx.cited(assessment).view.get(assessment), profile=ctx.config.profile)
        except MalformedRecord as caught:
            _refuse(f"{assessment}: {caught}")
        run_ref = stored.typed_ref("run", value.run)
        spec_ref = stored.typed_ref("analysis-spec", value.spec)
        try:
            original = decode_run_closure(ctx.cited(run_ref).view.get(run_ref))
            spec_value = stored.analysis_spec_value(
                ctx.cited(spec_ref).view.get(spec_ref), profile=ctx.config.profile
            )
        except MalformedRecord as caught:
            _refuse(str(caught))
        if original.recipe.boundary_policy == CONFINED_POLICY:
            reason = host_prerequisites()
            if reason is not None:
                _refuse(f"confinement is unavailable on this host: {reason}")
        observes_roles = [r for r in spec_value.input_roles if r.role == "observes"]
        if len(observes_roles) != 1:
            _refuse(f"{spec_ref} must declare exactly 1 observes role; found {len(observes_roles)}")
        (role,) = observes_roles
        mounts = tuple((mount.corpus_id, mount.view) for mount in ctx.session_mounts())
        dataset_node, _ = resolve_session_dataset(ctx, mounts, role.dataset, label="the spec's dataset")
        prepared = prepare_assessment_run(
            ctx, spec_ref, dataset_node.id, code, entrypoint, original.recipe.invocation.targets
        )
        spec = prepared.pop("spec")
        equivalence = REFERENCE_RULES.get(spec.equivalence_rule)
        if equivalence is None:
            _refuse(f"the spec's equivalence rule {spec.equivalence_rule!r} is not a reference rule")
        bound = dict(original.recipe.rule_bindings).get(spec.equivalence_rule)
        if bound != equivalence.identity:
            _refuse(
                f"the original run bound {spec.equivalence_rule!r} to {bound!r}; "
                f"the kernel now ships {equivalence.identity!r}"
            )
        return _complete_verification(
            ctx, writer, original, spec=spec, replay_kwargs=prepared,
            held_rules={equivalence.identity: equivalence}, job_slot=ctx.job_slot,
            cores=validated_cores, workflow_environment=workflow_environment, assessment_ref=assessment,
        )

    assert run is not None
    try:
        original = decode_run_closure(ctx.cited(run).view.get(run))
    except MalformedRecord as caught:
        _refuse(str(caught))
    if original.recipe.shape != "dataset-production":
        _refuse(f"{run} has shape {original.recipe.shape!r}; verify --run requires a dataset-production run")
    if original.recipe.boundary_policy == CONFINED_POLICY:
        reason = host_prerequisites()
        if reason is not None:
            _refuse(f"confinement is unavailable on this host: {reason}")
    bound = dict(original.recipe.rule_bindings).get(DATASET_EQUIVALENCE_RULE)
    if bound != DATASET_CONTENT_EQUALITY.identity:
        _refuse(
            f"the original run bound {DATASET_EQUIVALENCE_RULE!r} to {bound!r}; "
            f"the kernel now ships {DATASET_CONTENT_EQUALITY.identity!r}"
        )
    code_root, definition = load_workflow_definition(code, entrypoint)
    held_inputs: dict[str, dict[str, Path | HeldTree]] = {}
    expected_inputs: dict[str, dict[str, str]] = {}
    mounts = tuple((mount.corpus_id, mount.view) for mount in ctx.session_mounts())
    for inp in original.recipe.inputs:
        _, declaration = resolve_session_dataset(ctx, mounts, inp.dataset, label="the run's input dataset")
        held_entry, expected_entry, _ = stage_binding_for(ctx, inp.dataset, declaration)
        held_inputs[inp.dataset] = held_entry
        expected_inputs[inp.dataset] = expected_entry
    check_staged_collisions(held_inputs)
    return _complete_verification(
        ctx, writer, original, spec=None,
        replay_kwargs={
            "definition": definition, "code_roots": (code_root,),
            "held_inputs": held_inputs, "expected_inputs": expected_inputs,
            "entrypoint": entrypoint, "targets": original.recipe.invocation.targets,
            "declared_outputs": original.recipe.invocation.declared_outputs,
            "host_realization": socket.gethostname(),
        },
        held_rules={DATASET_CONTENT_EQUALITY.identity: DATASET_CONTENT_EQUALITY},
        job_slot=nullcontext(), cores=validated_cores, workflow_environment=workflow_environment,
    )
