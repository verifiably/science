from dataclasses import replace
from pathlib import Path

import pytest

from science.config import load_config, mount_profiles, require_write_root_pins, resolve_config_path
from science.refusal import Refused


WORLD_ID = "deadbeef" * 4


def write_config(
    tmp_path: Path,
    world_id: str = WORLD_ID,
    extra: str = "",
    operations_root: str | Path | None = None,
    domains: str = "[]",
    contracts: str | None = "[]",
    store_root: str | Path | None = "",
    coordination: str = "2",
    read_store_roots: list[str | Path] | None = None,
) -> Path:
    world_root = tmp_path / "world"
    ops = tmp_path / "ops" if operations_root is None else operations_root
    corpus = tmp_path / "corpora" / "one"
    cfg = tmp_path / "science.toml"
    store = tmp_path / "store" if store_root == "" else store_root
    lines = [
        f'world_root = "{world_root}"',
        f'world_id = "{world_id}"',
        f'corpus_roots = ["{corpus}"]',
        f'operations_root = "{ops}"',
        f"domains = {domains}",
    ]
    if contracts is not None:
        lines.append(f"contracts = {contracts}")
    if store is not None:
        lines.append(f'store_root = "{store}"')
    if read_store_roots is not None:
        import json
        lines.append("read_store_roots = " + json.dumps([str(root) for root in read_store_roots]))
    lines.append(f"coordination = {coordination}")
    cfg.write_text("\n".join(lines) + "\n" + extra)
    return cfg


def assert_invalid_config(path: Path):
    with pytest.raises(Refused) as caught:
        load_config(path)
    assert caught.value.refusal.code == "invalid-input"
    return caught.value.refusal


def test_load_config_builds_beliefs_worldconfig(tmp_path):
    cfg = load_config(write_config(tmp_path))
    assert cfg.world.world_id == WORLD_ID
    assert cfg.world.world_root == (tmp_path / "world").resolve()
    assert cfg.operations_root == tmp_path / "ops"
    assert cfg.world.corpus_roots == ((tmp_path / "corpora" / "one").resolve(),)


def test_relative_paths_resolve_against_the_config_file(tmp_path, monkeypatch):
    """Not the working directory: one file names one world from anywhere (P1)."""
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    cfg = load_config(write_config(tmp_path, operations_root="operations", store_root="store"))
    assert cfg.operations_root == (tmp_path / "operations").resolve()
    assert cfg.store_root == (tmp_path / "store").resolve()


def test_service_socket_defaults_beside_the_operations_root(tmp_path):
    cfg = load_config(write_config(tmp_path))
    assert cfg.service_socket == tmp_path / "ops" / "service.sock"


def test_service_socket_is_configurable_and_resolved(tmp_path, monkeypatch):
    """The AF_UNIX path limit is 107 bytes and a worktree's operations root
    already exceeds it, so the operator can name a short path; a relative one
    resolves against the configuration file like every other path."""
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    cfg = load_config(write_config(tmp_path, extra='service_socket = "run/s.sock"\n'))
    assert cfg.service_socket == (tmp_path / "run" / "s.sock").resolve()


def test_world_and_corpus_roots_resolve_against_the_config_file(tmp_path, monkeypatch):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    path = tmp_path / "science.toml"
    path.write_text(
        f'world_root = "world"\nworld_id = "{WORLD_ID}"\ncorpus_roots = ["corpora/one"]\n'
        'operations_root = "ops"\ndomains = []\ncontracts = []\nstore_root = "store"\n'
        'coordination = 2\n'
    )
    cfg = load_config(path)
    assert cfg.world.world_root == (tmp_path / "world").resolve()
    assert cfg.world.corpus_roots == ((tmp_path / "corpora" / "one").resolve(),)


def test_service_socket_must_be_a_string(tmp_path):
    assert_invalid_config(write_config(tmp_path, extra="service_socket = 3\n"))


def test_domains_compile_the_profile_the_session_binds(tmp_path):
    from beliefs.profile import shipped_base_contract

    cfg = load_config(write_config(tmp_path, domains='["general"]', coordination="false"))
    assert cfg.profile.base_contract_identity == shipped_base_contract().content_identity
    assert set(cfg.profile.activated_contracts) == {"general"}
    # The operators the pack contributes are what activation is *for*.
    assert any(name.startswith("general/") for name in cfg.profile.templates)


def test_empty_domains_compile_the_shipped_base_alone(tmp_path):
    cfg = load_config(write_config(tmp_path, domains="[]", coordination="false"))
    assert dict(cfg.profile.activated_contracts) == {}


