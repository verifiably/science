"""include: the ordered refusals, the one pair address, withdrawal and repair, through the
production dispatcher."""
from dataclasses import replace

import pytest
from beliefs.coordination import coordination_revision, inclusion_address
from beliefs.corpus import CoordinationResolver, ReadView

from helpers.world import build_shared_view_world, coordination_content, fork_view, kernel_writer, open_rig
from science.refusal import Refused
from test_shared_views_walk import act_count

NAMES = ("project-select", "include", "views", "revise", "question", "task")
SHARED = frozenset({"question", "hypothesis", "topic", "theme"})


def query(*addresses, empty=False):
    clauses = [] if empty else [{"all": [{"addresses": list(addresses)}]}]
    return {"version": "science.view-query.v1", "clauses": clauses}


def mint(writer, kind, name, q, *, project=None):
    node = writer.mint_coordination(kind, project=project, content=coordination_content(kind, name=name, query=q))
    return coordination_revision(node, shared_view_kinds=SHARED).address


@pytest.fixture()
def world(certified_work):
    """P selects p-a; E is an empty question; S selects p-a; R is refused; T is a task under P."""
    ab, b_only = build_shared_view_world(certified_work)
    writer = kernel_writer(ab)
    p = mint(writer, "project", "health", query("proposition:p-a"))
    e = mint(writer, "question", "empty", query(empty=True))
    s = mint(writer, "question", "with a subject", query("proposition:p-a"))
    r = mint(writer, "question", "refused", query("proposition:never-held"))
    task = writer.mint_coordination("task", project=p, content=coordination_content("task", status="open", depends=[]))
    t = coordination_revision(task, shared_view_kinds=SHARED).address
    return dict(ab=ab, b_only=b_only, writer=writer, p=p, e=e, s=s, r=r, t=t)


def refused(d, inputs, code="invalid-input", **kwargs):
    cfg = d._ctx.config
    before = stored(cfg), act_count(d, cfg)
    with pytest.raises(Refused) as caught:
        d.invoke("include", inputs, **kwargs)
    assert caught.value.refusal.code == code, caught.value.refusal
    assert (stored(cfg), act_count(d, cfg)) == before
    return caught.value.refusal


def stored(cfg):
    return sorted(node.id for root in cfg.world.corpus_roots for node in ReadView.opened_at(root).iter_stored())


def pair_tips(ctx, project, view):
    return ctx.coordination().tips(inclusion_address(project, view))


def test_an_empty_view_is_included_once_at_its_pair_address(world):
    with open_rig(world["ab"], NAMES) as (d, ctx):
        d.invoke("project-select", {"target": str(world["p"])})
        out = d.invoke("include", {"address": str(world["e"])})
        (tip,) = pair_tips(ctx, world["p"], world["e"])
        facet = tip.node.facets["coordination"]
        assert out.text.count("[inclusion]") == 1 and tip.node.id in out.text
        assert (facet["target"], facet["status"], tip.node.title, tip.node.body) == (
            str(world["e"]), "included", "empty", "")
        assert d.invoke("views", {}).text.count(str(world["e"])) == 1


def test_the_checks_run_in_order_and_each_refusal_writes_nothing(world):
    with open_rig(world["ab"], NAMES) as (d, ctx):
        # 1. a selection, before anything about the address is examined
        assert refused(d, {"address": "not-an-address"}, "no-current-project")
        d.invoke("project-select", {"target": str(world["p"])})
        # 2. the target
        pinned = f"{world['e']}@{ctx.coordination().resolve(world['e']).uid}"
        for address in (pinned, str(world["p"]), "coord:" + "9" * 32):
            refused(d, {"address": address})
        scoped = refused(d, {"address": str(world["t"])})
        assert scoped.data["reason"] == "target-scoped" and "is a project-scoped task." in scoped.message
        unresolved = refused(d, {"address": f"{world['p']}/{'9' * 32}"})
        assert unresolved.data["reason"] == "target-scoped" and "is a project-scoped address." in unresolved.message
        fork_view(ctx, world["s"])
        divergent = refused(d, {"address": str(world["s"])}, "kernel-refused")
        assert divergent.data["reason"] == "divergent-view" and len(divergent.data["tips"]) == 2
        # 4. the subject: refused query, then a complete nonempty selection
        unknown = refused(d, {"address": str(world["r"])})
        assert unknown.data["reason"] == "subject-unknown"
        subject = mint(world["writer"], "question", "nonempty", query("proposition:p-a", "proposition:p-b"))
        nonempty = refused(d, {"address": str(subject)})
        assert nonempty.data["reason"] == "subject-not-empty" and nonempty.data["count"] == 2
        assert nonempty.data["sample"] == ["proposition:p-a", "proposition:p-b"]
        # 3. nothing to change outranks the subject
        d.invoke("include", {"address": str(world["e"])})
        existing = refused(d, {"address": str(world["e"])})
        assert existing.data["reason"] == "unchanged" and existing.data["existing"]["status"] == "included"
        fork_view(ctx, world["e"])
        divergent = refused(d, {"address": str(world["e"])}, "kernel-refused")
        assert divergent.data["reason"] == "divergent-view" and len(divergent.data["tips"]) == 2


