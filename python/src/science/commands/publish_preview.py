"""publish-preview: what `publish` would freeze, computed by the kernel's own step 0 and written nowhere."""
from __future__ import annotations

from collections import Counter

from beliefs.errors import EpochUnknown, PublicationRefused, SelectionRefused
from beliefs.publish import publication_preview
from beliefs.view_query import stored_query
from nodes.core.ids import NodeId

from science.acceptance import acceptance_inputs
from science.coordination import resolve_project_ref
from science.publication import parse_destination, publication_detail, require_live_session, selection_detail
from science.refusal import Refusal, Refused
from science.report import Heading, KeyVals, Report, Text
from science.reservation import claimed_events, differing_events
from science.world_belief import REMEDY


def _exposure_claims(ctx, preview) -> KeyVals:
    """Whether the publication would carry exactly the exposure events its project claims, which is what makes
    `reservation-statement`'s verdict the same for a reader."""
    query = stored_query(ctx.coordination().revision(preview.view.revision))
    unclaimed, unselected = differing_events(query, preview.selected)
    if not unclaimed and not unselected:
        return KeyVals("exposure claims", (("status", "equal to the selected events"),
                                           ("events", str(len(claimed_events(query))))))
    return KeyVals("exposure claims", (("status", "differ from the selected events"),
                                       *(("selected and not claimed", ref) for ref in unclaimed),
                                       *(("claimed and not selected", ref) for ref in unselected)))


def handle(ctx, *, target, to) -> Report:
    require_live_session(ctx)
    own_corpora = acceptance_inputs(ctx).own_roots
    view = resolve_project_ref(ctx, target)
    destination = parse_destination(to)
    try:
        preview = publication_preview(ctx.world, ctx.coordination(), view, own_pins=ctx.pins(),
                                      own_corpora=own_corpora)
    except EpochUnknown:
        raise Refused(Refusal("no-epoch", f"this world has published no epoch; {REMEDY}")) from None
    except SelectionRefused as refused:
        raise Refused(Refusal("kernel-refused", selection_detail(refused),
                              {"kind": type(refused).__name__, "reason": refused.reason})) from None
    except PublicationRefused as refused:
        raise Refused(Refusal("kernel-refused", publication_detail(ctx, refused),
                              {"kind": type(refused).__name__, "reason": refused.reason})) from None
    kinds = Counter(NodeId.parse(address).kind for address in preview.selected)
    selection = (*((kind, str(count)) for kind, count in sorted(kinds.items())),
                 *(("record", address) for address in preview.selected))
    report: list = [
        Heading(f"publish {preview.view} to {destination.locator} at epoch {preview.epoch}"),
        KeyVals("selection", selection),
        KeyVals("closure", (("status", "complete"),)),
        _exposure_claims(ctx, preview),
    ]
    # Own-only selections, including declared replicas, have no entries: None under v2, () under v3.
    if preview.attributions:
        report.append(KeyVals("attribution", tuple((address, f"{corpus} {marker}")
                                                   for address, corpus, marker in preview.attributions)))
    else:
        report.append(Text("attribution: every selected record is this world's own"))
    datasets = tuple(address for address in preview.selected if NodeId.parse(address).kind == "dataset")
    if datasets:
        report.append(KeyVals("inputs the destination will not carry", tuple(
            (address, f"bytes {'held' if ctx.is_held(ctx.mount_holding(address).view.get(address)) else 'not held'}; "
                      "redistribution unknown")
            for address in datasets)))
    else:
        report.append(Text("inputs the destination will not carry: none"))
    return tuple(report)
