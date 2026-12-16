"""Assessments of one target over distinct held datasets."""

from beliefs import stored
from beliefs.dataset_overlap import dataset_overlap
from beliefs.root import open_corpus
from nodes.core.corpus import Corpus

from helpers.analysis import bootstrap_analysis, spec_inputs
from helpers.world import (FIXTURE_AUTHORITY, OBSERVED, build_belief_world, build_shared_contract_world,
                           hold_fixture_dataset, mount_config, open_rig)
from science.config import ReadContext
from science.world_belief import build_over

__all__ = ["assertion", "paired"]


def assertion(left, right, relation="shared"):
    value = dataset_overlap(left=left, right=right, unit="measurement", relation=relation,
                            basis="unresolved" if relation == "unknown" else "measurement-match",
                            recorded_by="fixture", evidence={"locator": "report:repeat", "span": "table 1",
                            "method": "matching-v1", "sha256": "a" * 64})
    return stored.dataset_overlap_node(value, title="Never look up this label")


def paired(work, *, world=False, relations=("shared",), withdraw=False, ancestor=False, outcomes=("supported", "supported")):
    cfg = build_shared_contract_world(work) if world else build_belief_world(work)
    local = mount_config(cfg) if world else cfg
    if world:
        bootstrap_analysis(local)
    prop = "proposition:shared" if world else "proposition:p1"
    addresses = [hold_fixture_dataset(local, "data.txt", content, "Data", **OBSERVED)
                 for content in (b"one", b"two", b"three")[:len(outcomes)]]
    with open_rig(local, ("spec",)) as (dispatcher, _):
        spec = next(t for t in dispatcher.invoke("spec", spec_inputs(
            local, target=prop, dataset=addresses[0])).text.split() if t.startswith("analysis-spec:"))
    writer = open_corpus(local.write_root, authority=FIXTURE_AUTHORITY, profile=local.profile)
    frozen = stored.analysis_spec_value(writer.read_view.get(spec), profile=local.profile)
    # These are resolver inputs. No workflow execution or verification is claimed.
    corpus = Corpus(local.write_root)
    for i, (address, outcome) in enumerate(zip(addresses, outcomes, strict=True)):
        run = stored.run_node(f"r{i}", title="Run", spec=spec, observes=[address])
        node = stored.assessment_node(f"a{i}", title="Assessment", spec=spec, run=run.id, proposition=prop,
            outcome=outcome, interpretation_rule=frozen.interpretation_rule, target=frozen.assessed_target)
        value = stored.assessment_value(node, profile=local.profile)
        for record in (run, node, stored.verification_node(f"v{i}", title="Verification",
                assessment=value.identity(), assessment_ref=node.id, scope="clean-environment", verdict="passed")):
            corpus.add(record)
    if not world:
        corpus.add(stored.proposition_node("neighbor", title="Neighbor",
                   claim=writer.read_view.get(prop).facets[stored.PROPOSITION_FACET]))
    left, right = addresses[:2]
    if ancestor:
        left = hold_fixture_dataset(local, "input.txt", b"ancestor", "Input", **OBSERVED)
    rows = []
    for relation in relations:
        row = assertion(left, right, relation)
        corpus.add(row)
        rows.append(row)
        if world:
            Corpus(cfg.write_root).add(row)
    if withdraw:
        row = rows[0]
        corpus.add(stored.retraction_node(title="Withdraw", target=stored.NodeTarget(
            row.id, row.id, stored.stored_semantic_hash(row)), reason="authored-error", rationale="Correction",
            grounds=("source:review",), actor="fixture", event_token="correction"))
    if world:
        build_over(cfg, ReadContext.open(cfg).session_ids())
    return ReadContext.open(cfg), prop, addresses, rows
