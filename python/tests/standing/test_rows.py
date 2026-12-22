from dataclasses import replace

import pytest
from beliefs import stored, creation
from beliefs.belief import NoBelief, Refused, NotReached, Reached
from beliefs.root import open_corpus
from helpers.dataset_comparisons import paired
from helpers.world import FIXTURE_AUTHORITY, build_belief_world
from helpers.analysis import assess_target
from science import acceptance
from science.config import ReadContext
from science.standing._order import Order
from science.standing import Unavailable, capture, record_row, rows


def test_empty_claim_reasons(certified_work):
    ctx = ReadContext.open(build_belief_world(certified_work))
    result = capture(ctx, "proposition:p1")
    with pytest.raises(Unavailable, match="no assessed key"):
        rows(result, None)
    for reason in ("unavailable-corpus-absent", "facet-payload-refused", "consulted-contracts-disagree"):
        answer = NoBelief(reason) if reason.startswith("unavailable") else Refused(reason)
        failed = replace(result, claim=replace(result.claim, claim_answer=answer))
        with pytest.raises(Unavailable, match=reason):
            rows(failed, None)


def test_untracked_history_is_unavailable(certified_work):
    ctx, prop, _, _ = paired(certified_work, outcomes=("inconclusive", "supported"))
    result = capture(ReadContext.open(ctx.config), prop)
    key, = result.claim.beliefs
    # Isolate admission from order refusal on this raw assessment fixture.
    history = creation.CreationOrder((creation.CorpusOrder(result.view.corpus_id, "g", "t", ()),))
    checked = replace(result, order=Order(result.view, history))
    first, second = rows(checked, key)
    assert first.assessment.outcome == "inconclusive"
    assert first.reason is second.reason is None and first.reached
    before = replace(checked.claim, admissions={key: NotReached()})
    assert not rows(replace(checked, claim=before), key)[0].reached
    wrong = replace(checked.claim, admissions={key: Reached(frozenset())})
    with pytest.raises(Unavailable, match="admission disagrees"):
        rows(replace(checked, claim=wrong), key)
    with pytest.raises(Unavailable, match="history-violated"):
        rows(result, key)


def test_membership_by_address(certified_work, monkeypatch):
    prop = "proposition:p1"
    cfg = build_belief_world(certified_work)
    address, value = assess_target(cfg, certified_work)
    ctx = ReadContext.open(cfg)
    node = ctx.write_view().get(address)
    writer = open_corpus(cfg.write_root, authority=FIXTURE_AUTHORITY, profile=cfg.profile)
    twin = writer.add(stored.assessment_node("twin", title="Same value", spec=value.spec,
                      run=stored.typed_ref("run", value.run), proposition=prop, outcome=value.outcome,
                      interpretation_rule=value.interpretation_rule, target=value.target,
                      estimates=value.estimates, uncertainty=value.uncertainty, curves=value.curves))
    key = value.key()
    original = acceptance.policy(ctx)
    for excluded in (set(), {node.id}, {twin.id}, {node.id, twin.id}):
        monkeypatch.setattr(acceptance, "policy",
                            lambda _: replace(original, counts=lambda cid, ref: ref not in excluded))
        result = capture(ReadContext.open(ctx.config), prop)
        listed = rows(result, key) if result.claim.beliefs else ()
        assert {r.address for r in listed} == {node.id, twin.id} - excluded
        assert all(r.reason.startswith("not-admitted-verification-state") and r.reached for r in listed)
        for address in excluded:
            with pytest.raises(Unavailable, match="excluded by acceptance"):
                record_row(result, result.view.get(address))
    monkeypatch.setattr(acceptance, "policy", lambda _: original)
    for ref in (node.id, twin.id):
        current = writer.read_view.get(ref)
        withdrawn = writer.retract(stored.retraction_node(title="Withdraw", target=stored.NodeTarget(
            ref, ref, stored.stored_semantic_hash(current)), reason="authored-error", rationale="Correction",
            grounds=("source:review",), actor="fixture", event_token=f"withdraw{len(ref)}"))
        result = capture(ReadContext.open(ctx.config), prop)
        with pytest.raises(Unavailable, match="retracted"):
            record_row(result, current)
        if ref == node.id:
            assert record_row(result, twin).address == twin.id
    assert not result.claim.beliefs
    writer.retract(stored.retraction_node(title="Restore", target=stored.NodeTarget(
        withdrawn.id, withdrawn.id, stored.stored_semantic_hash(withdrawn)), reason="authored-error",
        rationale="Withdrawn in error", grounds=("source:review",), actor="fixture", event_token="restore"))
    assert record_row(capture(ReadContext.open(cfg), prop), twin).address == twin.id
