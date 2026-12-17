"""Project overview and project-owned record listings."""
import re

import pytest

from helpers.world import QUERY, build_world_without_coordination, coordination_rig, mint_project
from science.refusal import Refused

NAMES = ("project", "project-select", "projects", "project-show",
         "question", "hypothesis", "task", "decide", "note", "revise")
LISTINGS = ("notes", "decisions", "tasks")
CANONICAL_QUERY = '{"clauses":[{"all":[{"kinds":["proposition"]}]}],"version":"science.view-query.v1"}'


def _refused(call, code):
    with pytest.raises(Refused) as caught:
        call()
    assert caught.value.refusal.code == code
    return caught.value.refusal


def _task(d, name):
    out = d.invoke("task", {"name": name})
    project, local = re.search(r"task:([0-9a-f]{32})\.([0-9a-f]{32})\.", out.text).groups()
    return f"coord:{project}/{local}"


def _twin(node, title):
    """A sibling revision of `node`: pydantic copy differing in revision id and name."""
    return node.model_copy(update={"id": node.id.rsplit(".", 1)[0] + "." + "e" * 32, "uid": "e" * 32,
                                   "title": title})


def _diverge(monkeypatch, kind, address, real, twin):
    """Two tips cannot arise in one root, so the resolver's
    enumeration is stubbed to report them for one address."""
    from beliefs.coordination import CoordinationRefused
    from beliefs.corpus import CoordinationResolver

    standing, revision = CoordinationResolver.standing, CoordinationResolver.revision

    def fake_standing(self, asked, *, project=None):
        found = dict(standing(self, asked, project=project))
        if asked == kind:
            found[address] = CoordinationRefused("divergent-view", (real.uid, twin.uid))
        return found

    monkeypatch.setattr(CoordinationResolver, "standing", fake_standing)
    monkeypatch.setattr(CoordinationResolver, "revision",
                        lambda self, uid: twin if uid == twin.uid else revision(self, uid))


def test_projects_lists_by_name_then_address_and_marks_the_selected(certified_work):
    with coordination_rig(certified_work, NAMES) as (d, ctx):
        zeta, first, second = mint_project(d, "zeta"), mint_project(d, "alpha"), mint_project(d, "alpha")
        d.invoke("project-select", {"target": "zeta"})
        text = d.invoke("projects", {}).text
        revision = {address: ctx.coordination().resolve(address).uid for address in (zeta, first, second)}
    low, high = sorted((first, second), key=str)
    assert text == ("## Projects\nprojects:\n"
                    f"  {low}: alpha @{revision[low]}\n"
                    f"  {high}: alpha @{revision[high]}\n"
                    f"  {zeta}: zeta @{revision[zeta]} (selected)\n")


def test_projects_with_none_says_so(certified_work):
    with coordination_rig(certified_work, NAMES) as (d, _):
        assert d.invoke("projects", {}).text == "## Projects\nprojects:\n  none: no projects\n"


def test_a_divergent_project_renders_once_with_every_tip(certified_work, monkeypatch):
    with coordination_rig(certified_work, NAMES) as (d, ctx):
        health = mint_project(d, "health")
        real = ctx.coordination().resolve(health)
        twin = _twin(real, "human health")
        _diverge(monkeypatch, "project", health, real, twin)
        text = d.invoke("projects", {}).text
    assert text.count(str(health)) == 1
    assert f"  {health}: divergent: " in text
    assert f"health @{real.uid}" in text and f"human health @{twin.uid}" in text


