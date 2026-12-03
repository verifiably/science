"""`fetch`: B holds a mounted dataset's bytes from a path or URL, only after the bytes match the
declared digest; every refusal comes before the one act. Nothing here touches the network: `retrieve` is mocked."""
from dataclasses import replace
from hashlib import sha256

import pytest
from helpers.commons import DATA_A, a_identity, read_rig, refused
from helpers.world import open_rig, record_url_observation

import science.commands.fetch as fetch_module
from science.config import FetchPolicy, ReadContext
from beliefs.holdings.transport import Failed, Retrieved
from science.refusal import Refused

DECLARED = "sha256:" + sha256(DATA_A).hexdigest()
URL = "https://data.test/a.txt"


@pytest.fixture
def fetching(reopened):
    """`(rig_for, dataset, cfg)`: B's installation, A's dataset address, and a way to invoke `fetch` on B."""
    dataset = a_identity(reopened.a)["dataset"]
    cfg = reopened.b

    def invoke(source: str, config=cfg):
        with open_rig(config, ("fetch",)) as (d, _):
            return d.invoke("fetch", {"dataset": dataset, "source": source})
    return invoke, dataset, cfg


def _not_held(cfg, dataset):
    assert refused(lambda: ReadContext.open(cfg).held_path(dataset)).code == "invalid-input"


def _retrieved(path, content: bytes) -> Retrieved:
    return Retrieved(
        digest="sha256:" + sha256(content).hexdigest(),
        size=len(content),
        path=path,
        status=200,
        headers=(),
    )


def test_fetch_from_a_path_holds_the_mounted_dataset_bytes(reopened, fetching, tmp_path):
    invoke, dataset, cfg = fetching
    _not_held(cfg, dataset)
    outcome = invoke(str(reopened.data_a_path()))
    assert "[holdings-observation]" in outcome.text
    assert ReadContext.open(cfg).held_path(dataset).read_bytes() == DATA_A


def test_fetch_with_mismatching_path_bytes_refuses_and_writes_nothing(reopened, fetching, tmp_path):
    invoke, dataset, cfg = fetching
    wrong = tmp_path / "wrong.txt"
    wrong.write_bytes(b"wrong")
    refusal = refused(lambda: invoke(str(wrong)))
    assert refusal.code == "invalid-input" and DECLARED in refusal.message
    _not_held(cfg, dataset)


def test_fetch_with_mismatching_url_bytes_refuses_and_writes_nothing(reopened, fetching, tmp_path, monkeypatch):
    invoke, dataset, cfg = fetching
    wrong_file = tmp_path / "wrong.bin"
    wrong_file.write_bytes(b"wrong")
    monkeypatch.setattr(fetch_module, "retrieve", lambda *a, **k: _retrieved(wrong_file, b"wrong"))
    refusal = refused(lambda: invoke(URL))
    assert refusal.code == "invalid-input" and DECLARED in refusal.message and not wrong_file.exists()
    _not_held(cfg, dataset)


def test_fetch_from_a_url_stores_matching_bytes(reopened, fetching, tmp_path, monkeypatch):
    invoke, dataset, cfg = fetching
    got_file = tmp_path / "got.bin"
    got_file.write_bytes(DATA_A)
    seen = {}

    def fake(locator, bounds, seam, scratch):
        seen.update(url=locator.url, bounds=bounds)
        return _retrieved(got_file, DATA_A)
    monkeypatch.setattr(fetch_module, "retrieve", fake)
    invoke(URL)
    assert seen["url"] == URL and seen["bounds"].max_bytes > 10**12  # max_bytes 0 is no bound
    assert not got_file.exists()
    assert ReadContext.open(cfg).held_path(dataset).read_bytes() == DATA_A


def test_fetch_from_a_url_that_fails_refuses_with_the_reason(reopened, fetching, monkeypatch):
    invoke, dataset, cfg = fetching
    monkeypatch.setattr(fetch_module, "retrieve", lambda *a, **k: Failed("timeout", "timeout"))
    refusal = refused(lambda: invoke(URL))
    assert refusal.code == "invalid-input" and "timeout" in refusal.message
    _not_held(cfg, dataset)


def test_fetch_under_records_only_refuses_naming_the_policy(reopened, fetching):
    invoke, dataset, cfg = fetching
    records_only = replace(cfg, fetch=FetchPolicy("records-only", 0))
    refusal = refused(lambda: invoke(str(reopened.data_a_path()), records_only))
    assert refusal.code == "invalid-input" and "[fetch] policy" in refusal.message
    _not_held(cfg, dataset)


