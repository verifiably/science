"""views: the forward, unselected and reverse reads, called on the handler directly."""
from dataclasses import replace

import pytest
from beliefs.coordination import CoordinationAddress, coordination_revision

from helpers.world import build_shared_view_world, coordination_content, fork_view, kernel_writer
from science.commands import views
from science.config import ReadContext
from science.refusal import Refused

SHARED = frozenset({"question", "hypothesis", "topic", "theme"})


def query(*addresses, empty=False):
    clauses = [] if empty else [{"all": [{"addresses": list(addresses)}]}]
    return {"version": "science.view-query.v1", "clauses": clauses}


def mint(writer, kind, name, q, *, project=None):
    node = writer.mint_coordination(kind, project=project, content=coordination_content(kind, name=name, query=q))
    return coordination_revision(node, shared_view_kinds=SHARED).address


def include(writer, project, view):
    writer.mint_coordination("inclusion", project=project,
                             content=coordination_content("inclusion", target=str(view), status="included"))


def read(cfg, *, selection=None):
    return replace(ReadContext.open(cfg), selection=selection)


def text(report):
    from science.report import serialize_block
    return "".join(serialize_block(block) for block in report)


def section(report, title):
    return {key: value for block in report if getattr(block, "title", None) == title for key, value in block.pairs}


@pytest.fixture()
def world(certified_work):
    """P selects p-a; Q1 selects p-a and p-b (partial overlap); Q2 selects p-b only;
    Q3 is empty and included under P; Q4 is empty and included nowhere; R selects p-b."""
    ab, b_only = build_shared_view_world(certified_work)
    writer = kernel_writer(ab)
    p = mint(writer, "project", "health", query("proposition:p-a"))
    r = mint(writer, "project", "cancer", query("proposition:p-b"))
    q1 = mint(writer, "question", "Q1 partial", query("proposition:p-a", "proposition:p-b"))
    q2 = mint(writer, "hypothesis", "Q2 elsewhere", query("proposition:p-b"))
    q3 = mint(writer, "question", "Q3 empty included", query(empty=True))
    q4 = mint(writer, "topic", "Q4 empty", query(empty=True))
    include(writer, p, q3)
    return dict(ab=ab, b_only=b_only, writer=writer, p=p, r=r, q1=q1, q2=q2, q3=q3, q4=q4)


def test_the_selected_read_shows_by_overlap_and_by_inclusion_with_one_stamp(world):
    report = views.handle(read(world["ab"], selection=world["p"]))
    shown = section(report, "shown")
    assert set(shown) == {str(world["q1"]), str(world["q3"])}
    assert "1 shared: proposition:p-a" in shown[str(world["q1"])]
    assert shown[str(world["q3"])].endswith("— included")
    selection = section(report, "selection")
    assert selection["complete"] == "true" and selection["absent"] == "none"
    assert {key for key in selection if key.startswith(("mounted ", "live "))} and selection["project"].endswith(
        "@" + read(world["ab"]).coordination().resolve(world["p"]).uid)


def test_the_kind_filter_narrows_the_listing(world):
    report = views.handle(read(world["ab"], selection=world["r"]), kind="hypothesis")
    assert set(section(report, "shown")) == {str(world["q2"])}


def test_the_unselected_read_lists_every_standing_view_from_coordination_state_alone(world, monkeypatch):
    from beliefs.world import live

    monkeypatch.setattr(live, "capture_coordination", lambda *a, **k: pytest.fail("the unselected read captured"))
    listed = section(views.handle(read(world["ab"])), "views")
    assert set(listed) == {str(world[name]) for name in ("q1", "q2", "q3", "q4")}
    assert all(" — " not in value for value in listed.values())  # no reason column


def test_the_unselected_read_says_no_project_is_selected(world):
    text = (views.handle(read(world["ab"])),)
    from science.report import serialize_block
    printed = "".join(serialize_block(block) for block in text[0])
    assert "No project is selected" in printed and "project-select" in printed
    selected = "".join(serialize_block(block) for block in views.handle(read(world["ab"], selection=world["r"])))
    assert "No project is selected" not in selected


