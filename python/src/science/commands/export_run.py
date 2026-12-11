"""Export a production result from the verified holdings of its content dataset."""
from __future__ import annotations

from pathlib import Path

from beliefs import stored
from beliefs.errors import ScienceError
from beliefs.holdings.records import StoreLocator
from beliefs.production import mint_dataset
from beliefs.runrecord import decode_run_closure

from science.config import ReadContext, configured_stores
from science.holdings import found_observations
from science.local_export import (
    ExportTarget,
    external_destination,
    install,
    require_target_paths,
)
from science.lookup import captured_mounts, located_among
from science.refusal import Refusal, Refused, kernel_refusal
from science.report import KeyVals, Report

__all__ = ["export"]


def _manifest(ctx, mounts, run, dataset):
    if dataset is not None:
        found = located_among(ctx, mounts, dataset)
        if found is None or found.node.kind != "dataset":
            raise Refused(Refusal("invalid-input", f"{dataset!r} does not resolve to a dataset"))
        dataset = found.address
        stored.validate_lineage_basis(found.node)
        routes = stored.basis_routes(found.node)
        if len(routes) != 1:
            raise Refused(Refusal("invalid-input", f"{dataset} needs exactly one producing run"))
        run = routes[0]["run"]
    found = located_among(ctx, mounts, run)
    if found is None or found.node.kind != "run":
        raise Refused(Refusal("invalid-input", f"{run!r} does not resolve to a run"))
    closure = decode_run_closure(found.node)
    if closure.recipe.shape != "dataset-production":
        raise Refused(Refusal("invalid-input", f"{found.address} is not a dataset-production run"))
    address = mint_dataset(closure, existing_bases={}).address
    if dataset is not None and dataset != address:
        raise Refused(Refusal("invalid-input", f"{found.address} does not produce {dataset}"))
    return found.address, address, closure.result.outputs


def _sources(ctx, mounts, dataset, outputs):
    views = tuple((mount.corpus_id, mount.view) for mount in mounts)
    observations = found_observations(views, ctx.world).get(dataset, ())
    stores = configured_stores(ctx.config)
    store_prefixes = tuple(f"store:{identity}:" for identity in stores)
    sources = {}
    for name, digest in outputs:
        candidates = tuple(
            obs for obs in observations
            if obs.digest == digest and obs.location.startswith(store_prefixes)
        )
        if not candidates:
            raise Refused(Refusal(
                "read-unavailable", f"{dataset} has no held file for {name!r}",
                {"dataset": dataset, "output": name, "digest": digest, "reason": "missing-holding"},
            ))
        # A content dataset can be reused by a run with different target names.
        produced_path = f"{digest.removeprefix('sha256:')}/{name}"
        named = tuple(obs for obs in candidates if obs.location.split(":", 2)[2] == produced_path)
        _, store_id, relative = (named or candidates)[0].location.split(":", 2)
        locator = StoreLocator(store_id, relative)
        sources[name] = stores[locator.store_id] / locator.relative_path
    return sources


def export(ctx: ReadContext, *, run: str | None, dataset: str | None, destination: Path) -> Report:
    destination = external_destination(ctx.config, destination)
    try:
        mounts = captured_mounts(ctx)
        run, dataset, outputs = _manifest(ctx, mounts, run, dataset)
        require_target_paths(name for name, _ in outputs)
        sources = _sources(ctx, mounts, dataset, outputs)
    except ScienceError as caught:
        raise Refused(kernel_refusal(caught)) from caught
    except OSError as caught:
        raise Refused(Refusal("read-unavailable", f"cannot resolve held outputs: {caught}")) from caught
    targets = {name: ExportTarget(sources[name], digest, "output") for name, digest in outputs}
    install(destination, targets)
    return (KeyVals("run export", (
        ("run", run), ("dataset", dataset), ("destination", str(destination)), ("targets", str(len(targets))),
    )),)
