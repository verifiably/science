"""The shared-questions design's §10 walk (S1–S12, S11a) through the production dispatcher,
on two admitted coordination-v4 corpora A and B.

Configurations: `ab` mounts both and writes A; `b_only` mounts and writes B alone (its
captures miss admitted A); `ba` mounts both and writes B (S11a's setup, and the kernel
writer that seeds a fork the incomplete session cannot reach)."""
import hashlib
import itertools
import json
import re
from dataclasses import replace

import pytest
from beliefs import stored
from beliefs.coordination import CoordinationAddress, coordination_revision, inclusion_address
from beliefs.corpus import ReadView
from beliefs.session.ledger import open_ledger_reader
from nodes.core.corpus import Corpus

from helpers.world import (build_shared_view_world, coordination_content, fixture_proposition_node,
                           fixture_source_node, kernel_writer, open_rig, short_socket)
from science.refusal import Refused

NAMES = ("project", "project-select", "projects", "project-show", "question", "hypothesis", "topic",
         "task", "decide", "note", "revise", "record", "views", "include")
EMPTY = "version: science.view-query.v1\nclauses: []\n"
ADDRESS = re.compile(r"\[(\w+)\] (\w+):([0-9a-f]{32})\.(?:([0-9a-f]{32})\.)?([0-9a-f]{32})")


def q(*addresses, kinds=None):
    predicate = {"kinds": list(kinds)} if kinds else {"addresses": list(addresses)}
    return json.dumps({"version": "science.view-query.v1", "clauses": [{"all": [predicate]}]})


def minted(out):
    """The minted record's unpinned coordination address and uid."""
    _, kind, root, local, uid = ADDRESS.search(out.text).groups()
    return CoordinationAddress(root, local), uid


def sections(text):
    """KeyVals blocks of a rendered report: title → {key: value}."""
    found, current = {}, None
    for line in text.splitlines():
        if line and not line.startswith(" ") and line.endswith(":"):
            current = found.setdefault(line[:-1], {})
        elif line.startswith("  ") and current is not None and ": " in line:
            key, _, value = line.strip().partition(": ")
            current[key] = value
    return found


def world_digest(cfg):
    """What beliefs read: every world record's identity in every configured root."""
    from beliefs.world.registry import content_identity

    rows = sorted((str(root), node.id, content_identity(node)) for root in cfg.world.corpus_roots
                  for node in ReadView.opened_at(root).iter_stored() if node.kind in stored.WORLD_KINDS)
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()


def refusal(call):
    with pytest.raises(Refused) as caught:
        call()
    return caught.value.refusal


def stored_ids(cfg):
    return sorted(node.id for root in cfg.world.corpus_roots for node in ReadView.opened_at(root).iter_stored())


def act_count(dispatcher, cfg):
    return len(open_ledger_reader(cfg.operations_root, dispatcher._session.session_id).acts())


class Acting:
    """A dispatcher whose every successful write is checked against S8: no act moves the
    world records belief reads."""

    def __init__(self, dispatcher, cfg):
        self.d, self.cfg = dispatcher, cfg

    def __call__(self, command, inputs, **kwargs):
        before = world_digest(self.cfg)
        out = self.d.invoke(command, inputs, **kwargs)
        assert world_digest(self.cfg) == before, f"S8: {command} moved the world records"
        return out

    def select(self, project):
        return self("project-select", {"target": str(project)})

    def views(self, **inputs):
        return sections(self.d.invoke("views", inputs).text)


RECORDS = {"a": tuple(fixture_proposition_node(slug) for slug in ("pa1", "pa2")),
           "b": tuple(fixture_proposition_node(slug) for slug in ("pb1", "pb2"))}


@pytest.fixture()
def configs(certified_work):
    ab, b_only = build_shared_view_world(certified_work, records=RECORDS)
    ba = replace(ab, write_root=b_only.write_root, operations_root=certified_work / "ops-ba",
                 service_socket=short_socket(certified_work / "ba"))
    return ab, b_only, ba


