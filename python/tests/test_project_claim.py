"""A project assumes responsibility for exact world addresses in one guarded revision."""
import json
import re

import pytest
from beliefs import stored
from beliefs.permit import WritePermit
from beliefs.root import open_world
from beliefs.session import ScopedWriter, open_run_session
from helpers.research import add_shared_source, add_source, correct_source
from helpers.reservation import event_facet, stored_of, write_payload
from helpers.world import (
    FIXTURE_AUTHORITY, QUERY, build_fixture_world, build_two_corpus_world, coordination_rig,
    coordination_content, fork_view, kernel_writer, mint_project, mint_view, open_rig, write_cli_config,
)
from nodes.core.corpus import Corpus
from science.config import ReadContext, corpus_id_at, load_config
from science.dispatch import Dispatcher
from science.loader import production_tree, resolve_handlers
from science.refusal import Refused

COMMAND = "project-claim"
NAMES = ("project", "project-select", "question", "revise", "exposure-event", "exposure-log", COMMAND)
P = "proposition:p1"


def _clause(*addresses):
    return {"all": [{"addresses": list(addresses)}]}


def _query(*clauses):
    return json.dumps({"version": "science.view-query.v1", "clauses": clauses})


def _clauses(node):
    return node.facets["coordination"]["query"]["clauses"]


def _refuse(d, inputs, code, iid):
    with pytest.raises(Refused) as caught:
        d.invoke(COMMAND, inputs, invocation_id=iid)
    assert caught.value.refusal.code == code
    assert d._session.invocation_acts(iid) == ()
    return caught.value.refusal.data


def test_merge_keeps_multiplicity_and_checks_only_single_predicate_clauses(certified_work):
    cfg = build_two_corpus_world(certified_work)
    a, b, c, e = [add_source(cfg, "corpus", str(i), pmid=str(i)).id for i in range(1, 5)]
    with open_rig(cfg, NAMES) as (d, ctx):
        project = mint_project(d)
        mixed = {"all": [{"addresses": [b]}, {"kinds": ["source"]}]}
        intersection = {"all": [{"addresses": [c]}, {"addresses": [b, c]}]}
        query = _query(_clause(a), _clause(a), mixed, intersection, _clause(e))
        d.invoke("revise", {"address": str(project), "body": "retain this", "query": query})
        before = ctx.coordination().resolve(project)
        args = dict(target=str(project), address=[e, b, a, c, b], expected_revision=before.uid)
        reply = d.invoke(COMMAND, args, invocation_id="batch")
        after = ctx.coordination().resolve(project)
        assert (after.title, after.body) == ("health", "retain this")
        assert f"pinned: {project}@{after.uid}" in reply.text
        assert len(d._session.invocation_acts("batch")) == 1
        clauses = list(_clauses(after))
        clauses.remove(_clause(*sorted([b, c])))
        assert clauses == _clauses(before) and len(clauses) == 5
        assert d.invoke(COMMAND, args, invocation_id="batch").text == reply.text
        for changed in (args["address"][:-1], args["address"][::-1]):
            with pytest.raises(Refused, match="input-mismatch"):
                d.invoke(COMMAND, dict(args, address=changed), invocation_id="batch")
        assert _refuse(d, args, "invalid-input", "old") == {
            "reason": "stale-revision", "expected": before.uid, "actual": after.uid}
        again = dict(args, expected_revision=after.uid)
        assert d.invoke(COMMAND, again, invocation_id="repeat").text == ""
        assert d._session.invocation_acts("repeat") == ()
        d.invoke("project-select", {"target": str(mint_project(d, "other"))})
        d.invoke("revise", {"address": str(project), "query": QUERY})
        removed = ctx.coordination().resolve(project)
        assert d.invoke(COMMAND, again, invocation_id="repeat").text == ""
        assert d.invoke(COMMAND, args, invocation_id="batch").text == reply.text
        assert ctx.coordination().resolve(project).uid == removed.uid
        assert d._session.invocation_acts("repeat") == ()


