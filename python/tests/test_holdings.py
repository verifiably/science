from hashlib import sha256
from pathlib import Path

from beliefs import stored
from beliefs.dataset import DatasetDeclaration, ResourceDeclaration, dataset_address
from beliefs.holdings.boundary import ActContext, write
from beliefs.holdings.records import StoreLocator
from beliefs.root import holdings_seam, init_store_root, open_corpus

from helpers.world import FIXTURE_AUTHORITY, STORE_IDS, build_fixture_world
from science.config import ReadContext
from science.holdings import held_resources


def _sha256(data: bytes) -> tuple[str, str]:
    hex_digest = sha256(data).hexdigest()
    return f"sha256:{hex_digest}", hex_digest


def test_held_resources_resolves_each_member_by_digest(certified_work: Path) -> None:
    cfg = build_fixture_world(certified_work)
    store_id = STORE_IDS[certified_work]
    act = ActContext(
        cfg.write_root,
        cfg.store_root,
        "fixture",
        "fixture/hold.v1",
        FIXTURE_AUTHORITY,
        holdings_seam(),
        profile=cfg.profile,
    )
    members = {
        "datapackage.json": b'{"name": "gse24080"}\n',
        "tables/clinical.tsv": b"patient\tage\nP1\t62\n",
        "tables/expression.tsv": b"gene\tP1\nPHF19\t4.2\n",
    }
    resource_dicts = []
    resource_decls = []
    for name, content in sorted(members.items()):
        digest, hex_digest = _sha256(content)
        write(act, StoreLocator(store_id, f"{hex_digest}/{name}"), content, expected=digest)
        resource_dicts.append({"name": name, "digest": digest})
        resource_decls.append(ResourceDeclaration(name=name, digest=digest))

    declaration = DatasetDeclaration(resources=tuple(resource_decls))
    address = dataset_address(declaration)
    assert address is not None
    node = stored.dataset_node(title="GSE24080 package", resources=resource_dicts)
    open_corpus(cfg.write_root, authority=FIXTURE_AUTHORITY, profile=cfg.profile).add(node)

    ctx = ReadContext.open(cfg)
    resolved = ctx.held_resources(address)
    assert resolved == held_resources(ctx.read_views(), ctx.world, ctx._stores, address)
    assert set(resolved) == set(members)
    for name, expected_bytes in members.items():
        assert resolved[name].is_file()
        assert resolved[name].read_bytes() == expected_bytes


def test_held_resources_filters_configured_stores_before_filename_preference(
    certified_work: Path,
) -> None:
    cfg = build_fixture_world(certified_work)
    configured_id = STORE_IDS[certified_work]
    unconfigured_root = certified_work / "unconfigured_store"
    unconfigured_id = init_store_root(unconfigured_root, authority=FIXTURE_AUTHORITY)

    content = b"patient\tage\nP1\t62\n"
    digest, hex_digest = _sha256(content)

    # Observation 1: in an unconfigured store, matching f"/{resource.name}"
    act_unconfigured = ActContext(
        cfg.write_root,
        unconfigured_root,
        "fixture",
        "fixture/hold.v1",
        FIXTURE_AUTHORITY,
        holdings_seam(),
        profile=cfg.profile,
    )
    write(
        act_unconfigured,
        StoreLocator(unconfigured_id, f"{hex_digest}/tables/clinical.tsv"),
        content,
        expected=digest,
    )

    # Observation 2: in the configured store, same digest, different filename
    act_configured = ActContext(
        cfg.write_root,
        cfg.store_root,
        "fixture",
        "fixture/hold.v1",
        FIXTURE_AUTHORITY,
        holdings_seam(),
        profile=cfg.profile,
    )
    write(
        act_configured,
        StoreLocator(configured_id, f"{hex_digest}/other_name.tsv"),
        content,
        expected=digest,
    )

    declaration = DatasetDeclaration(
        resources=(ResourceDeclaration(name="tables/clinical.tsv", digest=digest),)
    )
    address = dataset_address(declaration)
    assert address is not None
    node = stored.dataset_node(
        title="clinical",
        resources=[{"name": "tables/clinical.tsv", "digest": digest}],
    )
    open_corpus(cfg.write_root, authority=FIXTURE_AUTHORITY, profile=cfg.profile).add(node)

    ctx = ReadContext.open(cfg)
    resolved = ctx.held_resources(address)
    assert resolved == {
        "tables/clinical.tsv": cfg.store_root / f"{hex_digest}/other_name.tsv"
    }
    assert resolved["tables/clinical.tsv"].read_bytes() == content