def test_fetch_over_max_bytes_refuses(reopened, fetching):
    invoke, dataset, cfg = fetching
    bounded = replace(cfg, fetch=FetchPolicy("fetch", len(DATA_A) - 1))
    refusal = refused(lambda: invoke(str(reopened.data_a_path()), bounded))
    assert refusal.code == "invalid-input" and "max_bytes" in refusal.message
    _not_held(cfg, dataset)


def test_fetch_never_redeclares_the_dataset(reopened, fetching):
    invoke, dataset, cfg = fetching
    corpus_id = a_identity(reopened.a)["corpus_id"]
    invoke(str(reopened.data_a_path()))
    assert ReadContext.open(cfg).cited(dataset).corpus_id == corpus_id


def test_fetch_after_a_url_observation_in_the_write_root_holds_the_bytes(reopened, fetching, monkeypatch):
    """A URL observation has no store path; the observations a store write supersedes are chosen by the whole
    store locator, so it neither crashes the selection nor is superseded."""
    invoke, dataset, cfg = fetching
    record_url_observation(cfg.write_root, cfg.store_root, cfg.profile, DATA_A, "https://data.test/previous.txt",
                           cfg.operations_root / "scratch" / "url-look", monkeypatch)
    invoke(str(reopened.data_a_path()))
    assert ReadContext.open(cfg).held_path(dataset).read_bytes() == DATA_A


def test_fetch_leaves_another_stores_observation_of_the_same_path_standing(reopened, fetching):
    """An observation of the same relative path in another store is not this write's to supersede."""
    from beliefs.holdings.boundary import ActContext, write
    from beliefs.holdings.records import StoreLocator
    from beliefs.root import holdings_seam, init_store_root
    from helpers.world import FIXTURE_AUTHORITY
    invoke, dataset, cfg = fetching
    other_root = cfg.store_root.with_name("other-store")
    other_store = init_store_root(other_root, authority=FIXTURE_AUTHORITY)
    act = ActContext(cfg.write_root, other_root, "fixture", "fixture/hold.v1", FIXTURE_AUTHORITY, holdings_seam(),
                     profile=cfg.profile)
    write(act, StoreLocator(other_store, f"{DECLARED.removeprefix('sha256:')}/data.txt"), DATA_A, expected=DECLARED)
    cfg = replace(cfg, read_store_roots=(other_root,))
    invoke(str(reopened.data_a_path()), cfg)
    ctx = ReadContext.open(cfg)
    assert ctx.held_path(dataset).read_bytes() == DATA_A
    from beliefs.root import store_identity
    locations = {observation.location for observation in ctx.observations()[dataset]}
    relative = f"{DECLARED.removeprefix('sha256:')}/data.txt"
    assert {f"store:{other_store}:{relative}",
            f"store:{store_identity(cfg.store_root)}:{relative}"} <= locations


def test_fetch_resource_count_refusal_has_no_private_reference(monkeypatch):
    from types import SimpleNamespace
    from beliefs.dataset import DatasetDeclaration, ResourceDeclaration

    dataset = "dataset:sha256:two-resources"
    declaration = DatasetDeclaration((ResourceDeclaration("a.txt", "sha256:aa"),
                                      ResourceDeclaration("b.txt", "sha256:bb")))
    node = object()

    def get(address):
        assert address == dataset
        return node

    def decode(value):
        assert value is node
        return declaration

    def forbidden(*args, **kwargs):
        pytest.fail("resource-count refusal must precede source reads and writes")

    class UnusedWriter:
        def __getattr__(self, name):
            forbidden()

    ctx = SimpleNamespace(config=SimpleNamespace(fetch=FetchPolicy("fetch", 0)),
                          cited=lambda address: SimpleNamespace(view=SimpleNamespace(get=get)))
    monkeypatch.setattr(fetch_module.stored, "dataset_declaration", decode)
    monkeypatch.setattr(fetch_module, "_bytes_of", forbidden)
    with pytest.raises(Refused) as caught:
        fetch_module.handle(ctx, UnusedWriter(), dataset=dataset, source="https://data.test/input")
    assert caught.value.refusal.code == "invalid-input"
    assert "--resource" in caught.value.refusal.message
    assert "https://data.test/input" not in caught.value.refusal.message


