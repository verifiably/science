import re

import pytest

from helpers.world import QUERY, coordination_rig, mint_project
from science.refusal import Refused

NAMES = ("project", "project-select", "task", "revise")


def _task(d):
    out = d.invoke("task", {"name": "hold", "body": "the matrix"})
    project, local = re.search(r"task:([0-9a-f]{32})\.([0-9a-f]{32})\.", out.text).groups()
    return f"coord:{project}/{local}"


def test_expected_revision_preserves_a_competing_clause_on_claim_recovery(certified_work, tmp_path):
    """A saves a query, B adds a clause, A must read and merge again."""
    import json

    from helpers.reservation import event_facet, stored_of, write_payload
    from helpers.world import build_fixture_world, open_rig

    config = build_fixture_world(certified_work)
    with open_rig(config, ("project", "exposure-event", "record")) as (a, ctx):
        project = mint_project(a)
        address = str(project)
        payload = write_payload(tmp_path, event_facet(units=[]))
        a.invoke("exposure-event", {"payload": payload})
        event, = stored_of(ctx, "exposure-event")
        original = ctx.coordination().resolve(project)
        assert f"uid: {original.uid}" in a.invoke("record", {"address": address}).text
        query = original.facets["coordination"]["query"]
        claim = {"all": [{"addresses": [event]}]}
        stale = json.dumps({**query, "clauses": [*query["clauses"], claim]})

    other = {"all": [{"kinds": ["source"]}]}
    with open_rig(config, ("revise",)) as (b, ctx):
        b.invoke("revise", {"address": address, "expected_revision": original.uid,
                            "query": json.dumps({**query, "clauses": [*query["clauses"], other]})})
        competing = ctx.coordination().resolve(project)

    with open_rig(config, ("revise", "exposure-log")) as (a, ctx):
        with pytest.raises(Refused) as caught:
            a.invoke("revise", {"address": address, "expected_revision": original.uid, "query": stale},
                     invocation_id="stale")
        assert caught.value.refusal.code == "invalid-input"
        assert caught.value.refusal.data == {"reason": "stale-revision", "expected": original.uid,
                                             "actual": competing.uid}
        assert a._session.invocation_acts("stale") == ()
        current = ctx.coordination().resolve(project)
        assert current.uid == competing.uid
        latest = current.facets["coordination"]["query"]
        merged = json.dumps({**latest, "clauses": [*latest["clauses"], claim]})
        inputs = {"address": address, "expected_revision": current.uid, "query": merged}
        reply = a.invoke("revise", inputs, invocation_id="claim")
        assert a.invoke("revise", inputs, invocation_id="claim").text == reply.text
        with pytest.raises(Refused, match="input-mismatch"):
            a.invoke("revise", {**inputs, "expected_revision": original.uid}, invocation_id="claim")
        final = ctx.coordination().resolve(project)
        clauses = final.facets["coordination"]["query"]["clauses"]
        assert len(clauses) == 3 and all(c in clauses for c in [*query["clauses"], other, claim])
        assert stored_of(ctx, "exposure-event") == [event]
        log = a.invoke("exposure-log", {"claimed": True}, project=address).text
        assert event in log and f"claimed by: {address}@{final.uid}" in log


def test_expected_revision_rejects_malformed_ids_and_repair(certified_work):
    with coordination_rig(certified_work, NAMES) as (d, ctx):
        project = mint_project(d)
        current = ctx.coordination().resolve(project)
        inputs = {"address": str(project), "name": "new", "body": "", "query": QUERY}
        for bad in ("", "a" * 31, "A" * 32, str(project.pinned(current.uid))):
            with pytest.raises(Refused, match="32 lowercase hexadecimal"):
                d.invoke("revise", {**inputs, "expected_revision": bad})
        with pytest.raises(Refused, match="repair"):
            d.invoke("revise", {**inputs, "expected_revision": current.uid, "repair": True})
        assert ctx.coordination().resolve(project).uid == current.uid