def test_project_show_renders_the_selection_in_section_order(certified_work):
    with coordination_rig(certified_work, NAMES, coordination=4) as (d, ctx):
        health = mint_project(d, "health")
        d.invoke("project-select", {"target": "health"})
        hold, run = _task(d, "hold"), _task(d, "run")
        d.invoke("revise", {"address": run, "status": "done"})
        d.invoke("question", {"name": "Does PHF19 track stage?", "query": QUERY})
        d.invoke("hypothesis", {"name": "PHF19 rises with stage", "query": QUERY})
        d.invoke("decide", {"name": "Use the coarse query", "body": "No disease vocabulary is bound yet."})
        text = d.invoke("project-show", {}).text
        revision = ctx.coordination().resolve(health).uid
    assert text.startswith(
        "## Project: health\nproject:\n"
        f"  address: {health}\n  revision: {revision}\n  name: health\n  query: {CANONICAL_QUERY}\n"
        "open tasks:\n"
        f"  {hold}: open: hold\n")
    titles = ["open tasks:", "questions:", "hypotheses:", "decisions:", "closed tasks:"]
    positions = [text.index("\n" + title) for title in titles]
    assert positions == sorted(positions)
    assert text.endswith(f"closed tasks:\n  {run}: done: run\n")  # a `done` revision moved it
    assert ": Does PHF19 track stage? @" in text and ": Use the coarse query\n" in text


def test_a_project_with_no_records_states_every_empty_section(certified_work):
    with coordination_rig(certified_work, NAMES, coordination=4) as (d, _):
        d.invoke("project-select", {"target": str(mint_project(d, "health"))})
        text = d.invoke("project-show", {}).text
    assert text.endswith(
        "open tasks: none\nquestions: none\nhypotheses: none\ntopics: none\nthemes: none\n"
        "decisions: none\nnotes: none\nclosed tasks: none\n")


def test_only_the_sections_without_rows_say_none(certified_work):
    with coordination_rig(certified_work, NAMES, coordination=4) as (d, _):
        d.invoke("project-select", {"target": str(mint_project(d, "health"))})
        _task(d, "hold")
        text = d.invoke("project-show", {}).text
    assert "open tasks:\n" in text and "open tasks: none" not in text
    assert "closed tasks: none\n" in text and "questions: none\n" in text


def test_project_binds_this_show_only(certified_work):
    """P8 at the dispatcher: the field shows another project, each read holds
    only its own project's records, and the endpoint's selection is unchanged
    afterwards. A shared question is no project's record: both regions overlap
    its subject, so both reads show it."""
    with coordination_rig(certified_work, NAMES, coordination=4) as (d, _):
        health, cancer = mint_project(d, "health"), mint_project(d, "cancer")
        d.invoke("project-select", {"target": "cancer"})
        cancer_task = _task(d, "stage the cohort")
        d.invoke("question", {"name": "Does stage predict relapse?", "query": QUERY})
        d.invoke("project-select", {"target": "health"})
        health_task = _task(d, "hold the matrix")
        d.invoke("decide", {"name": "Use the coarse query", "body": "No vocabulary yet."})
        cancer_reads = [d.invoke("project-show", {}, project=named).text for named in ("cancer", str(cancer))]
        assert d.selection == health
        health_read = d.invoke("project-show", {}).text
    for text in cancer_reads:
        assert text.startswith("## Project: cancer\n")
        assert cancer_task in text and ": Does stage predict relapse? @" in text
        assert health_task not in text and "Use the coarse query" not in text
    assert health_read.startswith("## Project: health\n")
    assert health_task in health_read and ": Use the coarse query\n" in health_read
    assert cancer_task not in health_read and ": Does stage predict relapse? @" in health_read


def test_nothing_selected_and_nothing_named_refuses(certified_work):
    with coordination_rig(certified_work, NAMES) as (d, _):
        mint_project(d, "health")
        refusal = _refused(lambda: d.invoke("project-show", {}), "no-current-project")
        _refused(lambda: d.invoke("project-show", {}, project="nope"), "unknown-project")
    assert "project-select" in refusal.message and "--project" in refusal.message


def test_a_revised_project_shows_its_new_tip_without_reselecting(certified_work):
    with coordination_rig(certified_work, NAMES) as (d, _):
        health = mint_project(d, "health")
        d.invoke("project-select", {"target": "health"})
        d.invoke("revise", {"address": str(health), "name": "human health"})
        assert d.invoke("project-show", {}).text.startswith("## Project: human health\n")


