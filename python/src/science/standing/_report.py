"""Present evidence without changing the belief answer or the stored record."""

from beliefs import stored
from beliefs.errors import ScienceError
from nodes.core.errors import NodesError

from science.refusal import Refused
from science.report import KeyVals
from ._capture import Unavailable, capture
from ._exposure import exposure
from ._reservation import reservations
from ._rows import record_row, rows

_NOTE = ("note", "Exposure records are optional; no recorded exposure is not evidence that none happened.")
_FAILURES = (Unavailable, ScienceError, NodesError, OSError, Refused)


def evaluate(captured, selected, chain=None):
    evidence = exposure(captured, selected)
    return evidence, reservations(captured, evidence.by_address, chain)


def _standing(result):
    parts = [result.label, f"{result.total} events"]
    if result.uncertain_lineage:
        parts.append("conflicting or incomplete lineage")
    for witness in result.witnesses:
        event = witness.event
        props = ", ".join(event.propositions) or "none"
        details = ", ".join(witness.details)
        parts.append(f"{event.id} ({event.channel}, observed {event.observed_at}, propositions {props}, "
                     f"{witness.reason}, {details})")
    return " | ".join(parts)


def _reservation(result):
    if result.reason:
        parts = [result.reason]
    else:
        item, covered = result.assignment, result.coverage
        label = covered.label
        if label in ("mixed", "partly covered"):
            label += f" ({', '.join(covered.roles)}, {covered.full}/{covered.total} covered)"
        if covered.contains:
            label += f", contains {', '.join(covered.contains)}"
        parts = [f"{label} under {item.id} (assigned {item.assigned_at})"]
    parts.extend(f"flagged by {ref}" for ref in result.flags)
    return " | ".join(parts)


def _coverage(order, evidence):
    parts = ["order read for " + ", ".join(order.read)]
    parts.extend(f"{c.corpus_id} order unavailable: {c.reason}" for c in order.refused)
    parts.append(f"{evidence.unrelated} unrelated exposing events")
    parts.append(f"{evidence.outside} of those with units outside the contract")
    parts.extend(f"{sort}: {count}" for sort, count in evidence.outside_counts.items())
    return " | ".join(parts)


def _belief_pairs(captured, key, chain):
    selected = rows(captured, key)
    evidence, held = evaluate(captured, selected, chain)
    for row in selected:
        result = evidence.by_address[row.address]
        admission = f"not admitted ({row.reason})" if row.reason else "admitted"
        if not row.reached:
            admission += " (recomputed only, evaluation did not reach admission)"
        fields = [row.assessment.outcome, admission,
                  f"spec: {_standing(result.spec)}", f"run: {_standing(result.run)}"]
        if row.address in held.by_address:
            fields.append(f"reservation: {_reservation(held.by_address[row.address])}")
        yield row.address, " | ".join(fields)
    if held.message:
        yield "reservation", held.message
    yield "coverage", _coverage(captured.order, evidence)


def belief_block(captured, key, chain) -> KeyVals:
    try:
        pairs = tuple(_belief_pairs(captured, key, chain))
    except _FAILURES as error:
        pairs = (("standing unavailable", str(error)),)
    return KeyVals("evidence standing", (*pairs, _NOTE))


def assessment_pairs(ctx, node):
    try:
        targets = [r.target for r in node.relations if r.predicate == stored.ASSESSES]
        if len(targets) != 1:
            raise Unavailable("expected one assessed proposition")
        captured = capture(ctx, targets[0], for_record=True)
        row = record_row(captured, node)
        result = exposure(captured, (row,)).by_address[row.address]
        return ("spec", _standing(result.spec)), ("run", _standing(result.run)), _NOTE
    except _FAILURES as error:
        return ("standing unavailable", str(error)), _NOTE
