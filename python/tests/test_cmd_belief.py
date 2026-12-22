from dataclasses import replace

import pytest

from science.commands.belief import handle
from science.config import ReadContext
from science.report import KeyVals
from helpers.commons import a_identity
from helpers.world import build_belief_world


def test_belief_renders_no_belief_with_its_reason_before_assessment(certified_work):
    report = handle(ReadContext.open(build_belief_world(certified_work)), proposition="proposition:p1")
    kv = next(b for b in report if isinstance(b, KeyVals))
    pairs = dict(kv.pairs)
    assert pairs["kind"] == "NoBelief"
    assert pairs["reason"] == "no-eligible-assessment"
    assert dict(report[-1].pairs)["standing unavailable"] == "no assessed key"


def test_belief_refuses_an_unknown_proposition(certified_work):
    from science.refusal import Refused
    with pytest.raises(Refused):
        handle(ReadContext.open(build_belief_world(certified_work)), proposition="proposition:nope")


def test_belief_performs_exactly_its_declared_reads():
    from science.loader import production_tree
    decl = next(d for d in production_tree() if d.name == "belief")
    assert set(decl.reads) == {"corpus-stored", "holdings", "epoch", "registry", "chain"}


def _belief(cfg, proposition):
    report = handle(ReadContext.open(cfg), proposition=proposition)
    blocks = {block.title: dict(block.pairs) for block in report if isinstance(block, KeyVals)}
    return blocks["answer"], blocks["acceptance"]


def test_belief_with_empty_accept_excludes_a_and_says_so(reopened):
    ids = a_identity(reopened.a)
    answer, acceptance = _belief(reopened.b, ids["proposition"])
    assert (answer["kind"], answer["reason"]) == ("NoBelief", "no-eligible-assessment")
    assert acceptance["policy"] == "science.accept.v1"
    assert acceptance["verifiers"] == reopened.b.world.world_id
    assert acceptance[f"pin {ids['corpus_id']}"] == (
        f"world {ids['world']}; source provider:https://remote.test/a; origin-confirmed; mounted")
    assert acceptance[f"excluded {ids['assessment']} ({ids['corpus_id']})"] == f"corpus {ids['corpus_id']}; world {ids['world']}"
    assert ReadContext.open(reopened.b).gather_inputs(ids["proposition"], key=ids["key"]).assessments == ()


def test_belief_with_accept_a_includes_a(reopened):
    """A's assessment is gathered and nothing is excluded. The answer stays `no-eligible-assessment`: A's
    assessment has no verification, so admission finds nothing eligible whatever the policy."""
    ids = a_identity(reopened.a)
    cfg = replace(reopened.b, accept=(ids["world"],))
    _, acceptance = _belief(cfg, ids["proposition"])
    assert acceptance["verifiers"] == ", ".join(sorted({reopened.b.world.world_id, ids["world"]}))
    assert acceptance["excluded"] == "none"
    assert not any(key.startswith("excluded ") for key in acceptance)
    (assessment,) = ReadContext.open(cfg).gather_inputs(ids["proposition"], key=ids["key"]).assessments
    assert assessment.proposition == ids["proposition"]


def test_belief_without_read_mounts_states_the_policy_too(certified_work):
    _, acceptance = _belief(build_belief_world(certified_work), "proposition:p1")
    assert acceptance["policy"] == "science.accept.v1" and acceptance["excluded"] == "none"