def test_held_resources_prefers_filename_match_within_configured_stores(
    certified_work: Path,
) -> None:
    cfg = build_fixture_world(certified_work)
    configured_id = STORE_IDS[certified_work]
    content = b"patient\tage\nP1\t62\n"
    digest, hex_digest = _sha256(content)

    act = ActContext(
        cfg.write_root,
        cfg.store_root,
        "fixture",
        "fixture/hold.v1",
        FIXTURE_AUTHORITY,
        holdings_seam(),
        profile=cfg.profile,
    )
    # 00_other.tsv sorts before tables/clinical.tsv in reducer order, so without
    # filename preference within configured stores it would be chosen first.
    write(
        act,
        StoreLocator(configured_id, f"{hex_digest}/00_other.tsv"),
        content,
        expected=digest,
    )
    write(
        act,
        StoreLocator(configured_id, f"{hex_digest}/tables/clinical.tsv"),
        content,
        expected=digest,
    )

    declaration = DatasetDeclaration(
        resources=(ResourceDeclaration(name="tables/clinical.tsv", digest=digest),)
    )
    address = dataset_address(declaration)
    assert address is not None
    node = stored.dataset_node(
        title="clinical",
        resources=[{"name": "tables/clinical.tsv", "digest": digest}],
    )
    open_corpus(cfg.write_root, authority=FIXTURE_AUTHORITY, profile=cfg.profile).add(node)

    ctx = ReadContext.open(cfg)
    resolved = ctx.held_resources(address)
    assert resolved == {
        "tables/clinical.tsv": cfg.store_root / f"{hex_digest}/tables/clinical.tsv"
    }
    assert resolved["tables/clinical.tsv"].read_bytes() == content


def test_tree_resource_collision_in_both_orders_and_ordinary_shared_parent(tmp_path):
    import pytest
    from beliefs.boundary import HeldTree
    from science.commands.run import _check_staged_collisions
    from science.refusal import Refused
    tree = HeldTree(tmp_path, "sha256-tree:" + "a" * 64)
    for other in (tree, tmp_path / "file"):
        for outer, inner in ((tree, other), (other, tree)):
            for rows in ([{"x": outer}, {"x/y": inner}], [{"x/y": inner}, {"x": outer}]):
                with pytest.raises(Refused, match="collision"):
                    _check_staged_collisions(dict(enumerate(rows)))
        _check_staged_collisions({"one":{"dir/a":tree}, "two":{"dir/b":other}})


def _tree_with_unfinished_write(work, source):
    from beliefs.holdings.boundary import intent_payload
    from beliefs.holdings.records import StoreTreeLocator
    from beliefs.tree import TreeMember, make_tree, object_path, tree_digest, tree_file_bytes

    cfg = build_fixture_world(work)
    content = b"a local tree member"
    source.write_bytes(content)
    digest, _ = _sha256(content)
    tree = make_tree((TreeMember("data", digest, len(content)),))
    tree_id = tree_digest(tree)
    location = StoreTreeLocator(STORE_IDS[work], tree_id.split(":")[1])
    for address, data in ((digest, content), (tree_id, tree_file_bytes(tree))):
        target = cfg.store_root / object_path(address)
        target.parent.mkdir(parents=True)
        target.write_bytes(data)
    holdings_seam().append_intent(
        cfg.write_root,
        intent_payload(location=location, act_kind="tree-write", event_token="unfinished", actor="fixture"),
    )
    record = f"objects/trees/sha256/{location.tree[:2]}/{location.tree}"
    assert not (cfg.store_root / record).exists()
    return cfg, tree, location, record