def test_s1_to_s10_and_s12(configs):
    ab, b_only, ba = configs
    with open_rig(ab, NAMES) as (raw, ctx):
        d = Acting(raw, ab)
        health = minted(d("project", {"name": "health", "query": q(*(f"proposition:{s}" for s in ("pa1", "pa2", "pb1", "pb2")))}))[0]
        cancer = minted(d("project", {"name": "cancer", "query": q("proposition:pa1", "proposition:pa2")}))[0]
        myeloma = minted(d("project", {"name": "multiple-myeloma", "query": q("proposition:pa1")}))[0]
        d.select(health)
        task = minted(d("task", {"name": "hold the matrix", "body": "keep it"}))[0]
        d("decide", {"name": "use the coarse query", "body": "no vocabulary yet"})
        d("note", {"name": "reading", "body": "read it", "about": ["proposition:pa1"]})
        own = {title: sections(raw.invoke("project-show", {}).text)[title]
               for title in ("open tasks", "decisions", "notes")}

        # S1: asked once with health selected; shown under all three by overlap, one partial
        question, uid1 = minted(d("question", {"name": "Does PHF19 track stage?",
                                              "query": q("proposition:pa1", "proposition:pb2")}))
        assert not ctx.coordination().standing("inclusion")  # asking writes no inclusion
        for project in (health, cancer, myeloma):
            d.select(project)
            assert str(question) in d.views()["shown"]
        assert "1 shared: proposition:pa1" in d.views()["shown"][str(question)]  # myeloma: partial
        assert set(d.views(of=str(question))["shows"]) == {str(health), str(cancer), str(myeloma)}

        # S2: a revise with myeloma selected is the tip `record` returns with health selected
        _, uid2 = minted(d("revise", {"address": str(question), "body": "edited from myeloma"}))
        d.select(health)
        record = raw.invoke("record", {"address": str(question)}).text
        assert f"pinned: {question}@{uid2}" in record and uid1 not in record.split("pinned:")[1].split("\n")[0]
        (tip,) = ctx.coordination().tips(question)
        assert tip.node.uid == uid2 and tip.predecessors == (f"question:{question.root}.{uid1}",)

        # S3a: late edits land on the standing tip; the chain keeps every revision
        late, first = minted(d("hypothesis", {"name": "PHF19 rises", "query": q("proposition:pa1")}))
        d("revise", {"address": str(late), "name": "PHF19 rises with stage"})
        d("revise", {"address": str(late), "body": "and falls in remission"})
        (tip,) = ctx.coordination().tips(late)
        assert (tip.node.title, tip.node.body) == ("PHF19 rises with stage", "and falls in remission")
        chain, node = [], tip.node
        while node is not None:
            chain.append(node.uid)
            edges = [r.target for r in node.relations if r.predicate == stored.SUPERSEDES]
            node = ctx.coordination().revision(edges[0].rsplit(".", 1)[-1]) if edges else None
        assert len(chain) == 3 and chain[-1] == first

        # S4: an empty view shows nowhere, lists unselected, shows where included
        empty, _ = minted(d("question", {"name": "What is PHF19 for?", "query": EMPTY}))
        for project in (health, cancer, myeloma):
            d.select(project)
            assert str(empty) not in d.views().get("shown", {})
        raw.invoke("project-select", {"clear": True})
        assert str(empty) in d.views()["views"]
        d.select(health)
        d("include", {"address": str(empty)})
        assert d.views()["shown"][str(empty)].endswith("— included")

        # S5 (complete half): a complete read finding a record refuses subject-not-empty
        before = stored_ids(ab), act_count(raw, ab)
        refused = refusal(lambda: raw.invoke("include", {"address": str(late)}))
        assert refused.data["reason"] == "subject-not-empty"
        assert (stored_ids(ab), act_count(raw, ab)) == before

        # S6a: an inclusion lapses when its view gains a subject, and the row reasons by overlap
        d.select(myeloma)
        lapsing, _ = minted(d("question", {"name": "lapsing", "query": EMPTY}))
        d("include", {"address": str(lapsing)})
        d("revise", {"address": str(lapsing), "query": q("proposition:pb1")})
        listing = d.views()
        assert str(lapsing) in listing["lapsed inclusions"] and str(lapsing) not in listing.get("shown", {})
        d("revise", {"address": str(lapsing), "query": q("proposition:pa1")})
        assert "1 shared: proposition:pa1" in d.views()["shown"][str(lapsing)]

        # S10: a refused view is unevaluated (also under a project whose region is empty); a
        # project whose own query refuses refuses `views` but is named for an empty view it includes
        broken, _ = minted(d("question", {"name": "broken", "query": q("proposition:never-held")}))
        void = minted(d("project", {"name": "void", "query": EMPTY}))[0]
        refusing = minted(d("project", {"name": "refusing", "query": EMPTY}))[0]
        for project in (myeloma, void):
            d.select(project)
            assert str(broken) in d.views()["unevaluated"]
        d.select(refusing)
        d("include", {"address": str(empty)})
        d("revise", {"address": str(refusing), "query": q("proposition:never-held")})
        assert refusal(lambda: raw.invoke("views", {})).code == "kernel-refused"
        reverse = d.views(of=str(empty))
        assert str(refusing) in reverse["included"] and "address-unknown" in reverse["undetermined"][str(refusing)]
        assert refusal(lambda: raw.invoke("views", {"of": str(broken)})).code == "kernel-refused"

        # S12: every pair each read reports is §6.3's row for its overlap and effect
        b_writer = kernel_writer(b_only)
        original = b_writer.mint_coordination("question", content=coordination_content(
            "question", name="divergent", query={"version": "science.view-query.v1", "clauses": []}))
        divergent = coordination_revision(original, shared_view_kinds=("question",)).address
        d.select(void)
        d("include", {"address": str(divergent)})
        d("revise", {"address": str(divergent), "query": q("proposition:pa1")})
        b_writer.revise_coordination("question", divergent, predecessors=(original.uid,), content=coordination_content(
            "question", name="divergent", query=json.loads(q("proposition:never-held"))))
        assert len(ctx.coordination().tips(divergent)) == 2
        assert "address-unknown" in d.views()["unevaluated"][str(divergent)]
        check_s12(raw, ctx, projects=(health, cancer, myeloma, void),
                  views=(question, late, empty, lapsing, broken, divergent))

        # S9: the project's own sections are unchanged, and print while the capture refuses
        from beliefs.corpus import _operation_lock_for
        d.select(health)
        after = sections(raw.invoke("project-show", {}).text)
        assert {title: after[title] for title in own} == own and str(task) in after["open tasks"]
        with _operation_lock_for(b_only.write_root):
            held = sections(raw.invoke("project-show", {}).text)
        assert "unevaluated" in held["views"] and {title: held[title] for title in own} == own

        # S11 (dispatch half): a change inside the capture refuses the whole read
        from beliefs.errors import CaptureDrift
        from beliefs.world import live
        original = live.capture_coordination

        def drifting(*args, **kwargs):
            raise CaptureDrift("moved inside the hold")

        live.capture_coordination = drifting
        try:
            assert refusal(lambda: raw.invoke("views", {})).data["kind"] == "CaptureDrift"
        finally:
            live.capture_coordination = original
        listing = sections(raw.invoke("views", {}).text)
        states = {key: value for key, value in listing["selection"].items() if key.startswith(("mounted ", "live "))}
        for root in ab.world.corpus_roots:
            from beliefs.world import registry
            corpus = ReadView.opened_at(root).corpus_id
            assert states[f"mounted {corpus}"] == states[f"live {corpus}"] == registry.corpus_state_identity(root)

    # S3b: a genuine fork from an original tip in B, visible to AB and repaired to one
    with open_rig(b_only, NAMES) as (braw, _):
        b = Acting(braw, b_only)
        forked, original = minted(b("question", {"name": "forked", "query": q("proposition:pb1")}))
    with open_rig(ab, NAMES) as (raw, _):
        _, left = minted(Acting(raw, ab)("revise", {"address": str(forked), "body": "from A"}))
    with open_rig(b_only, NAMES) as (braw, _):
        _, right = minted(Acting(braw, b_only)("revise", {"address": str(forked), "body": "from B"}))
    with open_rig(ab, NAMES) as (raw, ctx):
        d = Acting(raw, ab)
        text = raw.invoke("record", {"address": str(forked)}).text
        assert left in text and right in text
        divergent = refusal(lambda: raw.invoke("revise", {"address": str(forked), "name": "x"}))
        assert divergent.data == {"kind": "CoordinationRefused", "reason": "divergent-view",
                                  "tips": sorted([left, right])}
        for uid, body in ((left, "from A"), (right, "from B")):
            pinned = raw.invoke("record", {"address": f"{forked}@{uid}"}).text
            assert f"pinned: {forked}@{uid}" in pinned and body in pinned and pinned.count("pinned:") == 1
        _, repair = minted(d("revise", {"address": str(forked), "name": "forked", "body": "both",
                                         "query": q("proposition:pb1"), "repair": True}))
        (tip,) = ctx.coordination().tips(forked)
        assert tip.node.uid == repair and sorted(tip.predecessors) == sorted(
            f"question:{forked.root}.{uid}" for uid in (left, right))

    # S5 (incomplete half) and S6c, with inputs in B
    with open_rig(b_only, NAMES) as (braw, bctx):
        b = Acting(braw, b_only)
        in_b = minted(b("project", {"name": "in B", "query": q("proposition:pb1")}))[0]
        b.select(in_b)
        nothing, _ = minted(b("question", {"name": "nothing yet", "query": EMPTY}))
        witnessed, _ = minted(b("question", {"name": "selects pb1", "query": q("proposition:pb1")}))
        sourced, _ = minted(b("question", {"name": "about sources", "query": q(kinds=["source"])}))
        for view in (nothing, witnessed):
            before = stored_ids(b_only), act_count(braw, b_only)
            assert refusal(lambda: braw.invoke("include", {"address": str(view)})).data["reason"] == "subject-unknown"
            assert (stored_ids(b_only), act_count(braw, b_only)) == before
    kernel_writer(b_only).mint_coordination(  # S6c's inclusion, placed in B at the kernel writer
        "inclusion", project=in_b, content=coordination_content("inclusion", target=str(sourced), status="included"))
    Corpus(ab.write_root).add(fixture_source_node("arrives-in-a"))  # a record its query selects, outside in B's region
    with open_rig(ab, NAMES) as (raw, _):
        d = Acting(raw, ab)
        d.select(in_b)
        assert str(sourced) in d.views()["lapsed inclusions"]
    with open_rig(b_only, NAMES) as (braw, _):
        b = Acting(braw, b_only)
        b.select(in_b)
        forward = b.views()
        assert str(sourced) in forward["effect undetermined"] and str(sourced) not in forward.get("shown", {})
        reverse = b.views(of=str(sourced))
        assert str(in_b) in reverse["effect undetermined"] and "included" not in reverse

    # S6b: a repeat writes nothing; a forked inclusion is marked divergent and one withdrawal repairs it
    with open_rig(b_only, NAMES) as (braw, _):
        b = Acting(braw, b_only)
        b.select(in_b)
        both, _ = minted(b("question", {"name": "included twice", "query": EMPTY}))
    with open_rig(ab, NAMES) as (raw, ctx):
        d = Acting(raw, ab)
        d.select(in_b)
        d("include", {"address": str(both)})
        assert refusal(lambda: raw.invoke("include", {"address": str(both)})).data["reason"] == "unchanged"
        d("include", {"address": str(both), "withdraw": True})
        assert refusal(lambda: raw.invoke("include", {"address": str(both), "withdraw": True})).data["reason"] == "unchanged"
        d("include", {"address": str(both)})
    kernel_writer(b_only).mint_coordination(  # an inclusion of the same pair written where A is not seen
        "inclusion", project=in_b, content=coordination_content("inclusion", target=str(both), status="included"))
    with open_rig(ab, NAMES) as (raw, ctx):
        d = Acting(raw, ab)
        d.select(in_b)
        assert len(ctx.coordination().tips(inclusion_address(in_b, both))) == 2
        assert "(inclusion divergent)" in raw.invoke("views", {}).text
        d("include", {"address": str(both), "withdraw": True})
        (tip,) = ctx.coordination().tips(inclusion_address(in_b, both))
        assert tip.node.facets["coordination"]["status"] == "withdrawn" and len(tip.predecessors) == 2

    # S7: no command copies a view
    from science.loader import production_tree
    assert "reuse" not in {declaration.name for declaration in production_tree()}


