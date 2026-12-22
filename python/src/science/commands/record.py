"""Read full stored records, with project-local notes about world identities."""
from __future__ import annotations

from itertools import combinations

import yaml
from beliefs import stored
from beliefs.coordination import ORDINARY_COORDINATION_KINDS, CoordinationAddress, stored_id_address
from beliefs.errors import ScienceError
from beliefs.reservation import assignment_changes_of
from nodes.core.errors import NodesError

from science import standing
from science.coordination import content_of, selected_project, tip_nodes
from science.lookup import (CoreferencePair, decode_source_assertion, identifiers, source_assertions,
                            source_coreference, sources_carrying, validate_coreference_attestation,
                            world_record, write_root_only)
from science.refusal import Refusal, Refused, kernel_refusal
from science.report import Finding, Heading, KeyVals, Report, Text
from science.reservation import LiveRecords, changes_block

__all__ = ["handle"]


def _yaml(value):
    # A bare scalar dumps with a trailing `...` document-end line, which is not part of its value.
    return yaml.safe_dump(value, sort_keys=True).removesuffix("\n...\n").rstrip()


def _relation_dicts(relations):
    return [{"source": r.source, "predicate": r.predicate, "target": r.target} for r in relations]


def _coord_address(node):
    """The kernel's address projection of a resolved revision's stored id."""
    address = stored_id_address(node.id)
    assert address is not None, node.id  # the resolver decoded it under its holder's pin
    return address


def _coord_blocks(node):
    """A coordination record's identity and fields that render on one line, then each field that renders
    on several (the query, a list of two or more dependencies) and the body under a heading naming it."""
    address = _coord_address(node)
    pairs = [("address", str(address)), ("pinned", str(address.pinned(node.uid))),
             ("uid", node.uid), ("name", node.title)]
    long_fields = []
    for key, value in sorted(content_of(node).items()):
        if key in ("name", "body"):
            continue
        rendered = _yaml(value)
        (long_fields if "\n" in rendered else pairs).append((key, rendered))
    blocks = [KeyVals(node.kind, tuple(pairs))]
    for key, rendered in long_fields:
        blocks += [Heading(key), Text(rendered)]
    return [*blocks, Heading("body"), Text(node.body if node.body else "(empty)")]


def _notes(ctx, node):
    if ctx.config.coordination is None or ctx.selection is None:
        return []
    try:
        selected_project(ctx)
    except Refused as caught:
        refusal = caught.refusal
        if refusal.code == "unknown-project" or (refusal.code == "kernel-refused" and
                                                refusal.data.get("reason") == "divergent-view"):
            return [Finding(refusal.message)]
        raise
    resolver = ctx.coordination()
    entries = []
    for address, resolved in resolver.standing("note", project=ctx.selection).items():
        for note in tip_nodes(resolver, resolved):
            about = content_of(note).get("about", [])
            if any((found := world_record(ctx, ref)) is not None and found.node.uid == node.uid
                   for ref in about):
                entries.append((str(address), note.title))
    return [KeyVals("notes about this record", tuple(sorted(set(entries))))]


def _source_assertions(ctx, node):
    if node.kind == "source":
        matches = [
            (located, val)
            for located, val in source_assertions(ctx)
            if (target := world_record(ctx, val.source)) is not None and target.node.uid == node.uid
        ]
        if not matches:
            return []
        return [
            KeyVals(
                "source assertions",
                tuple(
                    (
                        located.address,
                        f"{val.bears_on.sign} {val.bears_on.proposition} (extracted by {val.read.extracted_by}) — {located.node.title}",
                    )
                    for located, val in matches
                ),
            )
        ]
    if node.kind == "proposition":
        matches = [
            (located, val)
            for located, val in source_assertions(ctx)
            if (target := world_record(ctx, val.bears_on.proposition)) is not None and target.node.uid == node.uid
        ]
        if not matches:
            return []
        return [
            KeyVals(
                "source assertions",
                tuple(
                    (
                        located.address,
                        f"{val.bears_on.sign} in {val.source} (extracted by {val.read.extracted_by}) — {located.node.title}",
                    )
                    for located, val in matches
                ),
            )
        ]
    return []


def _world_blocks(ctx, found, incident=()):
    node = found.node
    derived = []
    pairs = [("address", node.id), ("uid", node.uid), ("title", node.title)]
    if node.kind == "source":
        pairs += sorted(node.facets[stored.SOURCE_FACET]["identifiers"].items())
        if node.deprecated_ids:
            pairs.append(("formerly", ", ".join(sorted(node.deprecated_ids))))
        pairs += [("held by", ", ".join(found.corpora)),
                  ("correctable here", "yes" if write_root_only(ctx, found) else "no")]
    else:
        if node.kind == "source-assertion":
            decode_source_assertion(node)
        elif node.kind == "coreference-attestation":
            validate_coreference_attestation(ctx, node)
        elif node.kind == "exposure-event":
            stored.exposure_event_value(node)
        elif node.kind == "reservation-assignment":
            records = LiveRecords.capture(ctx, "reservation-assignment")
            derived.append(changes_block(assignment_changes_of(records, node.id, canonical=records.live_address)))
        pairs += [("relations", _yaml(_relation_dicts(node.relations))), ("facets", _yaml(node.facets))]
        if node.kind == "assessment":
            pairs.extend(standing.assessment_pairs(ctx, node))
    blocks = [KeyVals(node.kind, tuple(pairs)), Text(node.body), *derived, *_source_assertions(ctx, node),
              *_notes(ctx, node)]
    if incident:
        blocks.append(Heading("source coreference (live evidence)"))
        blocks.extend(_pair_block(pair) for pair in incident)
    return blocks