def _holdings_writer(session):
    from beliefs.permit import RequiredCapabilities

    session.claim_invocation("tree", "hold-tree", "1" * 64)
    return session.scoped(RequiredCapabilities.for_kinds({"holdings-observation"}, {}), "tree")


def test_hold_tree_registers_a_tree_its_recheck_found(certified_work, tmp_path, monkeypatch):
    from beliefs import root as kernel
    from beliefs.holdings.records import Found
    from beliefs.world.logmodel import RegisteredEntryView
    from helpers.world import open_rig
    from science.acquisition import tree_write as acquisition

    source = tmp_path / "source"
    cfg, tree, location, record = _tree_with_unfinished_write(certified_work, source)
    observations = []
    writes = []
    recheck, write_tree = acquisition.recheck_tree, acquisition.tree_write

    def tracked_recheck(*args, **kwargs):
        result = recheck(*args, **kwargs)
        observations.append(result.record)
        return result

    def tracked_write(*args, **kwargs):
        result = write_tree(*args, **kwargs)
        writes.append(result)
        return result

    monkeypatch.setattr(acquisition, "recheck_tree", tracked_recheck)
    monkeypatch.setattr(acquisition, "tree_write", tracked_write)
    with open_rig(cfg, ()) as (dispatcher, ctx):
        writer = _holdings_writer(dispatcher._session)
        outcome = acquisition.hold_tree(ctx, writer, "fixture/hold.v1", tree, {"data": source})
        dispatcher._session.close_invocation("tree", {"done": []})

    (observation,) = observations
    assert observation.outcome == Found(location.digest())
    (written,) = writes
    assert outcome is written
    assert outcome.record.supersedes == (observation.identity(),)
    assert (cfg.store_root / record).read_text() == f"{location.digest()}\n"
    chain = kernel._log_seam().inspect_registered(cfg.store_root)
    (registered,) = [entry for entry in chain.entries if isinstance(entry, RegisteredEntryView)]
    assert record in dict(registered.final)


def test_hold_tree_refuses_before_the_write_on_an_inconclusive_recheck(certified_work, tmp_path, monkeypatch):
    import json
    from dataclasses import replace

    import pytest

    from beliefs import root as kernel
    from beliefs import session as session_module
    from beliefs.holdings.seam import ReadUnestablishedView
    from beliefs.world.logmodel import IntentEntryView
    from helpers.world import open_rig
    from science.acquisition import tree_write as acquisition
    from science.refusal import Refused

    source = tmp_path / "source"
    cfg, tree, location, record = _tree_with_unfinished_write(certified_work, source)
    before = kernel._log_seam().inspect_registered(cfg.write_root)
    seam = replace(holdings_seam(), read_path=lambda root, path: ReadUnestablishedView("io-error", "injected"))
    monkeypatch.setattr(session_module, "holdings_seam", lambda: seam)

    def unexpected_write(*args, **kwargs):
        pytest.fail("hold_tree called tree_write after an inconclusive re-check")

    monkeypatch.setattr(acquisition, "tree_write", unexpected_write)
    with open_rig(cfg, ()) as (dispatcher, ctx):
        writer = _holdings_writer(dispatcher._session)
        with pytest.raises(Refused, match="tree re-check was inconclusive"):
            acquisition.hold_tree(ctx, writer, "fixture/hold.v1", tree, {"data": source})
        dispatcher._session.close_invocation("tree", {"done": []})

    assert not (cfg.store_root / record).exists()
    after = kernel._log_seam().inspect_registered(cfg.write_root)
    (entry,) = after.entries[len(before.entries):]
    assert isinstance(entry, IntentEntryView)
    intent = json.loads(entry.payload)
    assert intent["kind"] == "re-check"
    assert intent["location"] == {"type": "store-tree", "store_id": location.store_id, "tree": location.tree}