def test_unshipped_domain_namespace_is_refused_at_load(tmp_path):
    """Not at the first write: a launcher misconfiguration fails at startup."""
    assert_invalid_config(write_config(tmp_path, domains='["no-such-pack"]'))


def test_coordination_key_is_required(tmp_path):
    path = write_config(tmp_path)
    path.write_text(path.read_text().replace("coordination = 2\n", ""))
    message = assert_invalid_config(path).message
    assert "missing ['coordination']" in message  # the key an upgraded config lacks, by name


def test_coordination_version_compiles_into_the_profile(tmp_path):
    cfg = load_config(write_config(tmp_path, coordination="2"))
    assert cfg.coordination == 2
    assert "coordination" in cfg.profile.activated_contracts
    assert "project" in cfg.profile.coordination_kinds


def test_coordination_false_compiles_without_it(tmp_path):
    cfg = load_config(write_config(tmp_path, coordination="false"))
    assert cfg.coordination is None
    assert "coordination" not in cfg.profile.activated_contracts


@pytest.mark.parametrize("value", ["true", "5", '"2"', "0"])
def test_coordination_value_outside_its_forms_is_refused(tmp_path, value):
    assert_invalid_config(write_config(tmp_path, coordination=value))


def test_missing_or_unknown_fields_are_refused(tmp_path):
    missing = tmp_path / "missing.toml"
    missing.write_text('world_root = "/x"\n')
    assert_invalid_config(missing)
    assert "unknown ['stray']" in assert_invalid_config(write_config(tmp_path, extra="stray = 1\n")).message
    assert "unknown ['untrusted']" in assert_invalid_config(
        write_config(tmp_path, extra="[untrusted]\nvalue = 1\n")).message


_TAIL = 'domains = []\ncontracts = []\nstore_root = "/x"\ncoordination = 2\n'


@pytest.mark.parametrize("contents", [
    f'world_root = 3\nworld_id = "{WORLD_ID}"\ncorpus_roots = ["/x"]\noperations_root = "/x"\n' + _TAIL,
    f'world_root = "/x"\nworld_id = "{WORLD_ID}"\ncorpus_roots = "not-a-list"\noperations_root = "/x"\n' + _TAIL,
    f'world_root = "/x"\nworld_id = "{WORLD_ID}"\ncorpus_roots = ["/x", 3]\noperations_root = "/x"\n' + _TAIL,
    f'world_root = "/x"\nworld_id = "{WORLD_ID}"\ncorpus_roots = ["/x"]\noperations_root = false\n' + _TAIL,
    f'world_root = "/x"\nworld_id = "{WORLD_ID}"\ncorpus_roots = ["/x"]\noperations_root = "/x"\ndomains = "biology"\ncontracts = []\nstore_root = "/x"\ncoordination = 2\n',
    f'world_root = "/x"\nworld_id = "{WORLD_ID}"\ncorpus_roots = ["/x"]\noperations_root = "/x"\ndomains = ["biology", 3]\ncontracts = []\nstore_root = "/x"\ncoordination = 2\n',
    'this = is not [ toml',
])
def test_noncanonical_or_malformed_toml_is_refused(tmp_path, contents):
    path = tmp_path / "bad.toml"
    path.write_text(contents)
    assert_invalid_config(path)


@pytest.mark.parametrize("world_id", ["w-test", WORLD_ID.upper()])
def test_noncanonical_world_id_is_refused(tmp_path, world_id):
    assert_invalid_config(write_config(tmp_path, world_id=world_id))


def test_missing_config_file_is_refused(tmp_path):
    assert_invalid_config(tmp_path / "missing.toml")


def test_contracts_and_store_root_are_required_keys(tmp_path):
    assert_invalid_config(write_config(tmp_path, contracts=None, store_root=None))


def test_contracts_compile_into_the_profile(tmp_path):
    from test_contracts import DOCUMENT

    doc = tmp_path / "testing.yaml"
    doc.write_text(DOCUMENT % ("0" * 64))
    cfg = load_config(write_config(tmp_path, contracts=f'["{doc}"]'))
    assert "testing" in cfg.profile.activated_contracts
    assert cfg.store_root == tmp_path / "store"
    (plan,) = cfg.plans
    assert plan.row_for("affects", "concept", "concept").operator == "testing/affects-concept-concept"