def test_a_divergent_task_renders_once_under_open_tasks_with_every_tip(certified_work, monkeypatch):
    from beliefs import stored
    from beliefs.coordination import CoordinationAddress

    with coordination_rig(certified_work, (*NAMES, "tasks")) as (d, ctx):
        d.invoke("project-select", {"target": str(mint_project(d, "health"))})
        hold = CoordinationAddress.parse(_task(d, "hold"))
        real = ctx.coordination().resolve(hold)
        twin = _twin(real, "hold it")
        facets = dict(twin.facets)
        facets[stored.COORDINATION_FACET] = {**facets[stored.COORDINATION_FACET], "status": "done"}
        twin = twin.model_copy(update={"facets": facets})
        _diverge(monkeypatch, "task", hold, real, twin)
        text = d.invoke("project-show", {}).text
        listing = d.invoke("tasks", {}).text
    assert "closed tasks:\n" not in text and text.count(str(hold)) == 1
    assert f"open tasks:\n  {hold}: divergent: " in text
    assert f"hold @{real.uid}" in text and f"hold it @{twin.uid}" in text
    assert listing.count(str(hold)) == 1
    assert f"  {hold}: divergent: " in listing
    assert f"open: hold @{real.uid}" in listing and f"done: hold it @{twin.uid}" in listing


def test_without_coordination_project_reads_refuse_naming_the_setting(certified_work):
    from science.config import ReadContext
    from science.dispatch import Dispatcher
    from science.loader import production_tree, resolve_handlers

    reads = ("projects", "project-show", *LISTINGS)
    decls = tuple(decl for decl in production_tree() if decl.name in reads)
    d = Dispatcher(decls, resolve_handlers(decls),
                   ReadContext.open(build_world_without_coordination(certified_work)))
    for command in reads:
        assert "coordination = false" in _refused(lambda: d.invoke(command, {}), "invalid-input").message


def test_listings_read_only_the_requested_kind_under_one_project(certified_work, monkeypatch):
    from science.config import ReadContext

    def unexpected_capture(*args):
        pytest.fail("project-owned listings do not need a shared-view capture")

    with coordination_rig(certified_work, (*NAMES, *LISTINGS), coordination=4) as (d, _):
        health, cancer = mint_project(d, "health"), mint_project(d, "cancer")
        for command in LISTINGS:
            _refused(lambda: d.invoke(command, {}), "no-current-project")
            _refused(lambda: d.invoke(command, {}, project="missing"), "unknown-project")
            assert d.invoke(command, {}, project="cancer").text == f"{command}: none\n"
        d.invoke("project-select", {"target": str(cancer)})
        d.invoke("note", {"name": "Cancer note", "body": "Evidence"})
        d.invoke("decide", {"name": "Cancer decision", "body": "Reason"})
        _task(d, "Cancer task")
        d.invoke("project-select", {"target": str(health)})
        d.invoke("note", {"name": "Health note", "body": "Evidence"})
        d.invoke("decide", {"name": "Health decision", "body": "Reason"})
        open_task = _task(d, "Health open task")
        done_task = _task(d, "Health done task")
        d.invoke("revise", {"address": done_task, "status": "done"})
        d.invoke("question", {"name": "Shared question", "query": QUERY})

        monkeypatch.setattr(ReadContext, "coordination_capture", unexpected_capture)
        notes = d.invoke("notes", {}).text
        decisions = d.invoke("decisions", {}).text
        tasks = d.invoke("tasks", {}).text
        assert notes.startswith("notes:\n") and notes.endswith(": Health note\n")
        assert decisions.startswith("decisions:\n") and decisions.endswith(": Health decision\n")
        assert len(notes.splitlines()) == len(decisions.splitlines()) == 2
        assert tasks == (
            f"tasks:\n  {done_task}: done: Health done task\n  {open_task}: open: Health open task\n"
        )

        for command, row in zip(LISTINGS, ("Cancer note", "Cancer decision", "open: Cancer task")):
            named = d.invoke(command, {}, project="cancer").text
            assert named == d.invoke(command, {}, project=str(cancer)).text
            assert named.endswith(f": {row}\n") and len(named.splitlines()) == 2
        assert d.selection == health