def test_target_guard_and_batch_validation_precede_any_act(certified_work):
    with coordination_rig(certified_work, NAMES, coordination=4) as (d, ctx):
        project = mint_project(d)
        tip = ctx.coordination().resolve(project)
        args = dict(target=str(project), address=[P])
        bad = [dict(target=value) for value in ("health", str(project.pinned(tip.uid)), f"{project}/{tip.uid}")]
        bad += [dict(expected_revision=value) for value in ("", "F" * 32, "a" * 31)]
        bad += [dict(address=value) for value in ([], [""], [P, "source:"], [str(project)], ["bad:x"], P)]
        for i, change in enumerate(bad):
            _refuse(d, args | change, "invalid-input", f"invalid-{i}")
        for i, target in enumerate(("coord:" + "f" * 32, str(mint_view(d)))):
            _refuse(d, dict(args, target=target), "unknown-project", f"absent-{i}")
        with pytest.raises(Refused, match="invalid-input"):
            d.invoke(COMMAND, args, project=str(project))
        sibling = fork_view(ctx, project)
        assert _refuse(d, args, "kernel-refused", "fork") == {
            "kind": "CoordinationRefused", "reason": "divergent-view", "tips": sorted([tip.uid, sibling.uid])}


def test_new_addresses_resolve_exactly_and_fail_as_a_batch(certified_work):
    cfg = build_two_corpus_world(certified_work)
    old = add_source(cfg, "corpus", "old", pmid="12")
    live = correct_source(cfg, old.id, pmid="13")
    same = add_shared_source(cfg, "same", pmid="14")
    different = add_source(cfg, "corpus", "first", pmid="15")
    Corpus(cfg.write_root.parent / "archive").add(stored.source_node(title="other", identifiers={"pmid": "15"}))
    with open_rig(cfg, NAMES) as (d, ctx):
        project = mint_project(d)
        before = ctx.coordination().resolve(project)
        args = dict(target=str(project), address=["source:z", old.id, same.id, "source:a"])
        assert _refuse(d, args, "invalid-input", "missing") == {
            "unresolved": ["source:a", "source:z"], "live": {old.id: live.id}}
        with pytest.raises(Refused, match="copies differ"):
            d.invoke(COMMAND, dict(args, address=[same.id, different.id]), invocation_id="conflict")
        assert d._session.invocation_acts("conflict") == ()
        assert ctx.coordination().resolve(project).uid == before.uid
        d.invoke(COMMAND, dict(args, address=[same.id]))
        assert _clause(same.id) in _clauses(ctx.coordination().resolve(project))


def test_historical_members_are_never_looked_up_again(certified_work, monkeypatch):
    from beliefs.corpus import ReadView

    cfg = build_two_corpus_world(certified_work)
    old = add_source(cfg, "corpus", "old", pmid="12").id
    fresh = add_source(cfg, "corpus", "new", pmid="14").id
    archived = "proposition:archived"
    with open_rig(cfg, NAMES) as (d, ctx):
        project = mint_project(d)
        other = mint_project(d, "other")
        args = dict(target=str(project), address=[old, archived])
        d.invoke(COMMAND, args)
        previous = ctx.coordination().resolve(project)
    correct_source(cfg, old, pmid="13")
    with open_rig(cfg, NAMES) as (d, ctx):
        open_world(cfg.world, authority=FIXTURE_AUTHORITY).retire(corpus_id_at(cfg.write_root.parent / "archive"))
        assert _refuse(d, dict(target=str(other), address=[archived]), "invalid-input", "retired") == {
            "unresolved": [archived]}
        holds = ReadView.holds
        checked = []

        def check(view, ref):
            checked.append(ref)
            assert ref not in (old, archived)
            return holds(view, ref)

        monkeypatch.setattr(ReadView, "holds", check)
        assert d.invoke(COMMAND, args).text == ""
        d.invoke(COMMAND, dict(args, address=[fresh, old, archived]))
        assert fresh in checked
        clauses = list(_clauses(ctx.coordination().resolve(project)))
        clauses.remove(_clause(fresh))
        assert clauses == _clauses(previous)