def _write_chain(tmp_path: Path) -> tuple[Path, Path, str]:
    import yaml
    from beliefs.contract.domain import parse_domain_contract
    from beliefs.profile import shipped_base_contract
    from test_contracts import DOCUMENT

    v1_text = DOCUMENT % ("0" * 64)
    base = shipped_base_contract()
    genesis = parse_domain_contract(
        yaml.safe_load(v1_text)["contract"], source="v1", base=base, predecessor=None
    )
    document = yaml.safe_load(v1_text)
    document["contract"]["lineage"] = {"successor": genesis.content_identity}
    document["contract"]["templates"]["regulates-concept-concept"] = {
        "roles": {"intervention": {"arity": "one"}, "response": {"arity": "one"}},
        "sign_apt": True, "layers": ["causal"], "forms": ["polar"]}
    document["plan"]["operators"].append({"predicate": "regulates", "subject": "concept",
        "object": "concept", "operator": "regulates-concept-concept",
        "roles": {"subject": "intervention", "object": "response"}})
    v2_text = yaml.safe_dump(document)
    successor = parse_domain_contract(
        yaml.safe_load(v2_text)["contract"], source="v2", base=base, predecessor=genesis
    )
    v1, v2 = tmp_path / "v1.yaml", tmp_path / "v2.yaml"
    v1.write_text(v1_text)
    v2.write_text(v2_text)
    return v1, v2, successor.content_identity


def test_a_contract_chain_compiles_to_the_successor_identity(tmp_path):
    v1, v2, expected = _write_chain(tmp_path)
    cfg = load_config(write_config(tmp_path, contracts=f'[{{ document = "{v2}", predecessors = ["{v1}"] }}]'))
    assert cfg.profile.activated_contracts["testing"] == expected
    (plan,) = cfg.plans
    assert plan.row_for("regulates", "concept", "concept").operator == "testing/regulates-concept-concept"


def test_a_chain_listed_newest_first_refuses_by_name(tmp_path):
    v1, v2, _ = _write_chain(tmp_path)
    refusal = assert_invalid_config(write_config(tmp_path, contracts=f'[{{ document = "{v1}", predecessors = ["{v2}"] }}]'))
    assert "no predecessor was supplied" in refusal.message and str(v2) in refusal.message


def test_a_successor_document_given_bare_refuses_by_name(tmp_path):
    _, v2, _ = _write_chain(tmp_path)
    refusal = assert_invalid_config(write_config(tmp_path, contracts=f'["{v2}"]'))
    assert "no predecessor was supplied" in refusal.message


def test_a_chain_whose_predecessor_does_not_match_refuses_by_name(tmp_path):
    from test_contracts import DOCUMENT

    _, v2, _ = _write_chain(tmp_path)
    other = tmp_path / "other.yaml"
    other.write_text(DOCUMENT % ("1" * 64))  # a different genesis of the same namespace
    refusal = assert_invalid_config(write_config(tmp_path, contracts=f'[{{ document = "{v2}", predecessors = ["{other}"] }}]'))
    assert "declares successor" in refusal.message


def test_a_chain_table_missing_a_key_refuses_naming_it(tmp_path):
    _, v2, _ = _write_chain(tmp_path)
    refusal = assert_invalid_config(write_config(tmp_path, contracts=f'[{{ document = "{v2}" }}]'))
    assert "predecessors" in refusal.message


def test_a_chain_table_with_empty_predecessors_refuses_naming_the_key(tmp_path):
    _, v2, _ = _write_chain(tmp_path)
    refusal = assert_invalid_config(write_config(tmp_path, contracts=f'[{{ document = "{v2}", predecessors = [] }}]'))
    assert "predecessors" in refusal.message


def _extend_chain(tmp_path: Path, v1: Path, v2: Path) -> tuple[Path, str]:
    """A third document succeeding v2, and the identity the whole chain compiles to."""
    import yaml
    from beliefs.contract.domain import parse_domain_contract
    from beliefs.profile import shipped_base_contract

    base = shipped_base_contract()
    previous = None
    for path in (v1, v2):
        previous = parse_domain_contract(
            yaml.safe_load(path.read_text())["contract"], source=str(path), base=base, predecessor=previous
        )
    document = yaml.safe_load(v2.read_text())
    document["contract"]["lineage"] = {"successor": previous.content_identity}
    document["contract"]["templates"]["inhibits-concept-concept"] = {
        "roles": {"intervention": {"arity": "one"}, "response": {"arity": "one"}},
        "sign_apt": True, "layers": ["causal"], "forms": ["polar"]}
    v3_text = yaml.safe_dump(document)
    successor = parse_domain_contract(
        yaml.safe_load(v3_text)["contract"], source="v3", base=base, predecessor=previous
    )
    v3 = tmp_path / "v3.yaml"
    v3.write_text(v3_text)
    return v3, successor.content_identity


