"""The approved vocabulary V, read through science's own snapshot reader as a consumer contract would."""
from __future__ import annotations

from hashlib import sha256

import pytest
from beliefs import stored
from beliefs.contract.domain import parse_domain_contract
from beliefs.dataset import ByteObservation
from beliefs.profile import compile_profile, shipped_base_contract
from beliefs.resolution import TermOutcome
from science.vocabulary import snapshot
from science_crosswalk import build_genes, project_approved

from synthetic_release import COMPLETE_DATE, WITHDRAWN_DATE

STORE = "1" * 32


@pytest.fixture
def held_vocabulary(gene_index, make_release, tmp_path):
    """V projected from the synthetic G, held as a single-resource dataset in one store."""
    release = make_release()
    staged = tmp_path / "staged"
    build_genes(release.root, staged, hgnc_dataset=release.address, hgnc_release=COMPLETE_DATE,
                withdrawn_date=WITHDRAWN_DATE)
    store = tmp_path / "store"
    count = project_approved(staged, store / "hgnc-approved.txt", gene_crosswalk=gene_index.address)
    content = (store / "hgnc-approved.txt").read_bytes()
    digest = "sha256:" + sha256(content).hexdigest()
    node = stored.dataset_node(title="approved HGNC ids", resources=[{"name": "hgnc-approved.txt", "digest": digest}])
    base = shipped_base_contract()
    contract = parse_domain_contract(
        {"contract": "vocab", "version": 1, "lineage": "genesis", "dimensions": {},
         "sorts": {"gene": {"binding": {"kind": "dataset", "dataset": node.id},
                            "identifier_class": {"prefix": "hgnc", "pattern": "hgnc:[1-9][0-9]*"}}}},
        source="<test>", base=base, predecessor=None)
    profile = compile_profile(base, [contract])
    observations = {node.id: (ByteObservation(digest, f"store:{STORE}:hgnc-approved.txt"),)}
    return profile, node, {STORE: store}, observations, count


def test_the_snapshot_reader_finds_a_member_and_rejects_a_nonmember(held_vocabulary):
    profile, node, stores, observations, count = held_vocabulary
    assert count == 12
    found = snapshot(profile, (node,), stores, observations)
    sort = profile.sorts["vocab/gene"]
    assert found.resolve(sort, "hgnc:12766") is TermOutcome.MEMBER
    # A retired id and an unknown one are both outside the approved set.
    assert found.resolve(sort, "hgnc:6") is TermOutcome.NOT_MEMBER
    assert found.resolve(sort, "hgnc:99999") is TermOutcome.NOT_MEMBER


def test_a_missing_holding_or_a_corrupt_copy_answers_nothing(held_vocabulary):
    profile, node, stores, observations, _ = held_vocabulary
    sort = profile.sorts["vocab/gene"]
    assert snapshot(profile, (), stores, observations).resolve(sort, "hgnc:12766") is TermOutcome.NOT_AVAILABLE
    assert snapshot(profile, (node,), stores, {}).resolve(sort, "hgnc:12766") is TermOutcome.NOT_AVAILABLE
    (stores[STORE] / "hgnc-approved.txt").write_bytes(b"hgnc:12766\n")
    assert snapshot(profile, (node,), stores, observations).resolve(sort, "hgnc:12766") is TermOutcome.NOT_AVAILABLE