def test_the_reverse_read_examines_every_project_independently_of_the_selection(world):
    for selection in (None, world["r"]):
        report = views.handle(read(world["ab"], selection=selection), of=str(world["q1"]))
        assert set(section(report, "shows")) == {str(world["p"]), str(world["r"])}
        header = section(report, "view")
        assert header["examined"] == "2 standing projects" and header["complete"] == "true"
    report = views.handle(read(world["ab"]), of=str(world["q3"]))
    assert set(section(report, "included")) == {str(world["p"])} and not section(report, "shows")


def test_a_historical_project_scoped_view_reads_in_reverse_at_its_original_address(certified_work):
    from beliefs.corpus import CoordinationResolver
    from beliefs.root import open_corpus

    from helpers.world import FIXTURE_AUTHORITY, PROFILE_V3
    from science.config import mount_profiles

    ab, _ = build_shared_view_world(certified_work, legacy=True)
    writer = kernel_writer(ab)
    p = mint(writer, "project", "health", query("proposition:p-a"))
    legacy_root = ab.world.corpus_roots[2]
    legacy = open_corpus(legacy_root, authority=FIXTURE_AUTHORITY, profile=PROFILE_V3,
                         coordination_resolver=CoordinationResolver(mount_profiles(ab)))
    owner = coordination_revision(legacy.mint_coordination(
        "project", content=coordination_content("project", query=query("proposition:p-b"))), shared_view_kinds=()).address
    scoped = coordination_revision(legacy.mint_coordination(
        "question", project=owner, content=coordination_content("question", query=query("proposition:p-a"))),
        shared_view_kinds=()).address
    assert scoped.local is not None
    report = views.handle(read(ab), of=str(scoped))
    assert str(p) in section(report, "shows")


@pytest.mark.parametrize("target", ["pinned", "project", "divergent-project", "task", "unresolved"])
def test_the_reverse_read_refuses_what_is_not_an_unpinned_view(world, target):
    ctx = read(world["ab"], selection=world["p"])
    if target == "pinned":
        address = f"{world['q1']}@{ctx.coordination().resolve(world['q1']).uid}"
    elif target in ("project", "divergent-project"):
        if target == "divergent-project":
            fork_view(ctx, world["p"])
        address = str(world["p"])
    elif target == "task":
        node = world["writer"].mint_coordination("task", project=world["p"], content=coordination_content(
            "task", status="open", depends=[]))
        address = str(coordination_revision(node, shared_view_kinds=SHARED).address)
    else:
        address = "coord:" + "9" * 32
    with pytest.raises(Refused) as caught:
        views.handle(ctx, of=address)
    assert caught.value.refusal.code == "invalid-input"


def test_a_malformed_successor_refuses_the_unselected_read_naming_holder_and_record(world):
    from beliefs import stored
    from nodes.core.corpus import Corpus
    from nodes.core.relations import Relation

    ctx = read(world["ab"])
    (tip,) = ctx.coordination().tips(world["q1"])
    uid = "e" * 32
    bad = tip.node.model_copy(deep=True, update={"id": f"question:{world['q1'].root}.{uid}", "uid": uid})
    bad.facets[stored.COORDINATION_FACET]["project"] = world["p"].root
    bad.relations = [Relation(source=bad.id, predicate=stored.SUPERSEDES, target=tip.node.id)]
    Corpus(world["ab"].write_root).add(bad)
    with pytest.raises(Exception) as caught:
        views.handle(read(world["ab"]))
    error = caught.value
    assert type(error).__name__ == "CoordinationHistoryMalformed" and error.record == bad.id
    assert "Q1 partial" not in str(error)


