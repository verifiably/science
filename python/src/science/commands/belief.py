"""belief: evaluate science.belief.v1 over one proposition, under the reader's accept policy, which the
report explains."""
from __future__ import annotations

from beliefs.belief import Belief, NoBelief
from beliefs.overlap import PairOverlap

from science import standing
from science.reservation import require_chain
from science.acceptance import explain
from science.closure import select_answer
from science.report import Heading, KeyVals, Report


def _overlap_report(comparisons: tuple[PairOverlap, ...]) -> Report:
    """Render only the selected answer. Each assertion describes one unit."""
    blocks = [KeyVals("dataset overlap", (
        ("scope", "These comparisons cover whole datasets."),
        ("interpretation", "A measurement match alone establishes neither a participant match nor a count of shared people."),
    ))]
    for number, pair in enumerate(comparisons, start=1):
        blocks.append(KeyVals(f"assessment pair {number}", (
            ("first", pair.a), ("second", pair.b),
            ("lineage", pair.certification.state),
            ("findings", ", ".join(pair.certification.findings) or "none"),
            ("effective", pair.state), ("conflict", "yes" if pair.conflict else "no"),
            ("witnesses", ", ".join(pair.witnesses) or "none"),
        )))
        for index, verdict in enumerate(pair.rows, start=1):
            row = verdict.row
            assertion = row.assertion
            evidence = assertion.evidence
            blocks.append(KeyVals(f"comparison {number}.{index}", (
                ("assertion", row.id), ("left", assertion.left), ("right", assertion.right),
                ("unit", assertion.unit), ("relation", assertion.relation), ("basis", assertion.basis),
                ("issuer", assertion.recorded_by), ("method", evidence.method),
                ("evidence", evidence.locator), ("span", evidence.span), ("sha256", evidence.sha256),
                ("status", row.status), ("conflict", "yes" if verdict.conflict else "no"),
                ("accepted holders", ", ".join(row.accepted_holders)),
                ("direct retractions", ", ".join(row.retractions) or "none"),
            )))
    return tuple(blocks)


def handle(ctx, *, proposition, key=None, chain=None) -> Report:
    return belief_report(ctx, proposition=proposition, key=key, chain=chain)


def belief_report(ctx, *, proposition, key=None, chain=None, bound_key=None) -> Report:
    ctx.mount_holding(proposition)  # refuses an absent proposition or differing copies
    from science.refusal import Refusal, Refused
    if bound_key is not None and key is not None and key != bound_key:
        raise Refused(Refusal("allowance-scope", "Explicit key differs from the bound assessment"))
    if chain is not None:
        require_chain(chain)
    captured = standing.capture(ctx, proposition)
    selected, answer = select_answer(captured.claim, key)
    if bound_key is not None and selected != bound_key:
        raise Refused(Refusal("allowance-scope", "Selected key differs from the bound assessment"))
    if isinstance(answer, Belief):
        pairs = (("kind", "Belief"), ("value", str(answer.value)),
                 ("belief_input_digest", answer.belief_input_digest),
                 ("policy_binding", f"{answer.policy_binding.rule} {answer.policy_binding.implementation}"))
    elif isinstance(answer, NoBelief):
        pairs = (("kind", "NoBelief"), ("reason", answer.reason), ("detail", answer.detail))
    else:
        pairs = (("kind", "Refused"), ("reason", answer.reason))
    if selected is not None:
        pairs = (("key", selected), *pairs)
    report = (Heading(f"Belief: {proposition}"), KeyVals("answer", pairs))
    if isinstance(answer, Belief) and answer.overlap:
        report = (*report, *_overlap_report(answer.overlap))
    if answer.acceptance is not None:
        policy = explain(answer.acceptance, ctx.acceptance_inputs(),
                         lambda address: tuple(m.corpus_id for m in ctx.session_mounts() if m.view.holds(address)))
        report = (*report, KeyVals("acceptance", policy))
    return (*report, standing.belief_block(captured, selected, chain))