# --- S12's independent oracle ----------------------------------------------------------------


def placement_oracle(p_tips, p_sel, p_refused, v_tips, v_sel, v_refused, inclusion, complete):
    """§6.3, restated from rule-cases.py: (overlap, effect, shows)."""
    pe, pn = bool(p_tips) and not p_refused, bool(p_sel)
    ve, vn = bool(v_tips) and not v_refused, bool(v_sel)
    if p_sel & v_sel:
        overlap = "yes"
    elif (pe and not pn) or (ve and not vn) or not v_tips or (pe and ve):
        overlap = "no"
    else:
        overlap = "undetermined"
    if inclusion != "included":
        effect = "none"
    elif not v_tips:
        effect = "target-unresolved"
    elif vn:
        effect = "lapsed"
    elif not ve:
        effect = "undetermined-refused"
    else:
        effect = "in-effect" if complete else "undetermined-incomplete"
    shows = "yes" if overlap == "yes" or effect == "in-effect" else (
        "undetermined" if overlap == "undetermined" or effect.startswith("undetermined") else "no")
    return overlap, effect, shows


def _side(capture, address):
    from beliefs.world.live import TipRefused
    tips = [tip.node.uid for tip in capture.tips(address)]
    answers = [capture.evaluate(uid) for uid in tips]
    selected = frozenset().union(*(a.selected for a in answers if type(a) is not TipRefused))
    return tips, selected, any(type(a) is TipRefused for a in answers)