def test_the_project_reads_render_identically_through_the_cli_and_mcp(certified_work, capsys):
    """each new read, byte for byte, through both transports."""
    from helpers.world import open_rig, write_cli_config
    from science.cli import main
    from science.config import ReadContext, load_config
    from science.dispatch import Dispatcher
    from science.loader import production_tree, resolve_handlers
    from science.mcp import handle_request
    from test_mcp import rpc

    config_path = write_cli_config(certified_work)
    config = load_config(config_path)
    with open_rig(config, NAMES) as (writer, _):
        health = mint_project(writer, "health")
        writer.invoke("project-select", {"target": str(health)})
        writer.invoke("note", {"name": "Health note", "body": "Evidence"})
        writer.invoke("decide", {"name": "Health decision", "body": "Reason"})
        _task(writer, "Health task")
    declarations = production_tree()
    dispatcher = Dispatcher(declarations, resolve_handlers(declarations), ReadContext.open(config))
    for name, arguments, expected in (
        ("projects", {}, "health"),
        ("project-show", {"project": str(health)}, "health"),
        ("notes", {"project": "health"}, "Health note"),
        ("decisions", {"project": str(health)}, "Health decision"),
        ("tasks", {"project": "health"}, "open: Health task"),
    ):
        argv = [name, "--project", arguments["project"]] if arguments else [name]
        assert main([*argv, "--config", str(config_path)]) == 0
        cli_text = capsys.readouterr().out
        mcp_text = handle_request(rpc("tools/call", {"name": name, "arguments": arguments}),
                                  dispatcher, declarations)["result"]["content"][0]["text"]
        assert cli_text == mcp_text and expected in cli_text


def test_topics_and_notes_are_listed(certified_work):
    from helpers.research import MINT_COORDINATION, mint_coordination_handler, research_rig
    from helpers.world import build_two_corpus_world
    with research_rig(build_two_corpus_world(certified_work), NAMES,
                      extra=((MINT_COORDINATION, mint_coordination_handler),)) as (d, _):
        d._selection = mint_project(d)
        d.invoke("mint-coordination", {"kind": "topic", "name": "Synthesis", "body": "Topic", "query": QUERY})
        d.invoke("mint-coordination", {"kind": "note", "name": "Reading", "body": "Note"})
        text = d.invoke("project-show", {}).text
    assert "topics:\n" in text and ": Synthesis @" in text
    assert "notes:\n" in text and ": Reading\n" in text
    assert text.index("topics:\n") < text.index("notes:\n")


# --- the view sections over one capture ---------------------------------------------------------


def test_a_held_root_marks_only_the_view_sections_unevaluated(certified_work):
    """A writer holding a corpus must not hide a project's tasks."""
    from beliefs.corpus import _operation_lock_for
    with coordination_rig(certified_work, NAMES, coordination=4) as (d, ctx):
        mint_project(d, "health")
        d.invoke("project-select", {"target": "health"})
        hold = _task(d, "hold")
        d.invoke("question", {"name": "Does PHF19 track stage?", "query": QUERY})
        d.invoke("decide", {"name": "Use the coarse query", "body": "No vocabulary yet."})
        with _operation_lock_for(ctx.config.write_root):
            text = d.invoke("project-show", {}).text
    assert f"  {hold}: open: hold\n" in text and ": Use the coarse query\n" in text
    assert "views:\n  unevaluated: " in text and "Does PHF19 track stage?" not in text


def test_the_header_is_the_captured_revision_and_a_divergent_selection_refuses(certified_work):
    from helpers.world import fork_view
    with coordination_rig(certified_work, NAMES, coordination=4) as (d, ctx):
        health = mint_project(d, "health")
        d.invoke("project-select", {"target": "health"})
        revision = ctx.coordination().resolve(health).uid
        assert f"  revision: {revision}\n" in d.invoke("project-show", {}).text
        fork_view(ctx, health)
        refusal = _refused(lambda: d.invoke("project-show", {}), "kernel-refused")
    assert refusal.data["reason"] == "divergent-view"


