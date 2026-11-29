"""each proposition's evidence in its own
corpus, each corpus decoded under its own manifest's profile."""
import dataclasses
import json

import pytest

from beliefs.profile import compile_profile, shipped_base_contract, shipped_coordination, shipped_domain_contract
from beliefs.world import WorldConfig
from helpers.snapshot import snapshot
from helpers.world import (
    COORDINATION, DOMAINS, FIXTURE_AUTHORITY, build_two_corpus_walked_world, build_two_corpus_world,
    open_rig, write_two_corpus_config,
)
from science.commands.next import handle
from science.config import ReadContext, corpus_id_at, load_config
from science.refusal import Refused
from science.session import open_session

NAMES = ("claim", "spec", "project", "project-select", "next", "belief")
VERSION = "science.view-query.v1"


def _query(clause):
    return json.dumps({"version": VERSION, "clauses": [{"all": [clause]}]})


def _rows(text):
    return text.split("propositions:\n", 1)[1]


@pytest.fixture
def world(certified_worker_work):
    """The walked two-corpus world (`build_two_corpus_walked_world`), restored."""
    snap = snapshot(certified_worker_work, "two-corpus-walked", build_two_corpus_walked_world)
    snap.restore()
    return snap.value


@pytest.fixture
def two_corpora(certified_worker_work):
    """`build_two_corpus_world` alone, for refusals that read nothing the walk mints."""
    snap = snapshot(certified_worker_work, "two-corpus", build_two_corpus_world)
    snap.restore()
    return snap.value


def test_launcher_config_round_trips_v4_coordination(certified_work):
    config = build_two_corpus_world(certified_work, coordination=4)

    loaded = load_config(write_two_corpus_config(config))

    assert loaded.coordination == 4


def test_next_under_a_project_selecting_both_classifies_each_from_its_own_corpus(world):
    """The mutation that enumerates the write root only drops the archived row;
    the mutation that decodes the read mount under the writer's profile fails
    on the corpus-local `archive` operator. Rows sort by class, then id."""
    with open_rig(world, NAMES) as (d, _):
        d.invoke("project-select", {"target": "all three"})
        text = d.invoke("next", {}).text
    assert _rows(text) == (
        "  proposition:queued: ready: concept:disease-stage affects protein:EZH2\n"
        "  proposition:archived: assessed-not-admitted: concept:disease-stage affects protein:PHF19 (archived)\n"
        "  proposition:claimed: assessed-not-admitted: concept:disease-stage affects protein:PHF19\n"
    )


def test_the_unselected_session_reads_both_corpora_as_a_project_of_every_kind_does(world):
    """P5 across two corpora."""
    with open_rig(world, NAMES) as (d, _):
        unselected = _rows(d.invoke("next", {}).text)
        d.invoke("project-select", {"target": "all"})
        selected = _rows(d.invoke("next", {}).text)
    assert unselected == selected and "proposition:archived" in unselected


def test_next_opens_each_root_once_and_reduces_each_capture_once_however_many_rows(world, monkeypatch):
    """a read command's context opens every configured root once
    and reduces live queue inputs and captured epoch inputs once each."""
    import science.config
    import science.holdings
    from beliefs.corpus import ReadView

    opened, reduced = [], []

    class Counting:
        @staticmethod
        def opened_at(root):
            opened.append(root)
            return ReadView.opened_at(root)

    reduce = science.holdings.reduced_observations

    def counting_reduce(views, world_):
        reduced.append(len(views))
        return reduce(views, world_)

    with open_rig(world, NAMES) as (d, _):
        for target in (None, "all three"):
            if target is not None:
                d.invoke("project-select", {"target": target})
            opened.clear(), reduced.clear()
            with monkeypatch.context() as patch:
                patch.setattr(science.config, "ReadView", Counting)
                patch.setattr(science.holdings, "reduced_observations", counting_reduce)
                assert _rows(d.invoke("next", {}).text).count("\n") == 3
            assert sorted(map(str, opened)) == sorted(map(str, world.world.corpus_roots))
            assert reduced == [2, 2]


