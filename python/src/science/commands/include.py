"""include: the selected project's explicit inclusion of a shared view with nothing in
the world yet, or (`withdraw`) its withdrawal. One revision of the pair's one address."""
from __future__ import annotations

from beliefs import stored
from beliefs.coordination import inclusion_address
from beliefs.errors import CoordinationHistoryMalformed

from science.coordination import now, parse_unpinned, refuse_coordination
from science.placement import CAPTURE_KINDS, SAMPLE_SIZE, SHARED_KINDS
from science.refusal import Refusal, Refused
from science.report import Report, record_block

__all__ = ["handle"]


def _refuse(message: str, **data):
    raise Refused(Refusal("invalid-input", message, data))


def _require_inclusion_write(ctx) -> None:
    if "inclusion" not in ctx.config.profile.coordination_kinds:
        _refuse(f"an inclusion needs a write root pinning coordination v4 or later; this session's write root "
                f"pins coordination v{ctx.config.coordination}",
                reason="coordination-version", required=4, pinned=ctx.config.coordination)


def _require_unscoped_target(address, *, resolver) -> None:
    if address.local is None:
        return
    kinds = set()
    if resolver is not None:
        try:
            kinds = {tip.node.kind for tip in resolver.tips(address)}
        except CoordinationHistoryMalformed:
            pass  # The scoped address is invalid even when its history cannot name its kind.
    kind = next(iter(kinds)) if len(kinds) == 1 else "address"
    _refuse(f"{address} is a project-scoped {kind}. Include takes an owner-free shared view.",
            reason="target-scoped")


def _require_shared_target(address, tips) -> None:
    """2. The target: one owner-free shared view standing there."""
    if not tips:
        _refuse(f"no shared view stands at {address}", reason="target-unresolved")
    kind = tips[0].node.kind
    if kind == "project":
        _refuse(f"{address} is a project; include takes a shared view", reason="target-project")
    if kind not in SHARED_KINDS:
        _refuse(f"{address} is a {kind}; include takes a shared view", reason="target-kind", kind=kind)
    if len(tips) > 1:
        refuse_coordination(address, "divergent-view", [tip.node.uid for tip in tips])


def _status(tip) -> str:
    return tip.node.facets[stored.COORDINATION_FACET]["status"]


def _require_change(pair, tips, wanted: str) -> None:
    """3. Nothing to change: a sole tip already at the requested status refuses."""
    if len(tips) == 1 and _status(tips[0]) == wanted:
        (tip,) = tips
        _refuse(f"{pair} is already {wanted}", reason="unchanged",
                existing={"address": str(pair), "uid": tip.node.uid, "status": wanted})


def _subject_unknown(cause: str, **data):
    _refuse(f"the view's subject cannot be established: {cause}", reason="subject-unknown", cause=cause, **data)


def _require_empty_subject(capture, target_tip) -> None:
    """4. A complete capture whose evaluation of the sole target tip selects nothing."""
    from beliefs.world.live import TipRefused

    if not capture.complete:
        # even a witness found in a mounted corpus proves nothing about the unmounted ones
        _subject_unknown("the capture is incomplete", absent=list(capture.stamp.absent))
    answer = capture.evaluate(target_tip.node.uid)
    if type(answer) is TipRefused:
        _subject_unknown(f"the view's query is refused ({answer.reason})", refs=list(answer.refs))
    if answer.selected:
        _refuse(f"the view's query selects {len(answer.selected)} record(s); it is placed by the rule, so edit "
                "a query to bring it into a project", reason="subject-not-empty",
                count=len(answer.selected), sample=list(answer.selected[:SAMPLE_SIZE]))


def _include(ctx, writer, project, address) -> Report:
    pair = inclusion_address(project, address)
    try:
        capture = ctx.coordination_capture(CAPTURE_KINDS)
    except Refused as caught:
        capture, failure = None, caught.refusal
    if capture is None:
        # the earlier refusals still answer from coordination state alone
        resolver = ctx.coordination()
        _require_shared_target(address, resolver.tips(address))
        _require_change(pair, resolver.tips(pair), "included")
        _subject_unknown(f"the bound read was refused: {failure.message}", capture=dict(failure.data))
    target_tips = capture.tips(address)
    _require_shared_target(address, target_tips)
    pair_tips = capture.tips(pair)
    _require_change(pair, pair_tips, "included")
    (target_tip,) = target_tips
    _require_empty_subject(capture, target_tip)
    content = {"name": target_tip.node.title, "body": "", "author": writer.actor, "at": now(),
               "target": str(address), "status": "included"}
    if not pair_tips:
        return (record_block(writer.mint_coordination("inclusion", project=project, content=content)),)
    return (record_block(writer.revise_coordination(
        "inclusion", pair, predecessors=[tip.node.uid for tip in pair_tips], content=content)),)


def _withdraw(ctx, writer, project, address) -> Report:
    """Coordination state only: the target need not resolve, nor the world be captured."""
    pair = inclusion_address(project, address)
    tips = ctx.coordination().tips(pair)
    if not tips:
        _refuse(f"{project} has no inclusion of {address} to withdraw", reason="no-inclusion")
    _require_change(pair, tips, "withdrawn")
    name = min(tips, key=lambda tip: tip.node.uid).node.title
    content = {"name": name, "body": "", "author": writer.actor, "at": now(),
               "target": str(address), "status": "withdrawn"}
    return (record_block(writer.revise_coordination(
        "inclusion", pair, predecessors=[tip.node.uid for tip in tips], content=content)),)


def handle(ctx, writer, *, address, withdraw=None) -> Report:
    resolver = ctx.coordination()
    _require_inclusion_write(ctx)
    project = ctx.current_project()  # 1. a selection
    target = parse_unpinned(address)
    _require_unscoped_target(target, resolver=None if withdraw else resolver)
    return _withdraw(ctx, writer, project, target) if withdraw else _include(ctx, writer, project, target)