def _pair_block(pair: CoreferencePair) -> KeyVals:
    endpoints = []
    for address, item in zip(pair.addresses, pair.resolved, strict=True):
        if item is None:
            status = "unavailable"
        elif item.address == address:
            status = "exact"
        else:
            status = f"redirected to {item.address}"
        endpoints.append(f"{address} ({status})")
    return KeyVals("coreference pair", (
        ("left", endpoints[0]), ("right", endpoints[1]), ("state", pair.state),
        ("balance", str(pair.balance)), ("distinct_key_count", str(pair.distinct_key_count)),
        ("attestations", ", ".join(pair.attestations)),
    ))


def _source_blocks(ctx, hits):
    evidence = source_coreference(ctx)
    current_pairs = {pair.addresses for pair in evidence if pair.state in {"positive", "contested", "negative"}}
    unassessed = [
        CoreferencePair((first.address, second.address), (first, second), 0, 0, ())
        for first, second in combinations(hits, 2)
        if (first.address, second.address) not in current_pairs
    ]
    blocks = []
    for hit in hits:
        uid = hit.node.uid
        incident = [(peer, pair) for pair in (*evidence, *unassessed) if (peer := pair.other_address(uid)) is not None]
        incident.sort(key=lambda item: (item[0], item[1].addresses))
        blocks.extend(_world_blocks(ctx, hit, [pair for _, pair in incident]))
    blocks.extend(Finding(f"These records may be one work: {pair.addresses[0]} and {pair.addresses[1]}.")
                  for pair in unassessed)
    return tuple(blocks)


def _read(ctx, *, address, doi, pmid, isbn, accession, provider) -> Report:
    dois = () if doi is None else doi
    by_identifier = bool(dois) or any(value is not None for value in (pmid, isbn, accession, provider))
    if address is None and not by_identifier:
        raise Refused(Refusal("invalid-input", "give an address or one or more identifiers",
                              {"kind": "BasisMissing"}))
    if address is not None and by_identifier:
        raise Refused(Refusal("invalid-input", "give an address or one or more identifiers, exclusively"))
    if address is None:
        wanted = {*identifiers(pmid=pmid, isbn=isbn, accession=accession, provider=provider).items(),
                  *(("doi", identifiers(doi=value)["doi"]) for value in dois)}
        found = sources_carrying(ctx, wanted)
        if not found:
            return (Finding("No source carries these identifiers."),)
        return _source_blocks(ctx, found)
    if address.startswith("coord:"):
        resolver = ctx.coordination()
        try:
            coord = CoordinationAddress.parse(address)
        except ValueError as caught:
            raise Refused(Refusal("invalid-input", str(caught))) from caught
        nodes = tip_nodes(resolver, resolver.resolve(coord))
        if nodes:
            return tuple(block for node in nodes for block in _coord_blocks(node))
    else:
        found = world_record(ctx, address)
        if found is not None:
            if (found.node.kind != "coreference-attestation" and
                    stored.COORDINATION_FACET in found.node.facets):
                ctx.coordination()
                return tuple(_coord_blocks(found.node))
            if found.node.kind == "source":
                return _source_blocks(ctx, (found,))
            return tuple(_world_blocks(ctx, found))
        # Stored coordination ids name an exact revision, including superseded ones.
        kind = address.split(":", 1)[0]
        if kind in ORDINARY_COORDINATION_KINDS and stored_id_address(address) is not None:
            resolver = ctx.coordination()
            node = resolver.revision(address.rsplit(".", 1)[-1])
            if node is not None and node.id == address:
                return tuple(_coord_blocks(node))
    raise Refused(Refusal("invalid-input", f"{address} names no record in the configured corpora"))


def handle(ctx, *, address=None, doi=None, pmid=None, isbn=None, accession=None, provider=None) -> Report:
    try:
        return _read(ctx, address=address, doi=doi, pmid=pmid, isbn=isbn, accession=accession, provider=provider)
    except (ScienceError, NodesError, OSError) as caught:
        if address is None or address.startswith(
                ("source:", "coreference-attestation:", "exposure-event:", "reservation-assignment:")):
            raise Refused(kernel_refusal(caught)) from caught
        raise