def check_s12(raw, ctx, *, projects, views):
    from science.placement import CAPTURE_KINDS

    for project in projects:
        raw.invoke("project-select", {"target": str(project)})
        listing = sections(raw.invoke("views", {}).text)
        capture = ctx.coordination_capture(CAPTURE_KINDS)
        assert _stamp(listing["selection"]) == _stamp_of(capture)  # read at the stamp the listing names
        p = _side(capture, project)
        for view in views:
            v = _side(capture, view)
            statuses = [tip.node.facets["coordination"]["status"]
                        for tip in capture.tips(inclusion_address(project, view))]
            inclusion = None if not statuses else ("included" if "included" in statuses else "withdrawn")
            overlap, effect, shows = placement_oracle(*p, *v, inclusion, capture.complete)
            row = listing.get("shown", {}).get(str(view))
            if shows == "yes":
                assert row is not None, (project, view)
                if overlap == "yes":
                    witnesses = sorted(p[1] & v[1])
                    assert f"{len(witnesses)} shared: {', '.join(witnesses[:3])}" in row
                else:
                    assert row.endswith("— included")
            else:
                assert row is None, (project, view, overlap, effect)
            assert (str(view) in listing.get("lapsed inclusions", {})) == (effect == "lapsed" and overlap == "no")
            if v[2]:
                assert str(view) in listing["unevaluated"]
        for view in views:
            v = _side(capture, view)
            if not (set(v[1]) or not v[2]):
                continue  # no tip evaluates: `views --of` refuses (S10)
            reverse = sections(raw.invoke("views", {"of": str(view)}).text)
            statuses = [tip.node.facets["coordination"]["status"]
                        for tip in capture.tips(inclusion_address(project, view))]
            inclusion = None if not statuses else ("included" if "included" in statuses else "withdrawn")
            overlap, effect, _ = placement_oracle(*p, *v, inclusion, capture.complete)
            assert (str(project) in reverse.get("shows", {})) == (overlap == "yes")
            assert (str(project) in reverse.get("included", {})) == (effect == "in-effect" and overlap != "yes")


