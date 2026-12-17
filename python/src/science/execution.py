"""Shared preparation and boundary helpers for workflow execution commands."""
from __future__ import annotations

import socket
from collections.abc import Iterator, Mapping
from contextlib import contextmanager, nullcontext
from datetime import UTC, datetime
from pathlib import Path
from typing import NoReturn

from beliefs import stored
from beliefs.adapter import WorkflowDefinition
from beliefs.boundary import HeldTree
from beliefs.dataset import DatasetDeclaration, dataset_address
from beliefs.errors import MalformedRecord
from beliefs.session.routes import run_staging_of

from science.holdings import dataset_at
from science.refusal import Refusal, Refused
from science.workflow_environment import open_environment

__all__ = [
    "check_staged_collisions",
    "load_workflow_definition",
    "now",
    "prepare_assessment_run",
    "resolve_session_dataset",
    "scratch_base_for",
    "stage_binding_for",
    "validate_cores",
    "workflow_venv_context",
]


def _refuse(message: str) -> NoReturn:
    raise Refused(Refusal("invalid-input", message))


def now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def validate_cores(cores: int | None) -> int:
    if cores is None:
        return 1
    if type(cores) is not int or cores < 1:
        _refuse("cores must be >= 1")
    return cores


def stage_binding_for(
    ctx, address: str, declaration: DatasetDeclaration
) -> tuple[dict[str, Path | HeldTree], dict[str, str], str]:
    if not declaration.resources:
        _refuse(f"{address} declares no resources")
    computed = dataset_address(declaration)
    if computed is None or computed != address:
        _refuse(f"{address} has unpinned or mismatched resource digests")
    held_entry = ctx.held_resources(address)
    expected_entry = {r.name: r.digest for r in declaration.resources if r.digest is not None}
    if len(declaration.resources) == 1:
        content_id = declaration.resources[0].digest
        assert content_id is not None
    else:
        content_id = address.removeprefix("dataset:")
    return held_entry, expected_entry, content_id


def check_staged_collisions(held_inputs: Mapping[str, Mapping[str, Path | HeldTree]]) -> None:
    files_staged: set[str] = set()
    dirs_staged: set[str] = set()
    for address, source in held_inputs.items():
        for rel_name in sorted(source.keys()):
            parts = rel_name.split("/")
            parents = ["/".join(parts[:i]) for i in range(1, len(parts))]
            if rel_name in files_staged or rel_name in dirs_staged or any(p in files_staged for p in parents):
                _refuse(f"staged input path collision at {rel_name!r} across input datasets (at {address})")
            files_staged.add(rel_name)
            dirs_staged.update(parents)


def load_workflow_definition(code: str, entrypoint: str) -> tuple[Path, WorkflowDefinition]:
    code_root = Path(code)
    if not code_root.is_dir():
        _refuse(f"code {code!r} is not a directory")
    snakefile = code_root.parent / entrypoint
    if not snakefile.is_file():
        _refuse(f"entrypoint {entrypoint!r} is not a file under {code_root.parent}")
    return code_root, WorkflowDefinition(snakefile=snakefile.read_bytes(), family_streams={})


def resolve_session_dataset(ctx, mounts, address: str, *, label: str) -> tuple[object, DatasetDeclaration]:
    found = dataset_at(mounts, address)
    if found is None:
        elsewhere = ctx.dataset_at(address)
        if elsewhere is not None:
            ctx.cited(elsewhere[1].id)
        _refuse(f"{label} {address} is not in the session's corpora")
    try:
        declaration = stored.dataset_declaration(found[1])
    except MalformedRecord as caught:
        _refuse(str(caught))
    return found[1], declaration


def prepare_assessment_run(ctx, spec_ref: str, dataset_ref: str, code: str, entrypoint: str, targets) -> dict:
    """Everything the boundary needs, validated; shared with verify. The spec
    and dataset are cited from whichever session corpus holds them, decoded
    under the writer's profile."""
    spec_view, dataset_view = ctx.cited(spec_ref).view, ctx.cited(dataset_ref).view
    try:
        spec = stored.analysis_spec_value(spec_view.get(spec_ref), profile=ctx.config.profile)
        declaration = stored.dataset_declaration(dataset_view.get(dataset_ref))
        address = dataset_address(declaration)
    except MalformedRecord as caught:
        _refuse(str(caught))
    observes_addresses = [role.dataset for role in spec.input_roles if role.role == "observes"]
    if address is None or observes_addresses != [address]:
        _refuse(f"{dataset_ref} is not the dataset the spec observes")
    held_inputs: dict[str, dict[str, Path | HeldTree]] = {}
    expected_inputs: dict[str, dict[str, str]] = {}
    mounts = tuple((mount.corpus_id, mount.view) for mount in ctx.session_mounts())
    for role in spec.input_roles:
        ds_address = role.dataset
        if ds_address in held_inputs:
            continue
        if ds_address == address:
            ds_declaration = declaration
        else:
            _, ds_declaration = resolve_session_dataset(ctx, mounts, ds_address, label="the spec's dataset")
        held_entry, expected_entry, _ = stage_binding_for(ctx, ds_address, ds_declaration)
        held_inputs[ds_address] = held_entry
        expected_inputs[ds_address] = expected_entry
    check_staged_collisions(held_inputs)
    code_root, definition = load_workflow_definition(code, entrypoint)
    if not targets:
        _refuse("targets must name at least one output")
    return {
        "spec": spec,
        "definition": definition,
        "code_roots": (code_root,),
        "held_inputs": held_inputs,
        "expected_inputs": expected_inputs,
        "entrypoint": entrypoint,
        "targets": tuple(targets),
        "declared_outputs": tuple(targets),
        "host_realization": socket.gethostname(),
    }


def scratch_base_for(ctx, port, invocation_id: str) -> Path | None:
    if run_staging_of(port) is not None:
        return None
    return ctx.config.operations_root / "scratch" / invocation_id


@contextmanager
def workflow_venv_context(ctx, workflow_environment: str | None) -> Iterator[dict[str, Path]]:
    env_ctx = (
        open_environment(workflow_environment, ctx.config.operations_root)
        if workflow_environment is not None
        else nullcontext(None)
    )
    with env_ctx as workflow_venv:
        yield {} if workflow_venv is None else {"workflow_venv": workflow_venv}