def test_target_keys_are_explicit_and_never_pool_evidence(certified_work):
    from decimal import Decimal
    from helpers.analysis import assess_target
    from science.refusal import Refused
    cfg = build_belief_world(certified_work)
    first_ref, first = assess_target(cfg, certified_work, reference=Decimal("0.5"))
    ctx = ReadContext.open(cfg)
    view = ctx.claim_view("proposition:p1")
    assert tuple(view.beliefs) == (first.key(),)
    assert ctx.evaluate("proposition:p1") == ctx.evaluate("proposition:p1", key=first.key())
    answer = dict(next(b for b in handle(ctx, proposition="proposition:p1") if isinstance(b, KeyVals)).pairs)
    assert answer["key"] == first.key()
    with pytest.raises(Refused) as invalid:
        ctx.evaluate("proposition:p1", key="no-such-key")
    assert invalid.value.refusal.code == "invalid-input"
    assert invalid.value.refusal.data["available_keys"] == [first.key()]
    second_ref, second = assess_target(cfg, certified_work, reference=Decimal("0"), outcome="refuted")
    assert first.key() != second.key()
    ctx = ReadContext.open(cfg)
    for ref, value in ((first_ref, first), (second_ref, second)):
        inputs = ctx.gather_inputs("proposition:p1", key=value.key())
        assert [a.identity() for a in inputs.assessments] == [value.identity()]
        answer = ctx.evaluate("proposition:p1", key=value.key())
        assert answer == ctx.claim_view("proposition:p1").beliefs[value.key()]
    with pytest.raises(Refused) as ambiguous:
        handle(ctx, proposition="proposition:p1")
    assert ambiguous.value.refusal.code == "multiple-assessed-propositions"
    assert ambiguous.value.refusal.data["available_keys"] == sorted((first.key(), second.key()))
    assert "--key" in ambiguous.value.refusal.data["remedy"]
    from beliefs import stored
    from beliefs.root import open_corpus
    from helpers.world import FIXTURE_AUTHORITY
    node = ctx.write_view().get(second_ref)
    correction = stored.retraction_node(title="withdraw second target", target=stored.NodeTarget(
        node.id, node.id, stored.stored_semantic_hash(node)), reason="authored-error",
        rationale="Withdraw the second assessed target.", grounds=("source:withdraw",), actor="fixture", event_token="second")
    open_corpus(cfg.write_root, authority=FIXTURE_AUTHORITY, profile=cfg.profile).retract(correction)
    ctx = ReadContext.open(cfg)
    assert tuple(ctx.claim_view("proposition:p1").beliefs) == (first.key(),)
    assert ctx.evaluate("proposition:p1") == ctx.evaluate("proposition:p1", key=first.key())
    with pytest.raises(Refused) as retracted:
        ctx.evaluate("proposition:p1", key=second.key())
    assert retracted.value.refusal.data["available_keys"] == [first.key()]

    from beliefs.permit import WritePermit
    from science.dispatch import Dispatcher
    from science.loader import production_tree, resolve_handlers
    from science.run_endpoint.research import ResearchAction

    action = ResearchAction({
        "campaign_id": "test", "member_id": "member", "conversation_id": "512b02da-ccbe-47cd-bd24-2a9d2f62c5f5",
        "commands": ["next", "run", "assess", "verify", "belief"], "proposition": "proposition:p1",
        "spec": "analysis-spec:fixture", "dataset": "dataset:fixture",
        "workflow": {"cores": 1, "entrypoint": "Snakefile", "targets": ["out"], "tree_digest": "sha256-tree:" + "a" * 64}
    }, WritePermit(frozenset(("act-report", "assessment", "decision", "hypothesis", "inclusion", "note", "project",
                              "question", "run", "task", "theme", "topic", "verification")),
                   frozenset(("run", "corpus-write"))))
    action.records["assessment"] = second_ref
    decls = production_tree()
    actor = Dispatcher(decls, resolve_handlers(decls), ctx, research=action)
    with pytest.raises(Refused) as unrelated:
        actor.invoke("belief", {"proposition": "proposition:p1"})
    assert unrelated.value.refusal.code == "allowance-scope" and action.belief_read is None


def test_no_assessment_does_not_invent_a_target_key(certified_work):
    from science.refusal import Refused
    ctx = ReadContext.open(build_belief_world(certified_work))
    assert dict(ctx.claim_view("proposition:p1").beliefs) == {}
    with pytest.raises(Refused) as caught:
        ctx.evaluate("proposition:p1", key="invented")
    assert caught.value.refusal.code == "invalid-input"
    assert caught.value.refusal.data["available_keys"] == []


def test_belief_explains_the_policy_the_kernel_read_when_the_registry_changes_mid_read(reopened, monkeypatch):
    """The explanation describes the predicate the kernel was given, not a registry re-read after it."""
    import science.commands.belief as command
    from science.sharing import SharingRegistry
    ids = a_identity(reopened.a)
    cfg = replace(reopened.b, accept=(ids["world"],))
    registry = SharingRegistry(cfg.sharing_root)
    lagging = replace(registry.pin(ids["corpus_id"]), state="admitted")
    select = command.select_answer

    def changed_after_the_kernel_read(view, key):
        registry.write_pin(lagging)
        return select(view, key)

    monkeypatch.setattr(command, "select_answer", changed_after_the_kernel_read)
    _, acceptance = _belief(cfg, ids["proposition"])
    assert acceptance[f"pin {ids['corpus_id']}"].endswith("origin-confirmed; mounted")
    assert acceptance["excluded"] == "none"
    # The next invocation reads the changed registry: the pin no longer vouches for A's assessment.
    _, later = _belief(cfg, ids["proposition"])
    assert f"pin {ids['corpus_id']}" not in later
    assert f"excluded {ids['assessment']} ({ids['corpus_id']})" in later