def test_belief_answers_for_each_corpus_proposition_whatever_is_selected(world):
    """The archive's under its own profile; the write root's with the archive
    mounted beside it. Both runs are minted under `MINIMAL_POLICY`, so neither
    assessment is eligible: the archive's is unverified and the write root's
    verification replays a minimal-policy run; each answer is read under its
    own corpus's profile."""
    from science.commands.belief import handle as belief
    ctx = ReadContext.open(world)
    for proposition in ("proposition:archived", "proposition:claimed"):
        report = belief(ctx, proposition=proposition)
        assert report[0].text == f"Belief: {proposition}"
        answer = dict(report[1].pairs)
        (key,) = ctx.claim_view(proposition).beliefs
        assert answer == {"key": key, "kind": "NoBelief", "reason": "no-eligible-assessment", "detail": ""}


def test_the_walked_write_path_minted_every_record_in_the_write_root(world):
    view = ReadContext.open(world).write_view()
    kinds = [node.kind for node in view.iter_stored()]
    assert kinds.count("run") == 2  # the original and verify's replay
    assert kinds.count("assessment") == 1 and kinds.count("verification") == 1


def test_a_sessionless_cli_read_mounts_both_corpora_each_under_its_own_profile(world, capsys):
    from science.cli import main
    assert main(["next", "--config", str(write_two_corpus_config(world))]) == 0
    out = capsys.readouterr().out
    assert "proposition:archived: assessed-not-admitted" in out and "proposition:queued: ready" in out


def test_activating_read_contracts_in_the_writer_is_refused_by_the_write_root_pins(two_corpora):
    world = two_corpora
    from science.contracts import load_contract_document
    base = shipped_base_contract()
    loaded = [load_contract_document(world.world.world_root.parent / name, base)[0]
              for name in ("testing.yaml", "archive.yaml")]
    widened = compile_profile(base, [shipped_domain_contract(ns) for ns in DOMAINS] + loaded,
                              coordination=shipped_coordination(COORDINATION))
    widened_config = dataclasses.replace(world, profile=widened)
    with pytest.raises(Refused) as caught:
        open_session(widened_config)
    assert caught.value.refusal.code == "invalid-input"
    assert "archive" in caught.value.refusal.message
    assert "read_contracts" in caught.value.refusal.message
    # A sessionless read asks the same pins before building its resolver.
    with pytest.raises(Refused) as sessionless:
        ReadContext.open(widened_config).coordination()
    assert sessionless.value.refusal.message == caught.value.refusal.message


def test_a_selected_record_no_configured_corpus_holds_refuses_naming_it(two_corpora):
    """The world admits the archive; a configuration mounting only the write
    root cannot read the row, and says so: the kernel's unknown address is the
    configuration's refusal, naming the address and `corpus_roots`."""
    world = two_corpora
    with open_rig(world, ("project",)) as (d, _):
        d.invoke("project", {"name": "archived", "query": _query({"addresses": ["proposition:archived"]})})
    narrowed = dataclasses.replace(world, world=WorldConfig(
        world.world.world_root, world.world.world_id, (world.write_root,)))
    with open_rig(narrowed, NAMES) as (d, _):
        d.invoke("project-select", {"target": "archived"})
        with pytest.raises(Refused) as caught:
            d.invoke("next", {})
    assert caught.value.refusal.code == "invalid-input"
    assert "proposition:archived" in caught.value.refusal.message
    assert "corpus_roots" in caught.value.refusal.message
    assert corpus_id_at(world.world.world_root.parent / "archive") in caught.value.refusal.message


def _twice(world, *, archive_title="twice"):
    from beliefs import stored
    from beliefs.root import open_corpus
    from helpers.world import archive_config
    node = stored.proposition_node("twice", title="twice", claim={"operator": "affects"})
    for cfg, title in ((world, "twice"), (archive_config(world), archive_title)):
        open_corpus(cfg.write_root, authority=FIXTURE_AUTHORITY, profile=cfg.profile).add(
            node.model_copy(update={"title": title}))


def test_equal_copies_in_two_corpora_answer_belief(world):
    from science.commands.belief import handle as belief
    from science.world_belief import publish_session_epoch
    _twice(world)
    publish_session_epoch(world)
    ctx = ReadContext.open(world)
    report = belief(ctx, proposition="proposition:twice")
    assert dict(report[1].pairs) == {"kind": "NoBelief", "reason": "no-eligible-assessment", "detail": ""}