def _stamp(block):
    return {key: value for key, value in block.items() if key.startswith(("mounted ", "live ", "complete", "absent"))}


def _stamp_of(capture):
    from science.commands.views import stamp_pairs
    return {key: value for key, value in stamp_pairs(capture) if key.startswith(("mounted ", "live ", "complete", "absent"))}


# --- S11a: retirement of a still-mounted corpus -------------------------------------------------


def _retirement_world(configs, scenario):
    """R1 in A with an empty subject, included under P; R2 written over it into B (from a
    session mounting both and writing B) selecting pa1 in P's region; a view held only in
    B selecting live-A evidence; a view and a project over B's only source. Returns the
    addresses, then retires B through the registry while `ab` still mounts it."""
    ab, b_only, ba = configs
    Corpus(b_only.write_root).add(fixture_source_node("only-in-b"))
    with open_rig(ab, NAMES) as (raw, _):
        d = Acting(raw, ab)
        p = minted(d("project", {"name": "P", "query": q("proposition:pa1", "proposition:pa2")}))[0]
        p2 = minted(d("project", {"name": "P2", "query": q("proposition:pa1")}))[0]
        sources = minted(d("project", {"name": "sources", "query": q(kinds=["source"])}))[0]
        d.select(p)
        r1_view, r1 = minted(d("question", {"name": "R1", "query": EMPTY}))
        d("include", {"address": str(r1_view)})
    with open_rig(ba, NAMES) as (raw, ctx):
        d = Acting(raw, ba)
        d.select(p)
        extra = {}
        if scenario == "view":
            _, r2 = minted(d("revise", {"address": str(r1_view), "name": "R2", "query": q("proposition:pa1")}))
            extra["r2"] = r2
        elif scenario == "project":
            _, extra["p_b"] = minted(d("revise", {"address": str(p), "query": q("proposition:pa2")}))
        else:
            _, extra["withdrawn"] = minted(d("include", {"address": str(r1_view), "withdraw": True}))
        only_b, _ = minted(d("question", {"name": "held only in B", "query": q("proposition:pa2")}))
        b_sources, _ = minted(d("question", {"name": "over B's source", "query": q(kinds=["source"])}))
    b_corpus = ReadView.opened_at(b_only.write_root).corpus_id
    from beliefs.root import open_world
    from helpers.world import FIXTURE_AUTHORITY
    open_world(ab.world, authority=FIXTURE_AUTHORITY).retire(b_corpus)
    return dict(p=p, p2=p2, sources=sources, r1_view=r1_view, r1=r1, only_b=only_b, b_sources=b_sources,
                b_corpus=b_corpus, **extra)


