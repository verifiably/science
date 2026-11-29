"""Which shared views a project shows, decided over one captured bound read.

The rule is the shared-questions design's §6.3, restated over one capture: a project
*shows* a view when the records their queries select share at least one record
(overlap), or when the project includes a view whose subject a complete capture finds
empty. Every term is three-valued where a refused tip leaves it open. This module is
pure: it reads a capture's tips and their evaluations and decides; reports live in the
commands.
"""
from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Literal

__all__ = [
    "CAPTURE_KINDS",
    "SAMPLE_SIZE",
    "SHARED_KINDS",
    "Forward",
    "Reverse",
    "ViewRow",
    "forward",
    "reverse",
    "Effect",
    "Inclusion",
    "Overlap",
    "Pair",
    "Refusal",
    "Shows",
    "Side",
    "UnresolvedInclusion",
    "decide",
    "inclusion_of",
    "side_of",
]

SHARED_KINDS = ("question", "hypothesis", "topic", "theme")
SAMPLE_SIZE = 3
"""How many witness addresses a row prints, the first in sorted order (this design's choice)."""

Overlap = Literal["yes", "no", "undetermined"]
Effect = Literal["none", "target-unresolved", "lapsed", "undetermined-refused", "in-effect", "undetermined-incomplete"]
Shows = Literal["yes", "no", "undetermined"]
Inclusion = Literal["included", "withdrawn"]


@dataclass(frozen=True)
class Refusal:
    """One tip whose own query the kernel refused, with its reason and references."""

    uid: str
    reason: str
    refs: tuple[str, ...]


@dataclass(frozen=True)
class Side:
    """One project's or view's standing tips at the capture: each tip's selection of
    canonical world addresses, or its refusal."""

    tips: tuple[str, ...]
    selections: Mapping[str, frozenset[str]]
    refusals: tuple[Refusal, ...]

    def __post_init__(self) -> None:
        answered = set(self.selections) | {refusal.uid for refusal in self.refusals}
        if answered != set(self.tips) or len(answered) != len(self.selections) + len(self.refusals):
            raise ValueError("every tip has exactly one answer, a selection or a refusal")

    @property
    def selected(self) -> frozenset[str]:
        """sel⁺: the union over the tips whose queries evaluated."""
        return frozenset().union(*self.selections.values())

    @property
    def evaluates(self) -> bool:
        """At least one standing tip, and none refused."""
        return bool(self.tips) and not self.refusals

    @property
    def divergent(self) -> bool:
        return len(self.tips) > 1


@dataclass(frozen=True)
class Pair:
    """The decision for one (project, view) pair at one capture."""

    overlap: Overlap
    effect: Effect
    shows: Shows
    inclusion: Inclusion | None
    witnesses: tuple[str, ...]
    """Every shared record, sorted; a row prints the count and the first `SAMPLE_SIZE`."""

    @property
    def sample(self) -> tuple[str, ...]:
        return self.witnesses[:SAMPLE_SIZE]


def side_of(capture, address) -> Side:
    """A captured address's tips and each tip's evaluation, from the one bound read."""
    from beliefs.world.live import TipRefused

    tips = tuple(tip.node.uid for tip in capture.tips(address))
    selections: dict[str, frozenset[str]] = {}
    refusals: list[Refusal] = []
    for uid in tips:
        answer = capture.evaluate(uid)
        if type(answer) is TipRefused:
            refusals.append(Refusal(uid, answer.reason, tuple(answer.refs)))
        else:
            selections[uid] = frozenset(answer.selected)
    return Side(tips, selections, tuple(refusals))


def inclusion_of(statuses: Sequence[str]) -> Inclusion | None:
    """`included` when any standing inclusion tip says so (as retention keeps what any tip
    needs), `withdrawn` when tips stand and none does, None with no inclusion."""
    if not statuses:
        return None
    return "included" if "included" in statuses else "withdrawn"


def _overlap(project: Side, view: Side, witnesses: frozenset[str]) -> Overlap:
    if witnesses:
        return "yes"  # a refused tip elsewhere does not undo a record found
    if (project.evaluates and not project.selected) or (view.evaluates and not view.selected):
        return "no"  # an evaluated empty selection meets nothing
    if not view.tips:
        return "no"
    if project.evaluates and view.evaluates:
        return "no"
    return "undetermined"


def _effect(view: Side, inclusion: Inclusion | None, complete: bool) -> Effect:
    if inclusion != "included":
        return "none"
    if not view.tips:
        return "target-unresolved"
    if view.selected:
        return "lapsed"  # one tip that selects a record is enough
    if view.refusals:
        return "undetermined-refused"
    return "in-effect" if complete else "undetermined-incomplete"


def _shows(overlap: Overlap, effect: Effect) -> Shows:
    if overlap == "yes" or effect == "in-effect":
        return "yes"
    if overlap == "undetermined" or effect.startswith("undetermined"):
        return "undetermined"
    return "no"