def test_equal_copies_appear_once_in_unselected_next(world):
    from science.world_belief import publish_session_epoch
    _twice(world)
    publish_session_epoch(world)
    rows = handle(ReadContext.open(world), limit=None)[-1].pairs
    assert [value for ref, value in rows if ref == "proposition:twice"] == ["not-ready: twice"]


def test_unselected_next_still_refuses_differing_copies(two_corpora):
    _twice(two_corpora, archive_title="different content")
    ctx = ReadContext.open(two_corpora)
    with pytest.raises(Refused) as caught:
        handle(ctx, limit=None)
    assert caught.value.refusal.code == "invalid-input"
    assert "differ" in caught.value.refusal.message
    assert all(mount.corpus_id in caught.value.refusal.message for mount in ctx.mounts())


def test_equal_copies_allow_selected_next_to_reach_the_missing_address_check(two_corpora):
    """Equal copies pass the live capture; this fixture has no proposition:claimed,
    so the project's query reaches the kernel's missing-address check."""
    world = two_corpora
    _twice(world)
    with open_rig(world, NAMES) as (d, _):
        d.invoke("project", {"name": "claimed", "query": _query({"addresses": ["proposition:claimed"]})})
        d.invoke("project-select", {"target": "claimed"})
        with pytest.raises(Refused) as caught:
            d.invoke("next", {})
    assert caught.value.refusal.code == "kernel-refused"
    assert caught.value.refusal.data == {
        "kind": "SelectionRefused", "reason": "address-unknown", "refs": ["proposition:claimed"],
    }


def test_differing_copies_in_two_corpora_refuse_selected_next_as_the_kernel_duplicate_location(two_corpora):
    """The live capture refuses differing content at one address before the
    project's query applies, even when it selects an unrelated record."""
    world = two_corpora
    _twice(world, archive_title="different content")
    with open_rig(world, NAMES) as (d, _):
        d.invoke("project", {"name": "archived", "query": _query({"addresses": ["proposition:archived"]})})
        d.invoke("project-select", {"target": "archived"})
        with pytest.raises(Refused) as caught:
            d.invoke("next", {})
    assert caught.value.refusal.code == "kernel-refused"
    assert caught.value.refusal.data["kind"] == "AddressMapConflict"
    assert "proposition:twice" in caught.value.refusal.message
    assert all(corpus_id_at(root) in caught.value.refusal.message for root in world.world.corpus_roots)


def test_identical_copies_in_two_corpora_allow_selected_next_for_another_record(two_corpora):
    """Equal copies are multiple holders, so an unrelated selection can proceed."""
    world = two_corpora
    _twice(world)
    with open_rig(world, NAMES) as (d, _):
        d.invoke("project", {"name": "archived", "query": _query({"addresses": ["proposition:archived"]})})
        d.invoke("project-select", {"target": "archived"})
        text = d.invoke("next", {}).text
    assert _rows(text) == (
        "  proposition:archived: not-ready: concept:disease-stage affects protein:PHF19 (archived)\n"
    )


def test_a_read_mount_without_a_manifest_refuses_at_the_read_entry_points(two_corpora):
    """sessionless `belief` and unselected `next` name the
    root, never an internal error."""
    world = two_corpora
    from science.commands.belief import handle as belief
    empty = world.world.world_root.parent / "empty"
    empty.mkdir()
    ctx = ReadContext.open(dataclasses.replace(world, world=WorldConfig(
        world.world.world_root, world.world.world_id, world.world.corpus_roots + (empty,))))
    for call in (lambda: belief(ctx, proposition="proposition:archived"), lambda: handle(ctx, limit=None)):
        with pytest.raises(Refused) as caught:
            call()
        assert caught.value.refusal.code == "invalid-input" and str(empty) in caught.value.refusal.message


def test_each_corpus_lineage_reaches_the_evaluator(world):
    """Review fix round 1: the snapshot a mount's evaluation is supplied roots
    every dataset its runs read. The mutation that drops the holding corpus's
    lineage changes the belief input digest and nothing else visible."""
    from beliefs.dataset import dataset_address
    ctx = ReadContext.open(world)
    for proposition in ("proposition:archived", "proposition:claimed"):
        (key,) = ctx.claim_view(proposition).beliefs
        inputs = ctx.gather_inputs(proposition, key=key)
        read = {dataset_address(i.dataset) for run in inputs.runs.values() for i in run.inputs}
        assert read and read <= set(inputs.snapshot.roots)