def test_two_predecessors_are_read_oldest_first(tmp_path):
    v1, v2, _ = _write_chain(tmp_path)
    v3, expected = _extend_chain(tmp_path, v1, v2)
    cfg = load_config(write_config(tmp_path, contracts=f'[{{ document = "{v3}", predecessors = ["{v1}", "{v2}"] }}]'))
    assert cfg.profile.activated_contracts["testing"] == expected


def test_two_predecessors_listed_newest_first_refuse_by_name(tmp_path):
    v1, v2, _ = _write_chain(tmp_path)
    v3, _ = _extend_chain(tmp_path, v1, v2)
    refusal = assert_invalid_config(write_config(tmp_path, contracts=f'[{{ document = "{v3}", predecessors = ["{v2}", "{v1}"] }}]'))
    assert "no predecessor was supplied" in refusal.message and str(v2) in refusal.message


def test_a_contract_document_that_is_not_utf8_refuses(tmp_path):
    _, v2, _ = _write_chain(tmp_path)
    bad = tmp_path / "bad.yaml"
    bad.write_bytes(b"contract: \xff\xfe\n")
    refusal = assert_invalid_config(write_config(tmp_path, contracts=f'[{{ document = "{v2}", predecessors = ["{bad}"] }}]'))
    assert str(bad) in refusal.message


def test_a_read_contracts_chain_is_available_to_mounts_only(tmp_path):
    v1, v2, expected = _write_chain(tmp_path)
    cfg = load_config(write_config(tmp_path, extra=f'read_contracts = [{{ document = "{v2}", predecessors = ["{v1}"] }}]\n'))
    assert "testing" not in cfg.profile.activated_contracts
    assert expected in {c.content_identity for c in cfg.available_contracts}


def test_a_chain_and_its_genesis_in_the_other_list_are_two_identities(tmp_path):
    v1, v2, expected = _write_chain(tmp_path)
    cfg = load_config(write_config(tmp_path, contracts=f'[{{ document = "{v2}", predecessors = ["{v1}"] }}]',
                                   extra=f'read_contracts = ["{v1}"]\n'))
    assert cfg.profile.activated_contracts["testing"] == expected


def test_the_same_chain_in_both_lists_refuses_on_identity(tmp_path):
    v1, v2, _ = _write_chain(tmp_path)
    refusal = assert_invalid_config(write_config(tmp_path, contracts=f'[{{ document = "{v2}", predecessors = ["{v1}"] }}]',
                                                 extra=f'read_contracts = [{{ document = "{v2}", predecessors = ["{v1}"] }}]\n'))
    assert "both contracts and read_contracts" in refusal.message