def test_corrupt_tip_closes_refused_even_for_a_noop(certified_work, monkeypatch):
    with coordination_rig(certified_work, NAMES) as (d, ctx):
        project = mint_project(d)
        args = dict(target=str(project), address=[P])
        d.invoke(COMMAND, args)
        resolver = type(ctx.coordination())
        tips = resolver.tips

        def damaged(self, address):
            result = tips(self, address)
            result[0].node.facets["coordination"]["query"]["version"] = "broken"
            return result

        with monkeypatch.context() as fault:
            fault.setattr(resolver, "tips", damaged)
            assert _refuse(d, args, "kernel-refused", "bad") == {"kind": "MalformedRecord"}
        assert _refuse(d, args, "kernel-refused", "bad") == {"kind": "MalformedRecord"}


def test_another_session_recovers_an_unattached_event_and_repeats_safely(certified_work, tmp_path):
    cfg = build_fixture_world(certified_work)
    with open_rig(cfg, NAMES) as (d, ctx):
        project = mint_project(d)
        original = ctx.coordination().resolve(project)
        d.invoke("exposure-event", {"payload": write_payload(tmp_path, event_facet(units=[]))})
        event, = stored_of(ctx, "exposure-event")
        args = dict(target=str(project), address=[event])
        _refuse(d, dict(args, address=[event, "dataset:gone"]), "invalid-input", "partial")
        assert ctx.coordination().resolve(project).uid == original.uid
    with open_rig(cfg, NAMES) as (other, ctx):
        other.invoke(COMMAND, dict(args, expected_revision=original.uid))
        claimed = ctx.coordination().resolve(project)
    with open_rig(cfg, NAMES) as (d, ctx):
        assert _refuse(d, dict(args, expected_revision=original.uid), "invalid-input", "stale") == {
            "reason": "stale-revision", "expected": original.uid, "actual": claimed.uid}
        assert d.invoke(COMMAND, args, invocation_id="again").text == ""
        assert d._session.invocation_acts("again") == ()
        assert _clauses(ctx.coordination().resolve(project)).count(_clause(event)) == 1
        log = d.invoke("exposure-log", {"claimed": True}, project=str(project)).text
        assert event in log and f"claimed by: {project}@{claimed.uid}" in log
        assert stored_of(ctx, "exposure-event") == [event]


def test_predecessor_lost_at_commit_never_rebases(certified_work, monkeypatch):
    with coordination_rig(certified_work, NAMES) as (d, ctx):
        project = mint_project(d)
        competing = {"all": [{"kinds": ["source"]}]}
        original = ScopedWriter.revise_coordination
        other = kernel_writer(ctx.config)
        before = ctx.coordination().resolve(project)

        def race(writer, *args, **kwargs):
            monkeypatch.setattr(ScopedWriter, "revise_coordination", original)
            other.revise_coordination("project", project, predecessors=[before.uid],
                                      content=coordination_content("project", query=json.loads(_query(competing))))
            return original(writer, *args, **kwargs)

        monkeypatch.setattr(ScopedWriter, "revise_coordination", race)
        args = dict(target=str(project), address=[P])
        with pytest.raises(Refused) as caught:
            d.invoke(COMMAND, args, invocation_id="loser")
        assert caught.value.refusal.code == "kernel-refused"
        assert caught.value.refusal.data["kind"] == "PredecessorNotStanding"
        assert _clauses(ctx.coordination().resolve(project)) == [competing]
        assert not any(act.record_ids for act in d._session.invocation_acts("loser"))


def test_failed_close_leaves_evidence_and_an_open_id(certified_work, monkeypatch):
    with coordination_rig(certified_work, NAMES) as (d, ctx):
        project = mint_project(d)
        args = dict(target=str(project), address=[P])

        def fail(*args):
            raise OSError("close interrupted")

        with monkeypatch.context() as fault:
            fault.setattr(d, "_close_invocation", fail)
            with pytest.raises(OSError, match="close interrupted"):
                d.invoke(COMMAND, args, invocation_id="lost")
        with pytest.raises(Refused, match="outcome-unknown"):
            d.invoke(COMMAND, args, invocation_id="lost")
        assert len(d._session.invocation_acts("lost")) == 1
        assert _clauses(ctx.coordination().resolve(project)).count(_clause(P)) == 1