def test_rename_carries_every_other_field(certified_work):
    from beliefs.coordination import CoordinationAddress
    with coordination_rig(certified_work, NAMES) as (d, ctx):
        project = mint_project(d, "health")
        d.invoke("revise", {"address": str(project), "name": "human health"})
        node = ctx.coordination().resolve(CoordinationAddress(project.root))
    assert node.title == "human health"
    assert node.facets["coordination"]["query"]["clauses"][0]["all"][0]["kinds"] == ["proposition"]


def test_closing_a_task_is_a_status_revision(certified_work):
    from beliefs.coordination import CoordinationAddress
    with coordination_rig(certified_work, NAMES) as (d, ctx):
        d.invoke("project-select", {"target": str(mint_project(d))})
        address = _task(d)
        d.invoke("revise", {"address": address, "status": "done"})
        node = ctx.coordination().resolve(CoordinationAddress.parse(address))
    assert node.facets["coordination"]["status"] == "done" and node.body == "the matrix"


def test_a_field_the_kind_lacks_refuses_before_any_act(certified_work):
    with coordination_rig(certified_work, NAMES) as (d, _):
        project = mint_project(d)
        with pytest.raises(Refused) as caught:
            d.invoke("revise", {"address": str(project), "status": "done"})
    assert caught.value.refusal.code == "invalid-input"
    assert "status" in caught.value.refusal.message and "project" in caught.value.refusal.message


def test_an_address_never_minted_refuses_naming_it(certified_work):
    with coordination_rig(certified_work, NAMES) as (d, _):
        with pytest.raises(Refused) as caught:
            d.invoke("revise", {"address": "coord:" + "f" * 32, "name": "x"})
    assert caught.value.refusal.code == "invalid-input"
    assert "f" * 32 in caught.value.refusal.message


def test_a_revision_with_no_field_refuses(certified_work):
    with coordination_rig(certified_work, NAMES) as (d, _):
        project = mint_project(d)
        with pytest.raises(Refused) as caught:
            d.invoke("revise", {"address": str(project)})
    assert caught.value.refusal.code == "invalid-input"


def test_clear_depends_empties_a_tasks_dependencies_through_the_cli_shape(certified_work):
    from beliefs.coordination import CoordinationAddress
    with coordination_rig(certified_work, NAMES) as (d, ctx):
        d.invoke("project-select", {"target": str(mint_project(d))})
        first, second = _task(d), _task(d)
        d.invoke("revise", {"address": second, "depends": [first]})
        d.invoke("revise", {"address": second, "clear_depends": True})
        node = ctx.coordination().resolve(CoordinationAddress.parse(second))
        with pytest.raises(Refused) as both:
            d.invoke("revise", {"address": second, "depends": [first], "clear_depends": True})
    assert node.facets["coordination"]["depends"] == []
    assert both.value.refusal.code == "invalid-input"


def test_clear_depends_parses_from_the_cli():
    from science.cli import build_parser
    from science.loader import production_tree
    parsed = build_parser(production_tree()).parse_args(
        ["revise", "--address", "coord:" + "a" * 32 + "/" + "b" * 32, "--clear-depends"])
    assert parsed.clear_depends is True


class _Tip:
    def __init__(self, node):
        self.node = node


class _RecordingWriter:
    actor = "session:" + "0" * 32

    def __init__(self):
        self.calls = []

    def revise_coordination(self, kind, address, *, predecessors, content):
        self.calls.append((kind, address, sorted(predecessors), content))
        return self.node