def _fork_with_refused_tip(cfg, address, *, root=None):
    from beliefs import stored
    from nodes.core.corpus import Corpus
    from nodes.core.relations import Relation
    import secrets

    ctx = read(cfg)
    (tip,) = ctx.coordination().tips(address)
    uid = secrets.token_hex(16)
    node_id = tip.node.id.rsplit(".", 1)[0] + "." + uid
    sibling = tip.node.model_copy(deep=True, update={"id": node_id, "uid": uid, "title": "refused sibling"})
    sibling.facets[stored.COORDINATION_FACET]["query"] = query("proposition:never-held")
    sibling.relations = [Relation(source=node_id, predicate=stored.SUPERSEDES, target=t) for t in tip.predecessors]
    Corpus(cfg.write_root if root is None else root).add(sibling)
    return sibling


def test_partial_tip_failure_keeps_the_witness_and_names_the_refusal(world):
    sibling = _fork_with_refused_tip(world["ab"], world["q1"])
    report = views.handle(read(world["ab"], selection=world["p"]))
    assert str(world["q1"]) in section(report, "shown")
    unevaluated = section(report, "unevaluated")
    assert sibling.uid in unevaluated[str(world["q1"])] and "address-unknown" in unevaluated[str(world["q1"])]
    assert "divergent:" in unevaluated[str(world["q1"])]


def test_the_project_overview_marks_a_divergent_view_among_its_recent_changes(world):
    from science.commands import project_show
    sibling = _fork_with_refused_tip(world["ab"], world["q1"])
    report = project_show.handle(read(world["ab"], selection=world["p"]), full=False)
    row = section(report, "recent")[str(world["q1"])]
    assert " question — divergent: " in row
    assert "Q1 partial @" in row and f"refused sibling @{sibling.uid}" in row


def test_the_project_overview_says_an_empty_query_selects_nothing(world):
    from science.commands import project_show
    empty = mint(world["writer"], "project", "empty region", query(empty=True))
    report = project_show.handle(read(world["ab"], selection=empty), full=False)
    assert section(report, "project")["query"] == "selects nothing"


def test_project_show_does_not_say_none_for_a_view_it_could_not_decide(world):
    from science.commands import project_show
    from science.report import serialize_block
    mint(world["writer"], "question", "only refused", query("proposition:never-held"))
    empty = mint(world["writer"], "project", "empty region", query(empty=True))
    shown = "".join(serialize_block(block) for block in project_show.handle(read(world["ab"], selection=empty)))
    assert "questions: none shown; 1 undetermined, listed below\n" in shown
    assert "questions: none\n" not in shown and "hypotheses: none\n" in shown


def test_a_view_whose_every_tip_is_refused_is_unevaluated_forward_and_refuses_in_reverse(world):
    bad = mint(world["writer"], "question", "only refused", query("proposition:never-held"))
    empty = mint(world["writer"], "project", "empty region", query(empty=True))
    for project in (world["p"], empty):
        report = views.handle(read(world["ab"], selection=project))
        assert str(bad) in section(report, "unevaluated")  # also under a project whose region is empty
    with pytest.raises(Refused) as caught:
        views.handle(read(world["ab"]), of=str(bad))
    assert caught.value.refusal.code == "kernel-refused" and caught.value.refusal.data["kind"] == "TipRefused"


def test_a_fork_outside_the_region_with_a_refused_tip_still_reports_the_lapse(world):
    """("undetermined", "lapsed"): one tip selects p-b, outside P's region; one is refused."""
    q = mint(world["writer"], "question", "lapsing", query(empty=True))
    include(world["writer"], world["p"], q)
    world["writer"].revise_coordination("question", q, predecessors=tuple(
        t.node.uid for t in read(world["ab"]).coordination().tips(q)),
        content=coordination_content("question", name="lapsing", query=query("proposition:p-b")))
    _fork_with_refused_tip(world["ab"], q)
    report = views.handle(read(world["ab"], selection=world["p"]))
    assert "inclusion has lapsed" in section(report, "unevaluated")[str(q)]
    assert str(q) not in section(report, "shown") and str(q) not in section(report, "lapsed inclusions")
    reverse = views.handle(read(world["ab"]), of=str(q))
    assert "inclusion has lapsed" in section(reverse, "undetermined")[str(world["p"])]


