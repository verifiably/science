"""One event inventory, evaluated separately at declaration and execution."""

from collections import Counter
from dataclasses import dataclass
from functools import cache

from beliefs import stored
from beliefs.errors import ScienceError
from beliefs.reservation import ExposureEvent, RecordUnit, exposure_events
from beliefs.spec import FrozenSpec

from ._capture import Capture, Unavailable
from ._lineage import dataset_references, dataset_units, lineage, required
from ._rows import Row
from ._units import compare_units, covers


_PRIOR = "after recorded exposure"
_UNORDERED = "order not established"
_POSSIBLE = "overlap not established"
_NONE = "no exposure recorded before"


@dataclass(frozen=True)
class RunCoverage:
    datasets: set[str]
    restrictions: dict


@dataclass(frozen=True)
class Witness:
    event: ExposureEvent
    reason: str
    details: tuple[str, ...]


@dataclass(frozen=True)
class Standing:
    label: str
    total: int
    witnesses: tuple[Witness, ...]
    uncertain_lineage: bool


@dataclass(frozen=True)
class Analysis:
    address: str
    spec: FrozenSpec
    observed: tuple[str, ...]


@dataclass(frozen=True)
class Evidence:
    analysis: Analysis
    spec: Standing
    run: Standing


@dataclass(frozen=True)
class Exposure:
    by_address: dict[str, Evidence]
    unrelated: int
    outside: int
    outside_counts: dict[str, int]


def later_readout(record, event, refs, runs, before, profile):
    if not runs or not before(record, event.id):
        return False
    if any(run != record and not before(record, run) for run in runs):
        return False
    if not all(any(ref in coverage.datasets for coverage in runs.values()) for ref in refs):
        return False
    return all(any(covers(unit, coverage.restrictions, profile) for coverage in runs.values())
               for unit in event.units if not isinstance(unit, RecordUnit))


def reduce_events(witnesses, uncertain):
    reasons = {w.reason for w in witnesses}
    if uncertain:
        reasons.add(_UNORDERED)
    label = next((reason for reason in (_PRIOR, _UNORDERED, _POSSIBLE) if reason in reasons), _NONE)
    ordered = sorted(witnesses, key=lambda w: w.event.id)
    return Standing(label, len(ordered), tuple(ordered[:5]), uncertain)


def _analysis(view, profile, row):
    ref = stored.typed_ref("analysis-spec", row.assessment.spec)
    spec = stored.analysis_spec_value(view.get(required(view, ref)), profile=profile)
    observed = tuple(required(view, i.dataset) for i in spec.input_roles if i.role == stored.OBSERVES)
    return Analysis(ref, spec, observed)


def _coverage(view, profile, run):
    node = view.get(run)
    datasets = {view.resolve(ref) for role in (*stored.INPUT_ROLES, stored.PRODUCES)
                for ref in stored.inputs_of(node, role) if ref.startswith("dataset:")}
    restrictions = {}
    spec = stored.run_spec(node)
    if spec:
        ref = stored.typed_ref("analysis-spec", spec)
        if view.holds(ref):
            restrictions = stored.analysis_spec_value(view.get(ref), profile=profile).applicability.restrictions()
    return RunCoverage(datasets, restrictions)


def _cited(event, view, coverage):
    runs = {}
    for ref in event.kernel_evidence():
        if ref.startswith("run:"):
            run = view.resolve(ref)
            if not run or not view.holds(run):
                return {}
            runs[run] = coverage(run)
    return runs


def _witness(record, event, refs, runs, before, profile, demonstrated, details):
    if later_readout(record, event, refs, runs, before, profile):
        return None
    if demonstrated:
        return Witness(event, _PRIOR if before(event.id, record) else _UNORDERED, details)
    return Witness(event, _POSSIBLE, details)


def exposure(captured: Capture, selected: tuple[Row, ...]) -> Exposure:
    view = captured.view
    profile = captured.arguments["profile"]
    before = captured.order.before

    @cache
    def coverage(run):
        return _coverage(view, profile, run)

    @cache
    def resolve(ref):
        return required(view, ref)

    try:
        events = {e.id: e for e in exposure_events(view) if e.effect == "exposing"}
    except ScienceError as error:
        raise Unavailable(str(error)) from error

    analyses = {r.address: _analysis(view, profile, r) for r in selected}
    datasets = {ref for a in analyses.values() for ref in a.observed}
    for event in events.values():
        datasets.update(resolve(ref) for ref in (*event.subjects, *dataset_units(event.units))
                        if ref.startswith("dataset:"))
    paths = lineage(captured, datasets)
    references = {e.id: dataset_references(e, paths, resolve) for e in events.values()}
    unrelated = set(events)
    outside = {}
    results = {}
    for row in selected:
        analysis = analyses[row.address]
        spec = analysis.spec
        operator = profile.operator(spec.estimand.operator).term
        records = (analysis.address, resolve(stored.typed_ref("run", row.assessment.run)))
        witnesses = {ref: [] for ref in records}
        uncertain = any(paths.uncertain(d) for d in analysis.observed)
        for event in events.values():
            units = compare_units(profile, operator, spec.applicability.restrictions(), event.units)
            if units.outside:
                outside[event.id] = units.outside
            refs = references[event.id]
            matching = {d for d in refs if any(paths.related(d, root) for root in analysis.observed)}
            demonstrated = bool(matching) or units.demonstrated
            if units.veto or not (demonstrated or units.possible):
                continue
            unrelated.discard(event.id)
            details = tuple(sorted(matching)) + tuple(f"{p.dimension}: {p.reason}" if p.dimension else p.reason
                                                      for p in units.pairs)
            runs = _cited(event, view, coverage)
            for record in records:
                witness = _witness(record, event, refs, runs, before, profile, demonstrated, details)
                if witness:
                    witnesses[record].append(witness)
        results[row.address] = Evidence(analysis, *(reduce_events(witnesses[r], uncertain) for r in records))
    missed = unrelated.intersection(outside)
    counts = Counter(sort for event in missed for sort in outside[event])
    return Exposure(results, len(unrelated), len(missed), dict(sorted(counts.items())))