@pytest.mark.parametrize("relations,withdraw,state", [
    (("shared",), False, "shared-source"), (("unknown",), False, "independent"),
    (("disjoint",), False, "independent"), (("shared",), True, "independent"),
    (("shared", "disjoint"), False, "not-certified"),
])
def test_comparison_report_uses_only_keyed_evidence(certified_work, relations, withdraw, state, monkeypatch):
    from helpers.dataset_comparisons import paired
    from beliefs.belief import Belief
    ctx, prop, addresses, rows = paired(certified_work, relations=relations, withdraw=withdraw)
    view = ctx.claim_view(prop)
    key, = view.beliefs
    answer = view.beliefs[key]
    assert isinstance(answer, Belief) and answer.overlap[0].state == state
    full = handle(ctx, proposition=prop, key=key)
    assert full[-2].title == "acceptance" and full[-1].title == "evidence standing"
    from science import standing
    frozen = standing.capture(ctx, prop)
    altered = replace(view, beliefs={key: replace(answer, acceptance=None)})
    monkeypatch.setattr(standing, "capture", lambda *_: replace(frozen, claim=altered))
    report = handle(ctx, proposition=prop, key=key)
    assert report == (*full[:-2], full[-1])
    assert any(getattr(block, "title", "") == "dataset overlap" for block in report)
    text = str(report)
    pair = answer.overlap[0]
    for item in (pair.a, pair.b, *addresses, *relations, *(row.id for row in rows), state,
                 "measurement", "fixture", "matching-v1", "a" * 64, "report:repeat", "table 1",
                 "withdrawn" if withdraw else "active", "whole datasets", "participant"):
        assert item in text
    assert "Never look up" not in text
    expected = "yes" if len(rows) == 2 else "no"
    assert dict(report[3].pairs)["conflict"] == expected
    for block, verdict in zip(report[4:-1], pair.rows, strict=True):
        fields = dict(block.pairs)
        assert fields["assertion"] == verdict.row.id
        assert fields["conflict"] == expected
        assert fields["accepted holders"] == ", ".join(verdict.row.accepted_holders)
        assert fields["direct retractions"] == (", ".join(verdict.row.retractions) or "none")


def test_comparison_empty_preserves_answer_and_acceptance(certified_work, monkeypatch):
    from beliefs.belief import Refused
    from helpers.dataset_comparisons import paired

    ctx, prop, _, _ = paired(certified_work, relations=())
    view = ctx.claim_view(prop)
    (key, answer), = view.beliefs.items()
    assert answer.overlap == ()
    _, result, policy, evidence = handle(ctx, proposition=prop)
    assert result.title == "answer" and policy.title == "acceptance"
    refusal = Refused("stopped", answer.acceptance)
    from science import standing
    frozen = standing.capture(ctx, prop)
    monkeypatch.setattr(standing, "capture", lambda *_: replace(frozen, claim=replace(view, beliefs={key: refusal})))
    _, refused, unchanged, _ = handle(ctx, proposition=prop)
    assert dict(refused.pairs) == {"key": key, "kind": "Refused", "reason": "stopped"}
    assert unchanged == policy


@pytest.mark.parametrize("relations,score", [((), "-1"), (("shared",), "0")])
def test_contested_comparison_report_names_only_the_linked_refutations(certified_work, relations, score):
    from helpers.dataset_comparisons import paired

    ctx, prop, _, rows = paired(certified_work, relations=relations, outcomes=("refuted", "refuted", "supported"))
    (key,) = ctx.claim_view(prop).beliefs
    inputs = ctx.gather_inputs(prop, key=key)
    refutations = sorted(a.identity() for a in inputs.assessments if a.outcome == "refuted")
    assert len(refutations) == 2
    blocks = {b.title: dict(b.pairs) for b in handle(ctx, proposition=prop, key=key) if isinstance(b, KeyVals)}
    assert blocks["answer"]["value"] == score
    assert blocks["answer"]["belief_input_digest"] == inputs.closure().digest()
    if rows:
        pair = blocks["assessment pair 1"]
        assert [pair["first"], pair["second"]] == refutations
        assert pair["witnesses"] == blocks["comparison 1.1"]["assertion"] == rows[0].id
        assert "assessment pair 2" not in blocks
    else:
        assert set(blocks) == {"answer", "acceptance", "evidence standing"}


def test_research_chain(certified_work):
    from helpers.analysis import assess_target
    from science.commands.belief import belief_report
    from science.refusal import Refused

    cfg = build_belief_world(certified_work)
    address, assessment = assess_target(cfg, certified_work)
    ctx = ReadContext.open(cfg)
    prop = "proposition:p1"
    plain = handle(ctx, proposition=prop)
    keyed = belief_report(ctx, proposition=prop, key=assessment.key(), bound_key=assessment.key(), chain="hold-2")
    assert plain[:-1] == keyed[:-1]
    assert dict(plain[1].pairs)["key"] == assessment.key()
    assert plain[-1].title == "evidence standing"
    fields = dict(keyed[-1].pairs)
    assert "not admitted" in fields[address] and assessment.outcome in fields[address]
    assert "spec: no exposure recorded before" in fields[address]
    assert "run: no exposure recorded before" in fields[address]
    assert fields["reservation"] == "no chain hold-2 in the view"
    assert fields["note"] == "Exposure records are optional; no recorded exposure is not evidence that none happened."
    for chain in (None, "hold-2"):
        for key in (None, assessment.key()):
            with pytest.raises(Refused, match="allowance-scope"):
                belief_report(ctx, proposition=prop, key=key, bound_key="other", chain=chain)
    for chain in ("", "Bad", "aa_bb", "9invalid", "abc\n"):
        with pytest.raises(Refused, match="invalid-input"):
            handle(ctx, proposition=prop, chain=chain)