def test_a_question_outside_the_region_is_not_shown(certified_work):
    with coordination_rig(certified_work, NAMES, coordination=4) as (d, _):
        mint_project(d, "health")
        d.invoke("project-select", {"target": "health"})
        d.invoke("question", {"name": "Elsewhere", "query":
                              "version: science.view-query.v1\nclauses:\n  - all:\n      - kinds: [dataset]\n"})
        text = d.invoke("project-show", {}).text
    assert "Elsewhere" not in text


# --- the overview: `full` false -----------------------------------------------------------------

WHEN = r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}"


def test_the_overview_distils_the_project_and_counts_what_it_leaves_out(certified_work):
    with coordination_rig(certified_work, NAMES, coordination=4) as (d, _):
        health = mint_project(d, "health")
        d.invoke("project-select", {"target": "health"})
        hold, run = _task(d, "hold"), _task(d, "run")
        d.invoke("revise", {"address": run, "status": "done"})
        d.invoke("question", {"name": "Does PHF19 track stage?", "query": QUERY})
        d.invoke("decide", {"name": "Use the coarse query", "body": "No disease vocabulary is bound yet."})
        full = d.invoke("project-show", {}).text
        assert d.invoke("project-show", {"full": True}).text == full
        text = d.invoke("project-show", {"full": False}).text
    assert re.match(
        f"## Project: health\nproject:\n  address: {health}\n  revised: {WHEN}\n  query: kinds proposition\n"
        f"open tasks:\n  {hold}: hold\n"
        "questions:\n  coord:[0-9a-f]{32}: Does PHF19 track stage\\? @[0-9a-f]{32}\n"
        "hypotheses, topics, themes: none\n"
        "recent:\n", text), text
    recent = text[text.index("recent:\n"):text.index("more:\n")].splitlines()[1:]
    assert all(re.fullmatch(rf"  coord:\S+: {WHEN} (task|question|decision) — .+", row) for row in recent), recent
    assert sorted(row.split(": ", 1)[1][17:] for row in recent) == [
        "decision — Use the coarse query", "question — Does PHF19 track stage?", "task — done: run", "task — open: hold"]
    assert text.endswith(
        "more:\n  decisions: 1\n  notes: 0\n  closed tasks: 1\n"
        "Set `full` (`--full`) to list every record with its address.\n")
    assert CANONICAL_QUERY not in text and "revision:" not in text


def test_the_overview_of_an_empty_project_says_so_in_three_lines(certified_work):
    with coordination_rig(certified_work, NAMES, coordination=4) as (d, _):
        d.invoke("project-select", {"target": str(mint_project(d, "health"))})
        text = d.invoke("project-show", {"full": False}).text
    assert text.endswith(
        "open tasks: none\nquestions, hypotheses, topics, themes: none\nrecent: none\n"
        "more:\n  decisions: 0\n  notes: 0\n  closed tasks: 0\n"
        "Set `full` (`--full`) to list every record with its address.\n")


def test_the_overview_keeps_the_newest_five_changes_newest_first(certified_work, monkeypatch):
    import science.commands.task as task

    ticks = iter(f"2026-01-{day:02d}T00:00:00Z" for day in range(1, 30))
    monkeypatch.setattr(task, "now", lambda: next(ticks))
    with coordination_rig(certified_work, NAMES, coordination=4) as (d, _):
        d.invoke("project-select", {"target": str(mint_project(d, "health"))})
        for name in "abcdefg":
            _task(d, name)
        text = d.invoke("project-show", {"full": False}).text
    recent = text[text.index("recent:\n"):text.index("more:\n")].splitlines()[1:]
    assert [row.split(": ", 1)[1][17:] for row in recent] == [f"task — open: {name}" for name in "gfedc"]
    assert [row.split(": ", 1)[1][:16] for row in recent] == [f"2026-01-{day:02d} 00:00" for day in (7, 6, 5, 4, 3)]


