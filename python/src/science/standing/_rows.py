"""Reconcile keyed kernel values with their actual stored addresses."""

from collections import Counter
from dataclasses import dataclass

from beliefs import stored
from beliefs.admission import AdmissionRefused, admit
from beliefs.belief import NoBelief, Reached, Refused
from beliefs.closure import RETRACTION_UPHELD
from beliefs.errors import InputOutsideCorpus, ScienceError
from beliefs.record import AssessmentValue
from beliefs.world.view import WorldReadView

from science import closure
from ._capture import Capture, Unavailable


@dataclass(frozen=True)
class Row:
    address: str
    assessment: AssessmentValue
    reason: str | None
    reached: bool


def _accepted(captured, address):
    view = captured.view
    if isinstance(view, WorldReadView):
        holders = set(view.holders_of(address)).intersection(view.captured())
    else:
        holders = (view.corpus_id,)
    return any(captured.arguments["acceptance"].counts(cid, address) for cid in holders)


def _gather(captured, key):
    try:
        inputs = closure.gather_inputs(captured.view, captured.claim.proposition, key=key, **captured.arguments)
    except InputOutsideCorpus as error:
        raise Unavailable(f"input-outside-corpus: {error}") from error
    except ScienceError as error:
        answer = captured.claim.beliefs.get(key, captured.claim.claim_answer)
        raise Unavailable(answer.reason if isinstance(answer, (NoBelief, Refused)) else str(error)) from error
    if inputs.absent:
        raise Unavailable("unavailable-corpus-absent")
    return inputs


def _subtracted(view, inputs):
    for ref, state in inputs.retractions.found:
        if state == RETRACTION_UPHELD:
            target = view.get(ref).facets[stored.RETRACTION_FACET]["target"]
            if target["arm"] == "node":
                yield target["resolved"]


def _addresses(captured, inputs):
    view = captured.view
    wanted = view.resolve(inputs.proposition) or inputs.proposition
    subtracted = set(_subtracted(view, inputs))
    for node in view.iter_stored():
        if node.kind != "assessment" or node.id in subtracted or not _accepted(captured, node.id):
            continue
        if not any(r.predicate == stored.ASSESSES and (view.resolve(r.target) or r.target) == wanted
                   for r in node.relations):
            continue
        value = stored.assessment_value(node, profile=captured.arguments["profile"])
        if value.key() == inputs.key:
            yield node.id, value


def rows(captured: Capture, key: str | None) -> tuple[Row, ...]:
    if key is None:
        answer = captured.claim.claim_answer
        if isinstance(answer, NoBelief) and answer.reason == "no-eligible-assessment":
            raise Unavailable("no assessed key")
        raise Unavailable(answer.reason)
    inputs = _gather(captured, key)
    if captured.failure:
        raise Unavailable(captured.failure)
    if not captured.order.read:
        raise Unavailable(", ".join(f"{c.corpus_id}: {c.reason}" for c in captured.order.refused))
    addressed = sorted(_addresses(captured, inputs))
    expected = Counter((a.identity(), a.facet_digest()) for a in inputs.assessments)
    if Counter((a.identity(), a.facet_digest()) for _, a in addressed) != expected:
        raise Unavailable("assessment membership disagrees with gathered inputs")
    gate = captured.claim.admissions[key]
    result = []
    for address, a in addressed:
        verdict = admit(a, inputs.runs[a.run], captured.arguments["observations"],
                        inputs.verifications, inputs.dependencies)
        reason = verdict.reason if isinstance(verdict, AdmissionRefused) else None
        result.append(Row(address, a, reason, isinstance(gate, Reached)))
    if isinstance(gate, Reached) and gate.admitted != {r.assessment.identity() for r in result if r.reason is None}:
        raise Unavailable("recomputed admission disagrees with evaluation")
    return tuple(result)


def record_row(captured: Capture, node) -> Row:
    if not captured.view.holds(node.id) or captured.view.get(node.id) != node:
        raise Unavailable("assessment differs from the captured view")
    if not _accepted(captured, node.id):
        raise Unavailable("excluded by acceptance")
    # The kernel visits subtracted assessments for every key, including an
    # empty one. Check retraction before decoding a possibly withdrawn facet.
    if node.id in _subtracted(captured.view, _gather(captured, "")):
        raise Unavailable("retracted")
    value = stored.assessment_value(node, profile=captured.arguments["profile"])
    key = value.key() if captured.claim.beliefs else None
    if key is not None and key not in captured.claim.beliefs:
        raise Unavailable("assessment absent from evaluated keys")
    for row in rows(captured, key):
        if row.address == node.id:
            return row
    raise Unavailable("assessment absent from gathered inputs")
