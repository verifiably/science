"""Unscoped assignment history and coverage at declaration time."""

from dataclasses import dataclass

from beliefs import stored
from beliefs.errors import ScienceError
from beliefs.reservation import (
    IntervalUnit, ROLES, ReservationAssignment, assignment_head, assignment_succession_refusal, unit_sort_key,
)
from beliefs.restriction import TermRestriction, TimeIntervalRestriction

from ._capture import Unavailable
from ._lineage import dataset_units, lineage, required
from ._units import compare, explicit


@dataclass(frozen=True)
class Coverage:
    label: str
    roles: tuple[str, ...]
    full: int
    total: int
    contains: tuple[str, ...]


@dataclass(frozen=True)
class Reservation:
    reason: str | None
    assignment: ReservationAssignment | None = None
    coverage: Coverage | None = None
    flags: tuple[str, ...] = ()


@dataclass(frozen=True)
class Reservations:
    message: str | None
    by_address: dict[str, Reservation]


def _history(view, chain):
    head = assignment_head(view, chain, scope=None)
    members = {}
    for node in view.iter_stored():
        if node.kind == "reservation-assignment":
            item = stored.reservation_assignment_value(node)
            if item.chain == chain and item.scope is None:
                members[item.id] = item
    backward = []
    while head:
        if head.id not in members:
            raise Unavailable("cycle in assignment history")
        backward.append(members.pop(head.id))
        parent = members.get(head.predecessor)
        if head.predecessor and parent is None:
            raise Unavailable(f"missing predecessor {head.predecessor} or cycle")
        refusal = assignment_succession_refusal(head, parent, canonical=view.resolve)
        if refusal:
            raise Unavailable(f"{refusal.code}: {refusal.detail}")
        head = parent
    if members:
        raise Unavailable("disconnected or cyclic assignment history")
    return tuple(reversed(backward))


def _records(analysis, groups, paths, resolve):
    named = {resolve(ref): group.role for group in groups for ref in dataset_units(group.units)}
    results, descendants = [], set()
    for dataset in analysis.observed:
        role = next((named[d] for d in paths.path(dataset) if d in named), None)
        results.append(({role}, True) if role else (set(), False))
        descendants.update(role for ref, role in named.items() if dataset in paths.path(ref)[1:])
    return results, descendants


def _terms(restrictions, groups, profile):
    units = [(u, group.role) for group in groups for u in group.units]
    sorts = {u.sort for u, _ in units}
    for dimension, term in explicit(restrictions, TermRestriction):
        if term.sort in sorts:
            roles = {role for u, role in units if u.sort == term.sort
                     and compare(profile, dimension, term, TermRestriction(u.sort, u.term)) in ("equal", "narrower")}
            yield roles, bool(roles)


def _merge(spans):
    merged = []
    for start, end in sorted(spans):
        if merged and merged[-1][1] >= start:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _intervals(restrictions, groups):
    # Kernel sort keys put open starts before and open ends after all UTC timestamps.
    segments = [(group.role, a, b) for group in groups
                for a, b in _merge(unit_sort_key(u)[1:] for u in group.units)]
    together = _merge((a, b) for _, a, b in segments)
    for _, interval in explicit(restrictions, TimeIntervalRestriction):
        _, start, end = unit_sort_key(IntervalUnit(interval.start, interval.end))
        roles = {role for role, a, b in segments if a < end and start < b}
        yield roles, any(a <= start and end <= b for a, b in together)


def coverage(analysis, assignment, paths, profile, resolve=str):
    descendants = set()
    restrictions = analysis.spec.applicability.restrictions()
    if assignment.shape == "record":
        results, descendants = _records(analysis, assignment.groups, paths, resolve)
    elif assignment.shape == "term":
        results = list(_terms(restrictions, assignment.groups, profile))
    else:
        results = list(_intervals(restrictions, assignment.groups))
    roles = tuple(role for role in ROLES if any(role in found for found, _ in results))
    full = sum(covered for _, covered in results)
    if not roles:
        label = "not covered"
    elif full < len(results):
        label = "partly covered"
    else:
        label = roles[0] if len(roles) == 1 else "mixed"
    contains = tuple(r for r in ROLES if r in descendants and r not in roles)
    return Coverage(label, roles, full, len(results), contains)


def _at_spec(captured, address, analysis, history, paths):
    view = captured.view
    before = captured.order.before
    spec = analysis.address
    selected = None
    unordered = False
    flags = []
    for item in history:
        if before(item.id, spec):
            selected = item
        elif before(spec, item.id):
            if any(view.resolve(flag) == address for flag in item.flagged or ()):
                flags.append(item.id)
        else:
            unordered = True
    if unordered:
        return Reservation("assignment order not established", flags=tuple(flags))
    if not selected:
        return Reservation("no assignment before the spec", flags=tuple(flags))
    result = coverage(analysis, selected, paths, captured.arguments["profile"], view.resolve)
    return Reservation(None, selected, result, tuple(flags))


def reservations(captured, evidence, chain):
    if chain is None:
        return Reservations(None, {})
    try:
        history = _history(captured.view, chain)
        if not history:
            return Reservations(f"no chain {chain} in the view", {})
        paths = None
        if history[0].shape == "record":
            datasets = {required(captured.view, ref) for item in history for group in item.groups
                        for ref in dataset_units(group.units)}
            datasets.update(d for e in evidence.values() for d in e.analysis.observed)
            paths = lineage(captured, datasets)
        return Reservations(None, {address: _at_spec(captured, address, e.analysis, history, paths)
                                   for address, e in evidence.items()})
    except (Unavailable, ScienceError) as error:
        return Reservations(f"reservation standing unavailable: {error}", {})