@pytest.mark.parametrize("guarded", [False, True])
def test_divergence_refuses_without_repair(certified_work, monkeypatch, guarded):
    """Two tips cannot arise in one root under the lock, so
    the resolver is stubbed to report them. Part 3's two-corpus fixture exercises
    a real divergence end to end."""
    import science.commands.revise as revise_module
    with coordination_rig(certified_work, NAMES) as (d, ctx):
        project = mint_project(d)
        real = ctx.coordination().tips(project)[0].node
        # Node is a pydantic model: a sibling revision differs in its revision id alone.
        twin = real.model_copy(update={"id": real.id.rsplit(".", 1)[0] + "." + "e" * 32, "uid": "e" * 32})
        monkeypatch.setattr(revise_module, "standing_tips", lambda ctx, address: (_Tip(real), _Tip(twin)))
        guard = {"expected_revision": real.uid} if guarded else {}
        with pytest.raises(Refused) as caught:
            d.invoke("revise", {"address": str(project), "name": "x", **guard})
    assert caught.value.refusal.code == "kernel-refused"
    assert caught.value.refusal.data == {"kind": "CoordinationRefused", "reason": "divergent-view",
                                         "tips": sorted([real.uid, twin.uid])}


def test_repair_names_every_tip_and_takes_every_field(certified_work, monkeypatch):
    """The handler alone, with a recording writer: the dispatcher's write audit
    admits only records an act minted, and a divergence cannot be built in one
    root, so predecessor construction is checked here and real writes are
    covered by the dispatcher tests above."""
    import science.commands.revise as revise_module
    from science.config import ReadContext
    with coordination_rig(certified_work, NAMES) as (d, ctx):
        project = mint_project(d)
        real = ctx.coordination().tips(project)[0].node
    twin = real.model_copy(update={"id": real.id.rsplit(".", 1)[0] + "." + "e" * 32, "uid": "e" * 32})
    monkeypatch.setattr(revise_module, "standing_tips", lambda ctx, address: (_Tip(real), _Tip(twin)))
    writer = _RecordingWriter()
    writer.node = real
    with pytest.raises(Refused) as partial:
        revise_module.handle(ctx, writer, address=str(project), name="x", repair=True)
    assert partial.value.refusal.code == "invalid-input"  # body and query missing
    assert writer.calls == []
    revise_module.handle(ctx, writer, address=str(project), name="x", body="", query=QUERY, repair=True)
    ((kind, address, predecessors, content),) = writer.calls
    assert kind == "project" and predecessors == sorted([real.uid, twin.uid])
    assert content["name"] == "x" and content["author"] == writer.actor


def test_repair_on_one_standing_tip_still_takes_every_field(certified_work):
    """`repair` means one content rule however many tips stand: a caller cannot
    see the tip count at write time, so a repair that a concurrent repair beat
    neither silently carries content over nor refuses valid full content."""
    import science.commands.revise as revise_module
    with coordination_rig(certified_work, NAMES) as (d, ctx):
        project = mint_project(d)
        (tip,) = ctx.coordination().tips(project)
        writer = _RecordingWriter()
        writer.node = tip.node
        with pytest.raises(Refused) as partial:
            revise_module.handle(ctx, writer, address=str(project), name="x", repair=True)
        assert partial.value.refusal.code == "invalid-input"
        assert "missing body, query" in partial.value.refusal.message
        assert writer.calls == []
        revise_module.handle(ctx, writer, address=str(project), name="x", body="", query=QUERY, repair=True)
    ((kind, _, predecessors, _),) = writer.calls
    assert kind == "project" and predecessors == [tip.node.uid]


def _topic(d, *, query=None):
    from test_cmd_topic import query as view_query
    out = d.invoke("mint-coordination", {"kind": "topic", "name": "Methods", "body": "Synthesis",
                                         "query": query or view_query({"addresses": ["proposition:archived"]})})
    project, local = re.search(r"topic:([0-9a-f]{32})\.([0-9a-f]{32})\.", out.text).groups()
    return f"coord:{project}/{local}"


def topic_rig(work):
    from helpers.research import MINT_COORDINATION, mint_coordination_handler, research_rig
    from helpers.world import build_two_corpus_world
    return research_rig(build_two_corpus_world(work), NAMES,
                        extra=((MINT_COORDINATION, mint_coordination_handler),))