def test_the_overview_summarises_each_kind_of_query_predicate():
    from beliefs.view_query import parse_view_query
    from science.commands.project_show import query_summary

    def summary(*clauses):
        return query_summary(parse_view_query({"version": "science.view-query.v1", "clauses": list(clauses)}))

    addresses = {"all": [{"addresses": ["exposure-event:" + "a" * 64, "exposure-event:" + "b" * 64,
                                        "source:" + "c" * 64]}]}
    typed = {"all": [{"kinds": ["proposition", "dataset"]}, {"references-term": "term:x"}]}
    closure = {"all": [{"closure": {"anchor": "proposition:p-a", "predicates": ["supports"], "direction": "out"}}]}

    assert summary(typed) == "kinds dataset, proposition and references term:x"
    assert summary(closure) == "closure out from proposition:p-a over supports"
    # Clauses are alternatives: a record any one of them selects is in the project.
    assert summary(addresses, typed, closure) == (
        "any of: 2 exposure-event addresses, 1 source address; closure out from proposition:p-a over supports; "
        "kinds dataset, proposition and references term:x")
    assert summary() == "selects nothing"


def test_the_overview_orders_by_the_instant_and_prints_it_in_utc(certified_work, monkeypatch):
    """A recorded time may carry an offset or fractions of a second: neither its text
    order nor its local clock reading is the instant."""
    import science.commands.task as task

    ticks = iter(("2026-01-02T01:00:00Z", "2026-01-01T23:30:00.250-05:00"))
    monkeypatch.setattr(task, "now", lambda: next(ticks))
    with coordination_rig(certified_work, NAMES, coordination=4) as (d, _):
        d.invoke("project-select", {"target": str(mint_project(d, "health"))})
        _task(d, "early"), _task(d, "late")
        text = d.invoke("project-show", {"full": False}).text
    recent = text[text.index("recent:\n"):text.index("more:\n")].splitlines()[1:]
    assert [row.split(": ", 1)[1] for row in recent] == [
        "2026-01-02 04:30 task — open: late", "2026-01-02 01:00 task — open: early"]


def test_the_overview_breaks_a_tie_in_time_by_address(certified_work, monkeypatch):
    import science.commands.task as task

    monkeypatch.setattr(task, "now", lambda: "2026-01-01T00:00:00Z")
    with coordination_rig(certified_work, NAMES, coordination=4) as (d, _):
        d.invoke("project-select", {"target": str(mint_project(d, "health"))})
        made = [_task(d, name) for name in "abcd"]
        text = d.invoke("project-show", {"full": False}).text
    recent = text[text.index("recent:\n"):text.index("more:\n")].splitlines()[1:]
    assert [row.strip().split(": ", 1)[0] for row in recent] == sorted(made)


def test_the_overview_says_when_recent_leaves_out_views_it_could_not_evaluate(certified_work):
    from beliefs.corpus import _operation_lock_for
    with coordination_rig(certified_work, NAMES, coordination=4) as (d, ctx):
        d.invoke("project-select", {"target": str(mint_project(d, "health"))})
        d.invoke("question", {"name": "Does PHF19 track stage?", "query": QUERY})
        with _operation_lock_for(ctx.config.write_root):
            empty = d.invoke("project-show", {"full": False}).text
        hold = _task(d, "hold")
        with _operation_lock_for(ctx.config.write_root):
            text = d.invoke("project-show", {"full": False}).text
    assert "views:\n  unevaluated: " in empty and "Does PHF19 track stage?" not in empty
    assert "recent: none among the project's own records; views unevaluated\n" in empty
    assert "recent:" not in text and re.search(
        rf"recent, own records only:\n  {hold}: {WHEN} task — open: hold\nmore:\n", text), text


