"""run: execute a frozen spec's analysis once under confinement."""
from __future__ import annotations

from beliefs.boundary import RunMinted, RunRefused, execute_assessment_run
from beliefs.confinement import host_prerequisites
from beliefs.recipe import CONFINED_POLICY
from beliefs.runrecord import run_ref
from beliefs.session import KernelRefusalValue

from science.execution import (
    now,
    prepare_assessment_run,
    scratch_base_for,
    validate_cores,
    workflow_venv_context,
)
from science.refusal import Refusal, Refused
from science.report import Report, record_block
from science.workflow_environment import validate_key

POLICY = CONFINED_POLICY


def _refuse(message: str):
    raise Refused(Refusal("invalid-input", message))


def handle(
    ctx, writer, *, spec, dataset, code, entrypoint, targets, cores=None, workflow_environment=None
) -> Report:
    reason = host_prerequisites()
    if reason is not None:
        _refuse(f"confinement is unavailable on this host: {reason}")
    if workflow_environment is not None:
        validate_key(workflow_environment)
    validated_cores = validate_cores(cores)
    prepared = prepare_assessment_run(ctx, spec, dataset, code, entrypoint, targets)
    port = writer.operation_port()
    scratch_base = scratch_base_for(ctx, port, writer.invocation_id)
    with workflow_venv_context(ctx, workflow_environment) as extra_kwargs:
        with ctx.job_slot:
            outcome = execute_assessment_run(
                port=port, boundary_policy=POLICY, observer=writer.actor,
                started_at=now(), scratch_base=scratch_base,
                cores=validated_cores, **prepared, **extra_kwargs,
            )
            if isinstance(outcome, RunRefused):
                raise KernelRefusalValue(outcome)
    assert isinstance(outcome, RunMinted)
    view = ctx.write_view()
    return (record_block(view.get(run_ref(outcome.run.address()))),)