def test_s11a_a_retired_still_mounted_corpus_keeps_its_revision_standing(configs):
    ab, _, _ = configs
    w = _retirement_world(configs, "view")
    with open_rig(ab, NAMES) as (raw, ctx):
        d = Acting(raw, ab)
        d.select(w["p"])
        assert f"pinned: {w['r1_view']}@{w['r2']}" in raw.invoke("record", {"address": str(w["r1_view"])}).text
        listing = d.views()
        assert listing["selection"][f"mounted {w['b_corpus']}"] and f"live {w['b_corpus']}" not in listing["selection"]
        assert "R2 @" in listing["shown"][str(w["r1_view"])] and "1 shared: proposition:pa1" in listing["shown"][str(w["r1_view"])]
        assert str(w["p"]) in d.views(of=str(w["r1_view"]))["shows"]
        # the B-only view reads, appears in both listings with its live-A witness
        assert "held only in B" in raw.invoke("record", {"address": str(w["only_b"])}).text
        assert "proposition:pa2" in listing["shown"][str(w["only_b"])]
        assert str(w["p"]) in d.views(of=str(w["only_b"]))["shows"]
        # a world record held only in B supplies no witness
        d.select(w["sources"])
        assert str(w["b_sources"]) not in d.views().get("shown", {})
        # a second project without an inclusion meets the subject refusal
        d.select(w["p2"])
        assert refusal(lambda: raw.invoke("include", {"address": str(w["r1_view"])})).data["reason"] == "subject-not-empty"
        # R3 over R2 into A: exactly R3 everywhere, and a full repair names only it
        d.select(w["p"])
        _, r3 = minted(d("revise", {"address": str(w["r1_view"]), "name": "R3"}))
        assert [tip.node.uid for tip in ctx.coordination().tips(w["r1_view"])] == [r3]
        assert "R3 @" in d.views()["shown"][str(w["r1_view"])]
        _, repair = minted(d("revise", {"address": str(w["r1_view"]), "name": "R4", "body": "",
                                         "query": q("proposition:pa1"), "repair": True}))
        (tip,) = ctx.coordination().tips(w["r1_view"])
        assert tip.node.uid == repair and tip.predecessors == (f"question:{w['r1_view'].root}.{r3}",)
    unmounted = replace(ab, world=replace(ab.world, corpus_roots=(ab.write_root,)))
    with open_rig(unmounted, NAMES) as (raw, ctx):
        assert ctx.coordination().resolve(w["only_b"]) is None
        assert str(w["only_b"]) not in sections(raw.invoke("views", {}).text).get("views", {})