def test_an_incomplete_capture_never_permits_an_inclusion_even_with_a_witness(world):
    b_writer = kernel_writer(world["b_only"])
    project = mint(b_writer, "project", "in B", query("proposition:p-b"))
    empty = mint(b_writer, "question", "empty in B", query(empty=True))
    witnessed = mint(b_writer, "question", "selects p-b", query("proposition:p-b"))
    with open_rig(world["b_only"], NAMES) as (d, _):
        d.invoke("project-select", {"target": str(project)})
        for view in (empty, witnessed):
            refusal = refused(d, {"address": str(view)})
            assert refusal.data["reason"] == "subject-unknown" and refusal.data["absent"]


def test_withdrawing_a_scoped_target_refuses_without_resolving_it(world, monkeypatch):
    with open_rig(world["ab"], NAMES) as (d, _):
        d.invoke("project-select", {"target": str(world["p"])})

        def unexpected_lookup(resolver, address):
            pytest.fail(f"withdrawal tried to resolve {address}")

        monkeypatch.setattr(CoordinationResolver, "tips", unexpected_lookup)
        refusal = refused(d, {"address": str(world["t"]), "withdraw": True})
        assert refusal.data["reason"] == "target-scoped" and "is a project-scoped address." in refusal.message


def test_a_refused_capture_still_answers_the_earlier_refusals(world):
    from beliefs.corpus import _operation_lock_for
    with open_rig(world["ab"], NAMES) as (d, ctx):
        d.invoke("project-select", {"target": str(world["p"])})
        d.invoke("include", {"address": str(world["e"])})
        with _operation_lock_for(world["ab"].world.corpus_roots[1]):
            assert refused(d, {"address": str(world["e"])}).data["reason"] == "unchanged"
            assert refused(d, {"address": str(world["p"])}).data["reason"] == "target-project"
            unknown = refused(d, {"address": str(world["s"])})
        assert unknown.data["reason"] == "subject-unknown" and "bound read was refused" in unknown.message


def test_replay_returns_the_one_record_and_a_new_invocation_refuses(world):
    with open_rig(world["ab"], NAMES) as (d, ctx):
        d.invoke("project-select", {"target": str(world["p"])})
        first = d.invoke("include", {"address": str(world["e"])}, invocation_id="INC00001")
        again = d.invoke("include", {"address": str(world["e"])}, invocation_id="INC00001")
        assert again.text == first.text and len(pair_tips(ctx, world["p"], world["e"])) == 1
        refused(d, {"address": str(world["e"])}, invocation_id="INC00002")


def test_withdrawal_reinstatement_and_withdrawal_after_the_target_is_gone(world):
    b_writer = kernel_writer(world["b_only"])
    remote = mint(b_writer, "question", "held in B", query(empty=True))
    a_only = replace(world["ab"], world=replace(world["ab"].world, corpus_roots=(world["ab"].write_root,)))
    with open_rig(world["ab"], NAMES) as (d, ctx):
        d.invoke("project-select", {"target": str(world["p"])})
        assert refused(d, {"address": str(world["e"]), "withdraw": True}).data["reason"] == "no-inclusion"
        d.invoke("include", {"address": str(world["e"])})
        d.invoke("include", {"address": str(world["e"]), "withdraw": True})
        assert refused(d, {"address": str(world["e"]), "withdraw": True}).data["reason"] == "unchanged"
        d.invoke("include", {"address": str(world["e"])})  # reinstated by a revision back to included
        (tip,) = pair_tips(ctx, world["p"], world["e"])
        assert tip.node.facets["coordination"]["status"] == "included" and len(tip.predecessors) == 1
        d.invoke("include", {"address": str(remote)})
    with open_rig(a_only, NAMES) as (d, ctx):
        d.invoke("project-select", {"target": str(world["p"])})
        assert ctx.coordination().resolve(remote) is None
        d.invoke("include", {"address": str(remote), "withdraw": True})
        (tip,) = pair_tips(ctx, world["p"], remote)
        assert tip.node.facets["coordination"]["status"] == "withdrawn" and tip.node.title == "held in B"