def decide(project: Side, view: Side, *, inclusion: Inclusion | None, complete: bool) -> Pair:
    """§6.3 in its stated order: overlap, then the inclusion's effect (which never reads
    the project's query), then whether the project shows the view."""
    witnesses = project.selected & view.selected
    overlap = _overlap(project, view, witnesses)
    effect = _effect(view, inclusion, complete)
    return Pair(overlap, effect, _shows(overlap, effect), inclusion, tuple(sorted(witnesses)))


# --- listings over one capture ------------------------------------------------------


@dataclass(frozen=True)
class ViewRow:
    """One standing view or project, its tips (uid, name) and its side at the capture,
    with the pair's decision when a pair was read."""

    address: object  # a beliefs.coordination.CoordinationAddress
    kind: str
    tips: tuple[tuple[str, str], ...]
    side: Side
    pair: Pair | None
    inclusion_divergent: bool = False
    """The project's inclusion of the view has several standing tips (repair with `include`)."""


@dataclass(frozen=True)
class UnresolvedInclusion:
    """An inclusion under the project whose target no view in the capture stands at."""

    address: object
    target: str
    inclusion: Inclusion


@dataclass(frozen=True)
class Forward:
    project: tuple[str, str]  # the captured project tip (uid, name)
    rows: tuple[ViewRow, ...]
    unresolved: tuple[UnresolvedInclusion, ...]


@dataclass(frozen=True)
class Reverse:
    view: ViewRow
    rows: tuple[ViewRow, ...]  # every standing project, each with its pair


CAPTURE_KINDS = ("project", "inclusion", *SHARED_KINDS)


def _named(capture, address) -> tuple[tuple[str, str], ...]:
    return tuple((tip.node.uid, tip.node.title) for tip in capture.tips(address))


def _statuses(capture, address) -> tuple[str, ...]:
    from beliefs import stored

    return tuple(tip.node.facets[stored.COORDINATION_FACET]["status"] for tip in capture.tips(address))


def _inclusion(capture, project, view) -> tuple[Inclusion | None, bool]:
    """The project's inclusion of `view` and whether it has forked: only an owner-free view
    can be included."""
    from beliefs.coordination import inclusion_address

    if view.local is not None:
        return None, False
    statuses = _statuses(capture, inclusion_address(project, view))
    return inclusion_of(statuses), len(statuses) > 1


def forward(capture, project, kinds: Sequence[str]) -> Forward:
    """Every standing view of `kinds` paired with the selected project, from one capture.
    Refuses (as `views` does) when the project diverged or its own query was refused."""
    from beliefs import stored

    from science.coordination import refuse_coordination
    from science.refusal import Refusal, Refused

    project_side = side_of(capture, project)
    if project_side.divergent:
        refuse_coordination(project, "divergent-view", project_side.tips,
                            remedy="reconcile them with `revise --repair`, "
                                   "or clear the selection with `project-select --clear`")
    if not project_side.tips:
        raise Refused(Refusal("unknown-project", f"{project} names no standing project in the capture"))
    if project_side.refusals:
        (refused,) = project_side.refusals
        raise Refused(Refusal(
            "kernel-refused", f"the selected project's query is refused ({refused.reason}): {', '.join(refused.refs)}",
            {"kind": "SelectionRefused", "reason": refused.reason, "refs": list(refused.refs)},
        ))
    complete = capture.complete
    rows = []
    targets = set()
    for kind in kinds:
        for address in capture.addresses(kind):
            view = side_of(capture, address)
            targets.add(str(address))
            inclusion, forked = _inclusion(capture, project, address)
            pair = decide(project_side, view, inclusion=inclusion, complete=complete)
            rows.append(ViewRow(address, kind, _named(capture, address), view, pair, forked))
    unresolved = []
    for address in capture.addresses("inclusion"):
        tips = capture.tips(address)
        if address.root != project.root or not tips:
            continue
        target = tips[0].node.facets[stored.COORDINATION_FACET]["target"]
        if target in targets or any(str(a) == target for kind in SHARED_KINDS for a in capture.addresses(kind)):
            continue
        state = inclusion_of(_statuses(capture, address))
        if state == "included":
            unresolved.append(UnresolvedInclusion(address, target, state))
    ((uid, name),) = _named(capture, project)
    return Forward((uid, name), tuple(rows), tuple(unresolved))


def reverse(capture, view) -> Reverse:
    """Every standing project paired with one view, each answered separately. Refuses
    when no tip of the view evaluates."""
    from science.refusal import Refusal, Refused

    view_side = side_of(capture, view)
    if not view_side.selections:
        raise Refused(Refusal(
            "kernel-refused", f"no tip of {view} evaluates at this capture",
            {"kind": "TipRefused", "tips": [{"uid": r.uid, "reason": r.reason, "refs": list(r.refs)}
                                            for r in view_side.refusals]},
        ))
    kind = capture.tips(view)[0].node.kind
    rows = []
    for address in capture.addresses("project"):
        project_side = side_of(capture, address)
        if not project_side.tips:
            continue
        inclusion, forked = _inclusion(capture, address, view)
        pair = decide(project_side, view_side, inclusion=inclusion, complete=capture.complete)
        rows.append(ViewRow(address, "project", _named(capture, address), project_side, pair, forked))
    return Reverse(ViewRow(view, kind, _named(capture, view), view_side, None), tuple(rows))
