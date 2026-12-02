"""Validate the dataset record shared by local holding and digest declaration."""
from __future__ import annotations

from beliefs import stored
from beliefs.acquisition import bearer_refusal, validity_refusal
from beliefs.dataset import DatasetDeclaration, ResourceDeclaration, dataset_address
from beliefs.errors import FacetPayloadRefused, MalformedRecord
from beliefs.facets import validate_payload

from science.refusal import Refusal, Refused

__all__ = ["propose_dataset"]


def _refuse(message: str):
    raise Refused(Refusal("invalid-input", message))


def _parse_facets(entries) -> dict[str, dict[str, str]]:
    facets: dict[str, dict[str, str]] = {}
    for entry in entries or ():
        name, sep, body = entry.partition("=")
        if not sep or not name:
            _refuse(f"facet {entry!r} is not name=key:value,...")
        pairs = {}
        for pair in body.split(","):
            key, colon, value = pair.partition(":")
            if not colon or not key:
                _refuse(f"facet {entry!r}: {pair!r} is not key:value")
            pairs[key] = value
        facets[name] = pairs
    return facets


def propose_dataset(ctx, writer, title, locator, facets, resources):
    domain_facets = _parse_facets(facets)
    declaration = DatasetDeclaration(tuple(ResourceDeclaration(name, digest) for name, digest in resources))
    address = dataset_address(declaration)
    found = ctx.dataset_at(address)
    if found is not None:
        corpus_id, node = found
        _refuse(
            f"this content is already declared as {node.id} in corpus {corpus_id}; a dataset is one "
            "world record, and a second would be a duplicate location"
        )
    view = ctx.write_view()
    # Validate before the caller can write bytes or mint the record.
    empirical = None
    if locator is not None:
        empirical = {"locator": locator, "attested_by": writer.actor}
    try:
        proposed = stored.dataset_node(
            title=title,
            resources=[{"name": resource.name, "digest": resource.digest} for resource in declaration.resources],
            empirical_observation=empirical, domain_facets=domain_facets or None,
        )
    except MalformedRecord as caught:
        _refuse(f"dataset record refused: {caught}")
    profile = ctx.config.profile
    # Kind registered, facet keys declared: the findings form of the check the
    # writer raises on, so nothing of `nodes`' own exception types reaches here.
    violations = profile.document_violations(proposed)
    if violations:
        _refuse("dataset record refused: " + "; ".join(v.message for v in violations))
    # Every facet payload the profile compiles a shape for — the domain facets
    # AND the empirical-observation facet — exactly as the writer's own
    # `_refuse_facets` will check them, so the writer can refuse nothing here
    # that this did not refuse first.
    for key, payload in proposed.facets.items():
        facet = profile.facets.get(key)
        if facet is not None:
            try:
                validate_payload(facet, payload, where=proposed.id)
            except FacetPayloadRefused as caught:
                _refuse(f"facet {key!r} refused: {caught}")
    for name in domain_facets:
        if name not in profile.facets:
            _refuse(f"facet {name!r} is not declared by this profile")
    reason = bearer_refusal(view, proposed)
    if reason is not None:
        _refuse(f"dataset record refused: {reason}")
    if empirical is not None:
        reason = validity_refusal(view, proposed, profile)
        if reason is not None:
            _refuse(f"locator refused: {reason}")
    return proposed