@pytest.mark.parametrize("scenario", ["project", "inclusion"])
def test_s11a_repeated_for_the_project_query_and_the_inclusion_status(configs, scenario):
    ab, _, _ = configs
    w = _retirement_world(configs, scenario)
    with open_rig(ab, NAMES) as (raw, ctx):
        d = Acting(raw, ab)
        d.select(w["p"])
        listing = d.views()
        if scenario == "project":
            # the B-held project revision stands: its region is now pa2 only
            assert f"revision: {w['p_b']}" in raw.invoke("project-show", {}).text
            assert "proposition:pa2" in listing["shown"][str(w["only_b"])]
        else:
            (tip,) = ctx.coordination().tips(inclusion_address(w["p"], w["r1_view"]))
            assert tip.node.uid == w["withdrawn"] and str(w["r1_view"]) not in listing.get("shown", {})
    unmounted = replace(ab, world=replace(ab.world, corpus_roots=(ab.write_root,)))
    with open_rig(unmounted, NAMES) as (raw, ctx):
        raw.invoke("project-select", {"target": str(w["p"])})
        listing = sections(raw.invoke("views", {}).text)
        if scenario == "project":
            assert f"revision: {w['p_b']}" not in raw.invoke("project-show", {}).text
        else:
            (tip,) = ctx.coordination().tips(inclusion_address(w["p"], w["r1_view"]))
            assert tip.node.facets["coordination"]["status"] == "included"
            assert listing["shown"][str(w["r1_view"])].endswith("— included")


# --- a v3 and a v4 writer over one question ------------------------------------------------------


def test_a_v3_writer_reads_a_v4_question_a_v4_writer_revises_it_and_both_see_one_tip(certified_work):
    ab, _ = build_shared_view_world(certified_work, records=RECORDS, legacy=True)
    legacy_root = ab.world.corpus_roots[2]
    from helpers.world import PROFILE_V3
    v3 = replace(ab, write_root=legacy_root, profile=PROFILE_V3, coordination=3,
                 operations_root=certified_work / "ops-v3", service_socket=short_socket(certified_work / "v3"))
    with open_rig(v3, NAMES) as (raw, _):
        old_project = minted(raw.invoke("project", {"name": "on v3", "query": EMPTY}))[0]
    with open_rig(ab, NAMES) as (raw, _):
        view, _ = minted(raw.invoke("question", {"name": "asked on v4", "query": EMPTY}))
        raw.invoke("project-select", {"target": str(old_project)})
        raw.invoke("include", {"address": str(view)})  # a v4 inclusion for a v3 project
    with open_rig(v3, NAMES) as (raw, ctx):
        assert "asked on v4" in raw.invoke("record", {"address": str(view)}).text
        assert refusal(lambda: raw.invoke("revise", {"address": str(view), "name": "x"})).data["reason"] == "coordination-version"
    with open_rig(ab, NAMES) as (raw, ctx):
        _, uid = minted(raw.invoke("revise", {"address": str(view), "name": "revised on v4"}))
    for cfg in (v3, ab):
        with open_rig(cfg, NAMES) as (raw, ctx):
            assert [tip.node.uid for tip in ctx.coordination().tips(view)] == [uid]
            raw.invoke("project-select", {"target": str(old_project)})
            assert "— included" in sections(raw.invoke("views", {}).text)["shown"][str(view)]


def test_the_oracle_matches_the_accepted_table():
    """The walk's oracle is the accepted table: every reachable row and nothing else."""
    from test_shared_view_placement import ACCEPTED, EFFECT

    states = list(itertools.product((True, False), (True, False)))  # (tip refused, nonempty)
    rows = set()
    for (p_ref, p_non), (v_ref, v_non), v_tips, inc, complete, witness in itertools.product(
            states, states, (True, False), ("included", None), (True, False), (True, False)):
        if witness and not (p_non and v_non):
            continue
        if not v_tips and (v_ref or v_non):
            continue
        p_sel = frozenset({"r"} if p_non else ())
        v_sel = frozenset(({"r"} if witness else {"s"}) if v_non else ())
        o, e, s = placement_oracle(["p"], p_sel, p_ref, ["v"] if v_tips else [], v_sel, v_ref, inc, complete)
        rows.add((o, EFFECT[e], s))
    assert rows == ACCEPTED