def test_a_topic_is_revised(certified_work):
    from beliefs.coordination import CoordinationAddress
    from test_cmd_topic import query
    with topic_rig(certified_work) as (d, ctx):
        d.invoke("project-select", {"target": str(mint_project(d))})
        address = _topic(d)
        new_query = query({"addresses": ["proposition:archived"]}, {"kinds": ["proposition"]})
        d.invoke("revise", {"address": address, "name": "Narrow methods", "body": "Expanded synthesis", "query": new_query})
        node = ctx.coordination().resolve(CoordinationAddress.parse(address))
        assert node.title == "Narrow methods" and node.body == "Expanded synthesis"
        assert node.facets["coordination"]["query"]["clauses"][0]["all"][1] == {"kinds": ["proposition"]}


def test_a_topic_body_cannot_be_blanked(certified_work):
    from beliefs.coordination import CoordinationAddress
    with topic_rig(certified_work) as (d, ctx):
        d.invoke("project-select", {"target": str(mint_project(d))})
        address = _topic(d)
        before = ctx.coordination().tips(CoordinationAddress.parse(address))
        with pytest.raises(Refused) as caught:
            d.invoke("revise", {"address": address, "body": "  \n"})
        assert caught.value.refusal.data == {"field": "body"}
        assert ctx.coordination().tips(CoordinationAddress.parse(address)) == before


@pytest.mark.parametrize("predicate, data", [({"kinds": ["proposition"]}, {"reason": "no-addresses"}),
                                           ({"addresses": ["source:missing"]}, {"unresolved": ["source:missing"]})])
def test_a_new_query_is_checked(certified_work, predicate, data):
    from test_cmd_topic import query
    with topic_rig(certified_work) as (d, _):
        d.invoke("project-select", {"target": str(mint_project(d))})
        address = _topic(d)
        with pytest.raises(Refused) as caught:
            d.invoke("revise", {"address": address, "query": query(predicate)})
        assert caught.value.refusal.code == "invalid-input"
        assert caught.value.refusal.data == data


def test_a_carried_query_is_not_rechecked(certified_work):
    from test_cmd_topic import query
    with topic_rig(certified_work) as (d, _):
        d.invoke("project-select", {"target": str(mint_project(d))})
        address = _topic(d, query=query({"addresses": ["source:missing"]}))
        assert "[topic]" in d.invoke("revise", {"address": address, "name": "Renamed"}).text


def test_a_pinned_address_refuses(certified_work):
    from beliefs.coordination import CoordinationAddress
    with topic_rig(certified_work) as (d, ctx):
        d.invoke("project-select", {"target": str(mint_project(d))})
        address = _topic(d)
        node = ctx.coordination().resolve(CoordinationAddress.parse(address))
        with pytest.raises(Refused, match="name the address unpinned"):
            d.invoke("revise", {"address": address + "@" + node.uid, "name": "Renamed"})


# --- shared views (coordination v4) -----------------------------------------------------------

V4_NAMES = ("project", "project-select", "question", "hypothesis", "topic", "task", "revise", "record")


def test_a_shared_view_is_revised_at_its_root_with_nothing_selected(certified_work):
    from helpers.world import mint_view
    with coordination_rig(certified_work, V4_NAMES, coordination=4) as (d, ctx):
        view = mint_view(d, name="old wording")
        before = ctx.coordination().tips(view)[0].node
        out = d.invoke("revise", {"address": str(view), "name": "new wording"})
        assert d.selection is None and out.text.count("[question]") == 1
        (tip,) = ctx.coordination().tips(view)
    assert tip.node.title == "new wording" and tip.predecessors == (before.id,)
    assert tip.node.facets["coordination"]["query"] == before.facets["coordination"]["query"]
    assert "project" not in tip.node.facets["coordination"] and tip.node.facets["coordination"]["view_id"] == view.root