@pytest.mark.parametrize("withdraw", [False, True])
def test_a_forked_inclusion_repairs_even_when_its_tips_agree(world, withdraw):
    with open_rig(world["ab"], NAMES) as (d, ctx):
        d.invoke("project-select", {"target": str(world["p"])})
        d.invoke("include", {"address": str(world["e"])})
        fork_view(ctx, inclusion_address(world["p"], world["e"]), name="empty")
        assert len(pair_tips(ctx, world["p"], world["e"])) == 2
        assert "(inclusion divergent)" in d.invoke("views", {}).text
        d.invoke("include", {"address": str(world["e"]), "withdraw": withdraw})
        (tip,) = pair_tips(ctx, world["p"], world["e"])
    assert tip.node.facets["coordination"]["status"] == ("withdrawn" if withdraw else "included")
    assert len(tip.predecessors) == 2


def test_an_inclusion_lapses_when_the_view_gains_a_subject_and_applies_again_when_it_loses_it(world):
    with open_rig(world["ab"], NAMES) as (d, ctx):
        d.invoke("project-select", {"target": str(world["p"])})
        d.invoke("include", {"address": str(world["e"])})
        d.invoke("revise", {"address": str(world["e"]), "query": '{"version": "science.view-query.v1", "clauses": '
                                                             '[{"all": [{"addresses": ["proposition:p-b"]}]}]}'})
        lapsed = d.invoke("views", {}).text
        assert "lapsed inclusions:" in lapsed and str(world["e"]) in lapsed.split("lapsed inclusions:")[1]
        existing = refused(d, {"address": str(world["e"])})
        assert existing.data["reason"] == "unchanged" and existing.data["existing"]["status"] == "included"
        d.invoke("revise", {"address": str(world["e"]), "query": "version: science.view-query.v1\nclauses: []\n"})
        again = d.invoke("views", {}).text
        assert "lapsed inclusions:" not in again and f"{world['e']}: question empty @" in again


@pytest.mark.parametrize("withdraw", [False, True])
def test_the_cli_flags_and_the_mcp_field_name_one_invocation_and_replay_without_a_second_act(world, withdraw):
    """`--address`/`--withdraw` on the CLI and the named `address`/`withdraw` fields over MCP
    are one payload: the same invocation id through the other transport replays its one record."""
    import json

    from science.cli import build_parser
    from science.loader import production_tree
    from science.mcp import handle_request
    from test_mcp import rpc

    argv = ["include", "--address", str(world["e"]), *(["--withdraw"] if withdraw else [])]
    namespace = build_parser(production_tree()).parse_args(argv)
    assert (namespace.address, bool(namespace.withdraw)) == (str(world["e"]), withdraw)  # absent: None, canonicalized false
    with open_rig(world["ab"], NAMES) as (d, ctx):
        d.invoke("project-select", {"target": str(world["p"])})
        if withdraw:
            d.invoke("include", {"address": str(world["e"])})
        cli_inputs = {key: value for key, value in (("address", namespace.address), ("withdraw", namespace.withdraw))
                      if value is not None}  # the CLI omits a flag left unset
        first = d.invoke("include", cli_inputs, invocation_id="XPORT001")
        call = rpc("tools/call", {"name": "include", "arguments": {
            "address": str(world["e"]), "withdraw": withdraw, "invocation_id": "XPORT001"}})
        result = handle_request(call, d, tuple(decl for decl in production_tree() if decl.name in NAMES))["result"]
        assert result["isError"] is False and result["content"][0]["text"] == first.text
        (tip,) = pair_tips(ctx, world["p"], world["e"])
        assert tip.node.facets["coordination"]["status"] == ("withdrawn" if withdraw else "included")
        assert len(tip.predecessors) == (1 if withdraw else 0)
    assert json.dumps(result)