def test_store_root_resolves_like_operations_root(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    cfg = load_config(write_config(tmp_path, store_root="held"))
    assert cfg.store_root == tmp_path / "held"


def test_unparseable_contract_document_refuses_at_load(tmp_path):
    doc = tmp_path / "bad.yaml"
    doc.write_text("contract: 3\n")
    refusal = assert_invalid_config(write_config(tmp_path, contracts=f'["{doc}"]'))
    assert "retired v1 grammar" not in refusal.message


@pytest.mark.parametrize("field", ["operators", "edges"])
def test_retired_contract_predecessor_calls_for_a_new_genesis(tmp_path, field):
    old = tmp_path / "old.yaml"
    old.write_text(f"contract:\n  {field}: {{}}\n")
    entry = '{ document = "current.yaml", predecessors = ["old.yaml"] }'
    refusal = assert_invalid_config(write_config(tmp_path, contracts=f"[{entry}]"))
    assert str(old) in refusal.message
    assert "retired v1 grammar" in refusal.message
    assert "conversion" in refusal.message.lower() and "cross-base succession" in refusal.message
    assert "new genesis" in refusal.message and "current grammar" in refusal.message
    assert "recreate" not in refusal.message


@pytest.mark.parametrize("role, code", [("write", "kernel-refused"), ("read", "invalid-input")])
def test_corpus_manifest_with_a_different_base_calls_for_recreating_records(tmp_path, role, code):
    config = load_config(write_config(tmp_path, coordination="false"))
    root = config.write_root
    if role == "read":
        root = root.with_name("two")
        config = replace(config, world=replace(config.world, corpus_roots=(config.write_root, root)))
    root.mkdir(parents=True)
    old_pin = "science:" + "a" * 64
    (root / "corpus.yaml").write_text(
        f"manifest_version: 2\ncorpus_id: {WORLD_ID}\n"
        f"profile:\n  science_contract: {old_pin}\n  domains: {{}}\n"
    )

    check = require_write_root_pins if role == "write" else mount_profiles
    with pytest.raises(Refused) as caught:
        check(config)
    refusal = caught.value.refusal
    assert refusal.code == code
    if role == "write":
        assert refusal.data["kind"] == "ContractMismatch"
    assert str(root) in refusal.message and old_pin in refusal.message
    assert f"science:{config.profile.base_contract_identity}" in refusal.message
    assert "compatibility reader" in refusal.message and "migration" in refusal.message
    assert "science-repin-base" not in refusal.message
    assert "recreate the records in a new corpus" in refusal.message
    assert "new measurement" in refusal.message and "identities change" in refusal.message


def test_resolution_order(tmp_path):
    cfg = write_config(tmp_path)
    assert resolve_config_path(str(cfg), {"SCIENCE_CONFIG": "/ignored"}) == cfg
    assert resolve_config_path(None, {"SCIENCE_CONFIG": str(cfg)}) == cfg
    with pytest.raises(Refused) as caught:
        resolve_config_path(None, {})
    assert caught.value.refusal.code == "invalid-input"


def test_nothing_is_discovered_from_the_working_directory(tmp_path, monkeypatch):
    """Only --config or SCIENCE_CONFIG chooses the world; unrelated cwd files
    do not affect discovery. Relative paths inside the chosen file resolve
    beside that configuration, covered by the relative-path tests."""
    explicit_dir = tmp_path / "explicit"
    explicit_dir.mkdir()
    cfg = write_config(explicit_dir)

    workdir = tmp_path / "workdir"
    workdir.mkdir()
    decoy_corpus = tmp_path / "decoy-corpus"
    decoy_corpus.mkdir()
    (workdir / "science.yaml").write_text(
        f"name: decoy\nid: decoy\nlayout_version: 3\npeers:\n- id: other\n  path: {decoy_corpus}\n"
    )
    (workdir / "science.toml").write_text(
        f'world_root = "{tmp_path / "decoy-world"}"\nworld_id = "{"cafebabe" * 4}"\n'
        f'corpus_roots = ["{decoy_corpus}"]\noperations_root = "{tmp_path / "decoy-ops"}"\ndomains = []\n'
    )
    (workdir / "corpus.yaml").write_text("manifest_version: 2\ncorpus_id: " + "0" * 32 + "\n")
    monkeypatch.chdir(workdir)

    # --config wins and names exactly the explicit world.
    loaded = load_config(resolve_config_path(str(cfg), {}))
    assert loaded.world.world_root == explicit_dir / "world"
    assert loaded.world.corpus_roots == (explicit_dir / "corpora" / "one",)
    assert decoy_corpus not in loaded.world.corpus_roots

    # SCIENCE_CONFIG wins the same way.
    loaded = load_config(resolve_config_path(None, {"SCIENCE_CONFIG": str(cfg)}))
    assert loaded.world.corpus_roots == (explicit_dir / "corpora" / "one",)

    # With neither, cwd's files do not rescue the launcher: it refuses.
    with pytest.raises(Refused) as caught:
        resolve_config_path(None, {})
    assert caught.value.refusal.code == "invalid-input"


def test_relative_science_config_resolves_against_cwd_and_is_not_discovery(tmp_path, monkeypatch):
    """A relative SCIENCE_CONFIG is a path the person gave, resolved where the
    process runs; that is ordinary path resolution, not discovery, and it is
    named here so a wrong-world refusal is not read as one."""
    write_config(tmp_path)  # writes tmp_path / "science.toml"
    monkeypatch.chdir(tmp_path)
    assert resolve_config_path(None, {"SCIENCE_CONFIG": "science.toml"}) == Path("science.toml")
    loaded = load_config(resolve_config_path(None, {"SCIENCE_CONFIG": "science.toml"}))
    assert loaded.world.corpus_roots == (tmp_path / "corpora" / "one",)


def test_default_project_is_an_unpinned_project_address(tmp_path):
    address = "coord:" + "a" * 32
    cfg = load_config(write_config(tmp_path, extra=f'default_project = "{address}"\n'))
    assert str(cfg.default_project) == address
    assert load_config(write_config(tmp_path)).default_project is None


@pytest.mark.parametrize("value", ['"health"', f'"coord:{"a" * 32}/{"b" * 32}"',
                                   f'"coord:{"a" * 32}@{"c" * 32}"', "3"])
def test_default_project_that_is_not_a_project_address_refuses(tmp_path, value):
    refusal = assert_invalid_config(write_config(tmp_path, extra=f"default_project = {value}\n"))
    assert "default_project" in refusal.message


def test_default_project_without_coordination_refuses_naming_the_setting(tmp_path):
    refusal = assert_invalid_config(write_config(
        tmp_path, coordination="false", extra=f'default_project = "coord:{"a" * 32}"\n'))
    assert "coordination = false" in refusal.message


def test_read_store_roots_round_trip(tmp_path):
    assert load_config(write_config(tmp_path)).read_store_roots == ()
    path = write_config(tmp_path, read_store_roots=[tmp_path / "old"])
    assert load_config(path).read_store_roots == (tmp_path / "old",)


def test_read_store_paths_are_config_relative(tmp_path, monkeypatch):
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    monkeypatch.chdir(elsewhere)
    path = write_config(tmp_path, read_store_roots=["old"])
    link = elsewhere / "config.toml"
    link.symlink_to(path)
    assert load_config(link).read_store_roots == (tmp_path / "old",)


@pytest.mark.parametrize("value", ['"old"', '[3]', '[""]', '[false]'])
def test_read_store_roots_reject_bad_entries(tmp_path, value):
    refusal = assert_invalid_config(write_config(tmp_path, extra=f"read_store_roots = {value}\n"))
    assert "read_store_roots" in refusal.message


@pytest.mark.parametrize("paths", [["old", "a/../old"], ["store"], ["old", "alias"]])
def test_read_store_roots_reject_resolved_duplicates(tmp_path, paths):
    (tmp_path / "alias").symlink_to(tmp_path / "old")
    refusal = assert_invalid_config(write_config(tmp_path, read_store_roots=paths))
    assert "read_store_roots" in refusal.message
    assert str(tmp_path) in refusal.message


def test_only_activated_plans_are_profile_validated(tmp_path):
    import yaml
    from test_contracts import DOCUMENT
    doc = yaml.safe_load(DOCUMENT % ("0" * 64))
    doc["plan"]["operators"][0]["roles"] = {"subject": "missing", "object": "response"}
    path = tmp_path / "reading.yaml"
    path.write_text(yaml.safe_dump(doc))
    cfg = load_config(write_config(tmp_path, extra=f'read_contracts = ["{path}"]\n'))
    assert not cfg.plans
    assert "testing" not in cfg.profile.activated_contracts
    assert "roles" in assert_invalid_config(write_config(tmp_path, contracts=f'["{path}"]')).message


def test_acquisition_bounds_are_durable_integer_units(tmp_path):
    config = load_config(write_config(tmp_path, extra="[acquire]\nattempts=2\nmin_interval_ms=0\nmax_in_flight=4\n"))
    assert config.acquire.attempts == 2
    assert config.acquire.min_interval_ms == 0
    assert config.acquire.max_in_flight == 4
    assert config.acquire.max_response_bytes == 64 * 1024**2
    defaults = load_config(write_config(tmp_path)).acquire
    assert (defaults.max_in_flight, defaults.max_retry_seconds, defaults.timeout_seconds) == (1, 1800, 60)
    longer = load_config(write_config(tmp_path, extra="[acquire]\nmax_retry_seconds=7200\ntimeout_seconds=1\n")).acquire
    assert (longer.max_retry_seconds, longer.timeout_seconds) == (7200, 1)
    for invalid in ("attempts=0", "max_requests=true", "backoff_ms=-1", "max_in_flight=0", "unknown_limit=4",
                    "max_retry_seconds=0", "max_retry_seconds=true", "timeout_seconds=0", "timeout_seconds=true",
                    "timeout_seconds=2147484"):
        assert_invalid_config(write_config(tmp_path, extra="[acquire]\n" + invalid))


def test_import_evidence_limit_is_configurable(tmp_path):
    assert load_config(write_config(tmp_path)).max_import_evidence_bytes == 64 * 1024**2
    key = "[acquire]\nmax_import_evidence_bytes="
    assert load_config(write_config(tmp_path, extra=key + "33")).max_import_evidence_bytes == 33
    for value in ("0", "-1", "true"):
        assert_invalid_config(write_config(tmp_path, extra=key + value))