def test_a_theme_minted_at_the_kernel_revises_like_the_other_shared_kinds(certified_work):
    from beliefs.coordination import coordination_revision
    from beliefs.root import open_corpus

    from helpers.world import FIXTURE_AUTHORITY, coordination_content
    with coordination_rig(certified_work, V4_NAMES, coordination=4) as (d, ctx):
        writer = open_corpus(ctx.config.write_root, authority=FIXTURE_AUTHORITY,
                             coordination_resolver=ctx.coordination(), profile=ctx.config.profile)
        theme = writer.mint_coordination("theme", content=coordination_content(
            "theme", query={"version": "science.view-query.v1", "clauses": []}))
        address = coordination_revision(theme, shared_view_kinds=ctx.config.profile.coordination_shared_view_kinds).address
        d.invoke("revise", {"address": str(address), "body": "a framing several projects share"})
        assert ctx.coordination().resolve(address).body == "a framing several projects share"


def test_an_inclusion_is_edited_through_include_not_revise(certified_work):
    from beliefs.coordination import coordination_revision, inclusion_address
    from beliefs.root import open_corpus

    from helpers.world import FIXTURE_AUTHORITY, coordination_content, mint_view
    with coordination_rig(certified_work, V4_NAMES, coordination=4) as (d, ctx):
        project, view = mint_project(d), mint_view(d)
        writer = open_corpus(ctx.config.write_root, authority=FIXTURE_AUTHORITY,
                             coordination_resolver=ctx.coordination(), profile=ctx.config.profile)
        writer.mint_coordination("inclusion", project=project,
                                 content=coordination_content("inclusion", target=str(view), status="included"))
        with pytest.raises(Refused) as caught:
            d.invoke("revise", {"address": str(inclusion_address(project, view)), "name": "x"})
    assert caught.value.refusal.code == "invalid-input" and "include" in caught.value.refusal.message


def test_a_real_fork_refuses_naming_both_tips_and_a_full_repair_supersedes_both(certified_work):
    from helpers.world import fork_view, mint_view
    with coordination_rig(certified_work, V4_NAMES, coordination=4) as (d, ctx):
        view = mint_view(d)
        original = ctx.coordination().tips(view)[0].node
        sibling = fork_view(ctx, view)
        with pytest.raises(Refused) as caught:
            d.invoke("revise", {"address": str(view), "name": "x"})
        assert caught.value.refusal.data == {"kind": "CoordinationRefused", "reason": "divergent-view",
                                             "tips": sorted([original.uid, sibling.uid])}
        d.invoke("revise", {"address": str(view), "name": "one", "body": "", "query": QUERY, "repair": True})
        (tip,) = ctx.coordination().tips(view)
    assert sorted(tip.predecessors) == sorted([original.id, sibling.id])


@pytest.mark.parametrize("version", [2, 3])
@pytest.mark.parametrize("kind", ["question", "hypothesis"])
def test_an_ask_refuses_before_any_act_on_a_write_root_without_shared_views(certified_work, version, kind):
    with coordination_rig(certified_work, V4_NAMES, coordination=version) as (d, ctx):
        d.invoke("project-select", {"target": str(mint_project(d))})
        with pytest.raises(Refused) as caught:
            d.invoke(kind, {"name": "q", "query": QUERY})
        assert not ctx.coordination().standing(kind)
    refusal = caught.value.refusal
    assert refusal.code == "invalid-input" and refusal.data == {"reason": "coordination-version", "required": 4,
                                                               "pinned": version}


def test_an_old_pin_still_revises_its_scoped_views(certified_work):
    from beliefs.coordination import coordination_revision
    from beliefs.root import open_corpus

    from helpers.world import FIXTURE_AUTHORITY, coordination_content
    with coordination_rig(certified_work, V4_NAMES, coordination=3) as (d, ctx):
        project = mint_project(d)
        writer = open_corpus(ctx.config.write_root, authority=FIXTURE_AUTHORITY,
                             coordination_resolver=ctx.coordination(), profile=ctx.config.profile)
        scoped = writer.mint_coordination("question", project=project, content=coordination_content(
            "question", query={"version": "science.view-query.v1", "clauses": []}))
        address = coordination_revision(scoped, shared_view_kinds=()).address
        d.invoke("revise", {"address": str(address), "name": "revised under v3"})
        assert ctx.coordination().resolve(address).title == "revised under v3"
