"""Compare each explicit member separately, preserving unknown scope."""

from dataclasses import dataclass

from beliefs.reservation import IntervalUnit, RecordUnit, TermUnit
from beliefs.restriction import TermRestriction, TimeIntervalRestriction, UnionRestriction, compare_scopes


def members(value):
    return value.members if isinstance(value, UnionRestriction) else (value,)


def explicit(restrictions, kind):
    for dimension, value in restrictions.items():
        for part in members(value):
            if isinstance(part, kind):
                yield dimension, part


def compare(profile, dimension, left, right):
    return compare_scopes({dimension: left}, {dimension: right}, profile).verdict


def covers(unit, restrictions, profile):
    """Later readout needs literal term coverage, not inferred membership."""
    if isinstance(unit, TermUnit):
        return any((unit.sort, unit.term) == (part.sort, part.term)
                   for _, part in explicit(restrictions, TermRestriction))
    value = TimeIntervalRestriction(unit.start, unit.end)
    return any(compare(profile, dim, value, part) in ("equal", "narrower")
               for dim, part in explicit(restrictions, TimeIntervalRestriction))


@dataclass(frozen=True)
class Pair:
    dimension: str | None
    reason: str
    timed: bool = False


@dataclass(frozen=True)
class Comparison:
    pairs: tuple[Pair, ...]
    outside: frozenset[str]

    @property
    def veto(self):
        times = [p.reason for p in self.pairs if p.timed]
        return bool(times) and all(t == "disjoint" for t in times)

    @property
    def demonstrated(self):
        return any(p.reason in ("equal", "narrower", "broader") or (p.timed and p.reason == "overlapping")
                   for p in self.pairs)

    @property
    def possible(self):
        return any(p.reason not in ("equal", "narrower", "broader", "overlapping", "disjoint")
                   for p in self.pairs)


def _dimensions(profile, unit):
    for dim in profile.dimensions.values():
        if dim.placement != "applicability" or dim.restriction is None:
            continue
        form = dim.restriction
        if form.form == "union":
            form = form.of
        if isinstance(unit, IntervalUnit):
            if form.form == "time-interval":
                yield dim
        elif form.form == "term" and form.sort == unit.sort:
            yield dim


def compare_units(profile, operator, restrictions, units):
    pairs, outside = [], set()
    for unit in units:
        if isinstance(unit, RecordUnit):
            continue
        timed = isinstance(unit, IntervalUnit)
        sort = "intervals" if timed else unit.sort
        dimensions = list(_dimensions(profile, unit))
        if not dimensions:
            if timed or sort not in profile.sorts:
                outside.add(sort)
            else:
                pairs.append(Pair(None, f"contract has no {sort} dimension"))
            continue
        value = TimeIntervalRestriction(unit.start, unit.end) if timed else TermRestriction(sort, unit.term)
        for dim in dimensions:
            key = dim.term
            if operator not in dim.applies_to:
                pairs.append(Pair(key, f"no applicable {sort} dimension for this claim"))
            elif key not in restrictions:
                pairs.append(Pair(key, f"spec unrestricted on {sort}"))
            else:
                for part in members(restrictions[key]):
                    if isinstance(part, type(value)):
                        pairs.append(Pair(key, compare(profile, key, value, part), timed))
    return Comparison(tuple(pairs), frozenset(outside))