def test_an_inclusion_whose_target_is_no_longer_mounted_is_listed_as_unresolved(world):
    from science.config import ScienceConfig

    b_writer = kernel_writer(world["b_only"])
    remote = mint(b_writer, "question", "held in B", query(empty=True))
    include(world["writer"], world["p"], remote)
    a_only = replace(world["ab"], world=replace(world["ab"].world, corpus_roots=(world["ab"].write_root,)))
    assert isinstance(a_only, ScienceConfig)
    report = views.handle(read(a_only, selection=world["p"]))
    assert str(remote) in section(report, "unresolved inclusions")
    assert section(report, "selection")["complete"] == "false"


def test_a_divergent_project_refuses_forward_and_is_marked_divergent_in_reverse(world):
    ctx = read(world["ab"], selection=world["p"])
    fork_view(ctx, world["p"], name="health, forked")
    with pytest.raises(Refused) as caught:
        views.handle(read(world["ab"], selection=world["p"]))
    assert caught.value.refusal.data["reason"] == "divergent-view"
    reverse = views.handle(read(world["ab"]), of=str(world["q1"]))
    assert section(reverse, "shows")[str(world["p"])].startswith("project divergent:")


def test_an_incomplete_read_never_asserts_an_inclusion_is_in_effect(world):
    b_writer = kernel_writer(world["b_only"])
    project = mint(b_writer, "project", "in B", query("proposition:p-b"))
    view = mint(b_writer, "question", "empty in B", query(empty=True))
    include(b_writer, project, view)
    forward = views.handle(read(world["b_only"], selection=project))
    assert str(view) in section(forward, "effect undetermined") and str(view) not in section(forward, "shown")
    reverse = views.handle(read(world["b_only"]), of=str(view))
    assert str(project) in section(reverse, "effect undetermined") and not section(reverse, "included")
    assert section(reverse, "view")["complete"] == "false"


def test_a_capture_refusal_refuses_the_selected_read(world, monkeypatch):
    from beliefs.errors import CaptureDrift
    from beliefs.world import live

    def drifting(*_args, **_kwargs):
        raise CaptureDrift("moved inside the hold")

    monkeypatch.setattr(live, "capture_coordination", drifting)
    with pytest.raises(Refused) as caught:
        views.handle(read(world["ab"], selection=world["p"]))
    assert caught.value.refusal.code == "kernel-refused" and caught.value.refusal.data["kind"] == "CaptureDrift"


def test_legacy_copies_stay_distinct_rows(world):
    copy = mint(world["writer"], "question", "Q1 partial", query("proposition:p-a", "proposition:p-b"))
    shown = section(views.handle(read(world["ab"], selection=world["p"])), "shown")
    assert {str(world["q1"]), str(copy)} <= set(shown)
    assert CoordinationAddress(world["q1"].root) != copy


def test_a_tip_without_a_query_is_unevaluated_and_hides_no_project_records(world):
    """Final review I2 at the surface: a damaged tip is that view's refusal, never the read's."""
    from beliefs import stored as kernel_stored
    from nodes.core.corpus import Corpus

    from science.commands import project_show

    ctx = read(world["ab"])
    (tip,) = ctx.coordination().tips(world["q1"])
    uid = "d" * 32
    queryless = tip.node.model_copy(deep=True, update={"id": f"question:{world['q1'].root}.{uid}", "uid": uid})
    del queryless.facets[kernel_stored.COORDINATION_FACET]["query"]
    Corpus(world["ab"].write_root).add(queryless)
    world["writer"].mint_coordination("task", project=world["p"], content=coordination_content(
        "task", name="still listed", status="open", depends=[]))
    report = views.handle(read(world["ab"], selection=world["p"]))
    assert "query-malformed" in section(report, "unevaluated")[str(world["q1"])]
    shown = text(project_show.handle(read(world["ab"], selection=world["p"])))
    assert "still listed" in shown and "Q3 empty included" in shown