def test_fetch_holds_named_resources_at_the_original_address(certified_work, tmp_path):
    from helpers.world import build_belief_world

    cfg = replace(build_belief_world(certified_work), fetch=FetchPolicy("fetch", 0))
    matrix, samples = tmp_path / "first", tmp_path / "second"
    matrix.write_bytes(b"matrix bytes")
    samples.write_bytes(b"sample bytes")
    matrix_digest = "sha256:" + sha256(b"matrix bytes").hexdigest()
    samples_digest = "sha256:" + sha256(b"sample bytes").hexdigest()

    with open_rig(cfg, ("dataset-declare", "fetch")) as (dispatcher, ctx):
        dispatcher.invoke("dataset-declare", {"title": "Two files", "resources": [
            f"matrix.tsv={matrix_digest}", f"samples.tsv={samples_digest}",
        ]})
        node = next(n for n in ctx.write_view().iter_stored() if n.title == "Two files")
        reader = ReadContext.open(cfg)
        assert not reader.is_held(node)
        assert node.id not in reader.observations()
        initial_store = set(cfg.store_root.iterdir())

        first = {"dataset": node.id, "source": str(matrix), "resource": "matrix.tsv"}
        wrong = {**first, "resource": "samples.tsv"}
        for iid, args, message in (
            ("unknown", {**first, "resource": "absent", "source": str(tmp_path / "missing")}, "absent"),
            ("omitted", {"dataset": node.id, "source": str(matrix)}, "--resource"),
            ("wrong-digest", wrong, samples_digest),
        ):
            with pytest.raises(Refused, match=message) as caught:
                dispatcher.invoke("fetch", args, invocation_id=iid)
            assert caught.value.refusal.code == "invalid-input"
            assert dispatcher._session.invocation_acts(iid) == ()
            assert set(cfg.store_root.iterdir()) == initial_store
            assert node.id not in ReadContext.open(cfg).observations()

        first_result = dispatcher.invoke("fetch", first, invocation_id="matrix")
        first_acts = dispatcher._session.invocation_acts("matrix")
        assert first_acts
        reader = ReadContext.open(cfg)
        assert not reader.is_held(node)
        assert {o.digest for o in reader.observations()[node.id]} == {matrix_digest}

        matrix.unlink()
        assert dispatcher.invoke("fetch", first, invocation_id="matrix").text == first_result.text
        assert dispatcher._session.invocation_acts("matrix") == first_acts

        second = {**wrong, "source": str(samples)}
        with pytest.raises(Refused) as caught:
            dispatcher.invoke("fetch", second, invocation_id="wrong-digest")
        assert caught.value.refusal.code == "input-mismatch"
        dispatcher.invoke("fetch", second, invocation_id="samples")

    reader = ReadContext.open(cfg)
    assert reader.is_held(node)
    assert reader.write_view().get(node.id) == node
    held = reader.held_resources(node.id)
    assert {path.name for path in held.values()} == {"matrix.tsv", "samples.tsv"}
    assert {name: path.read_bytes() for name, path in held.items()} == {
        "matrix.tsv": b"matrix bytes", "samples.tsv": b"sample bytes",
    }


def test_tree_fetch_checks_digest_before_writing(certified_work, tmp_path):
    from beliefs import stored
    from beliefs.root import open_corpus
    from beliefs.tree import TreeMember, make_tree, tree_digest
    from helpers.world import FIXTURE_AUTHORITY, build_belief_world
    cfg = replace(build_belief_world(certified_work), fetch=FetchPolicy("fetch", 16))
    tree = make_tree([TreeMember("value", "sha256:" + sha256(b"ok").hexdigest(), 2)])
    record = stored.dataset_node(title="outside", resources=[{"name":"my-input", "digest":tree_digest(tree)}])
    open_corpus(cfg.write_root, authority=FIXTURE_AUTHORITY, profile=cfg.profile).add(record)
    (tmp_path / "value").write_bytes(b"no")
    args = dict(dataset=record.id, source=str(tmp_path))
    with open_rig(cfg, ("fetch",)) as (d, _):
        with pytest.raises(Refused, match="declared"):
            d.invoke("fetch", args, invocation_id="mismatch")
        assert not d._session.invocation_acts("mismatch")
        (tmp_path / "value").write_bytes(b"ok")
        assert "[holdings-observation]" in d.invoke("fetch", args).text
    assert set(ReadContext.open(cfg).held_resources(record.id)) == {"my-input"}