def test_the_overview_keeps_the_address_of_a_task_with_no_standing_revision(certified_work, monkeypatch):
    """Such a task has no name to stand for it, so its row is not one of the named ones."""
    from dataclasses import replace

    from beliefs.coordination import CoordinationAddress
    from beliefs.corpus import CoordinationResolver
    from science.commands import project_show
    from science.pretty import Presentation, render_pretty

    standing = CoordinationResolver.standing
    with coordination_rig(certified_work, NAMES, coordination=4) as (d, ctx):
        health = mint_project(d, "health")
        d.invoke("project-select", {"target": "health"})
        hold, lost = _task(d, "hold"), _task(d, "lost")
        monkeypatch.setattr(CoordinationResolver, "standing", lambda self, asked, *, project=None: {
            address: None if str(address) == lost else resolved
            for address, resolved in standing(self, asked, project=project).items()})
        text = d.invoke("project-show", {"full": False}).text
        report = project_show.handle(replace(ctx, selection=CoordinationAddress.parse(str(health))), full=False)
    assert f"open tasks:\n  {hold}: hold\ntasks wanting attention:\n  {lost}: no standing revision\n" in text
    shown = render_pretty(report, Presentation(width=200, identifiers=False))
    assert f"\n  {lost}  no standing revision\n" in shown and hold not in shown


def test_overview_counts_distinct_claims_once_and_keeps_conjunctions():
    from beliefs.view_query import parse_view_query
    from science.commands.project_show import query_summary

    addresses = {"addresses": ["source:b", "source:c"]}
    mixed = {"all": [{"addresses": ["source:a"]}, {"kinds": ["source"]}]}
    clauses = [mixed, {"all": [addresses]}, {"all": [{"addresses": ["source:b", "dataset:x"]}]},
               {"all": [addresses, addresses]}]
    query = parse_view_query({"version": "science.view-query.v1", "clauses": clauses})
    assert query_summary(query) == ("any of: 1 dataset address, 2 source addresses; 1 source address and kinds source; "
                                    "2 source addresses and 2 source addresses")


def test_many_claims_fit_the_overview_and_remain_in_the_paged_query(certified_work):
    import json
    from dataclasses import replace
    from helpers.reservation import event_facet, event_node, hold_record
    from helpers.world import build_fixture_world, open_rig

    cfg = build_fixture_world(certified_work)
    events = [hold_record(cfg.write_root, cfg.profile, event_node(
        event_facet(observer=f"reader-{i}", units=[]), actor="fixture")).id for i in range(41)]
    clauses = [{"all": [{"addresses": [event]}]} for event in sorted(events)]
    query = {"version": "science.view-query.v1", "clauses": clauses}
    with open_rig(cfg, (*NAMES, "project-claim", "exposure-log", "record")) as (d, _):
        import yaml

        initial = json.dumps({**query, "clauses": clauses[:-1]})
        reply = d.invoke("project", {"name": "many", "query": initial}).text
        project = re.search(r"address: (coord:[0-9a-f]{32})", reply)[1]
        d.invoke("project-select", {"target": str(mint_project(d, "other"))})
        selection = d.selection
        result = d.invoke("project-claim", {"target": project, "address": [max(events)]})
        pin = re.search(r"pinned: (\S+)", result.text)[1]
        assert d.selection == selection
        overview = d.invoke("project-show", {"full": False}, project="many").text
        assert "query: 41 exposure-event addresses\n" in overview and "any of" not in overview

        def complete(command, inputs, **options):
            d._decls[command] = replace(d._decls[command], output_budget=4096)
            page = d.invoke(command, inputs, **options).text
            parts = []
            while match := re.search(r"\n… truncated at \d+ bytes; continue with cursor (\S+)\n$", page):
                parts.append(page[:match.start()])
                assert len(parts) < 10
                page = d.invoke(command, inputs, cursor=match[1], **options).text
            assert parts
            return "".join([*parts, page])

        full = complete("project-show", {"full": True}, project="many")
        assert json.loads(re.search(r"^  query: (.+)$", full, re.M)[1]) == query
        record = complete("record", {"address": project})
        assert pin in record and yaml.safe_load(record.split("## query\n")[1].split("## body")[0]) == query
        log = complete("exposure-log", {"claimed": True}, project=project)
        assert f"claimed by: {pin}" in log and all(event in log for event in events)