def test_noop_still_needs_a_writer_and_coordination_permit(certified_work):
    cfg = build_fixture_world(certified_work)
    with open_rig(cfg, NAMES) as (d, ctx):
        args = dict(target=str(mint_project(d)), address=[P])
        d.invoke(COMMAND, args)
    decls = production_tree()
    handlers = resolve_handlers(decls)
    with pytest.raises(Refused, match="permit-exceeded"):
        Dispatcher(decls, handlers, ctx).invoke(COMMAND, args)
    session = open_run_session(cfg.world, cfg.operations_root, write_root=cfg.write_root,
                               profile=cfg.profile, ceiling=WritePermit(frozenset(), frozenset()))
    try:
        limited = Dispatcher(decls, handlers, ReadContext.open(cfg), session=session)
        _refuse(limited, args, "permit-exceeded", "denied")
    finally:
        session.close()


def test_cli_repeated_addresses_and_empty_success_in_both_modes(certified_work, short_tmp, capsys):
    import threading
    from science.cli import main
    from science.serve import serve

    config = write_cli_config(certified_work, service_socket=short_tmp / "service.sock")
    cfg = load_config(config)
    with open_rig(cfg, NAMES) as (d, ctx):
        project = mint_project(d)
        before = ctx.coordination().resolve(project)
    server = serve(cfg, cfg.service_socket)
    runner = threading.Thread(target=server.serve_forever)
    runner.start()
    try:
        args = [COMMAND, "--config", str(config), "--target", str(project), "--address", P, "--address", P]
        assert main([*args, "--expected-revision", before.uid]) == 0
        assert "[project]" in capsys.readouterr().out
        assert main([*args, "--invocation-id", "repeat"]) == 0
        plain = capsys.readouterr()
        assert plain.out == "" and json.loads(plain.err) == {"invocation_id": "repeat"}
        assert main([*args, "--invocation-id", "pretty", "--pretty"]) == 0
        pretty = capsys.readouterr()
        assert pretty.out == "" and pretty.err.strip() == "invocation pretty"
    finally:
        server.shutdown()
        runner.join()
        server.server_close()
    closes = [json.loads(line) for ledger in (cfg.operations_root / "sessions").glob("*/ledger.v1")
              for line in ledger.read_text().splitlines()]
    assert [row["outcome"] for row in closes if row["line"] == "invocation-close"
            and row["invocation"] in {"repeat", "pretty"}] == [{"done": []}, {"done": []}]


def test_mcp_claim_binds_target_and_list(certified_work):
    from science.mcp import handle_request, tool_schema
    from test_mcp import rpc

    decls = production_tree()
    schema = tool_schema(next(decl for decl in decls if decl.name == COMMAND))["inputSchema"]
    assert set(schema["required"]) == {"target", "address"}
    assert schema["properties"]["address"]["type"] == "array"
    assert "project" not in schema["properties"]
    with coordination_rig(certified_work, NAMES) as (d, ctx):
        project = mint_project(d)
        args = dict(target=str(project), address=[P], expected_revision=ctx.coordination().resolve(project).uid)
        request = rpc("tools/call", {"name": COMMAND, "arguments": args})
        reply = handle_request(request, d, decls)["result"]
        assert not reply["isError"]
        after = ctx.coordination().resolve(project)
        assert f"pinned: {project}@{after.uid}" in reply["content"][0]["text"]
        assert _clause(P) in _clauses(after)


def test_read_failure_stops_the_scan_and_closes_with_the_kernel_error(certified_work, monkeypatch):
    from beliefs.corpus import ReadView
    from nodes.core.errors import RefError

    with coordination_rig(certified_work, NAMES) as (d, ctx):
        project = mint_project(d)
        before = ctx.coordination().resolve(project)
        args = dict(target=str(project), address=["source:z", P, "dataset:missing", P])
        checked = []

        def fail(view, ref):
            checked.append(ref)
            if ref == P:
                raise RefError("damaged reference")
            return False

        with monkeypatch.context() as fault:
            fault.setattr(ReadView, "holds", fail)
            assert _refuse(d, args, "kernel-refused", "read") == {"kind": "RefError"}
        assert checked == ["dataset:missing", P]
        assert _refuse(d, args, "kernel-refused", "read") == {"kind": "RefError"}
        assert ctx.coordination().resolve(project).uid == before.uid
