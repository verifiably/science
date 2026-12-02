from helpers.analysis import spec_inputs
import hashlib
import json
import secrets
from contextlib import contextmanager
from pathlib import Path

import pytest

from beliefs import stored
from beliefs.contract.domain import DomainContract
from beliefs.consulted import CorpusPins
from beliefs.permit import Authority, WritePermit
from beliefs.profile import (
    compile_profile,
    shipped_base_contract,
    shipped_coordination,
    shipped_domain_contract,
)
from beliefs.root import init_corpus_root, init_store_root, init_world_root, open_corpus, open_world
from beliefs.world import Fresh, WorldConfig

from science.config import ScienceConfig

# Fixture worlds are built by tests, which hold the full permit the way the beliefs
# test helper does; science code itself never constructs one.
FIXTURE_AUTHORITY = Authority(WritePermit.full(), "fixture")

DOMAINS = ("general",)
COORDINATION = 2
PROFILE = compile_profile(
    shipped_base_contract(),
    [shipped_domain_contract(namespace) for namespace in DOMAINS],
    coordination=shipped_coordination(COORDINATION),
)
# Derived, never authored: `require_pins_agree` refuses a manifest whose pins do
# not name exactly the identities this profile compiled from.
PINS = CorpusPins(
    science_contract="science:" + PROFILE.base_contract_identity,
    domains={
        namespace: f"{namespace}:{identity}"
        for namespace, identity in PROFILE.activated_contracts.items()
    },
)
# Coordination v3, whose markers carry attribution entries: the commons fixture's two
# installations compile it (with the test contract on top), the shipped fixtures above
# stay on v2. Their manifests' base and coordination pins are these.
COORDINATION_V3 = 3
PROFILE_V3 = compile_profile(
    shipped_base_contract(),
    [shipped_domain_contract(namespace) for namespace in DOMAINS],
    coordination=shipped_coordination(COORDINATION_V3),
)
PINS_V3 = CorpusPins(
    science_contract="science:" + PROFILE_V3.base_contract_identity,
    domains={
        namespace: f"{namespace}:{identity}"
        for namespace, identity in PROFILE_V3.activated_contracts.items()
    },
)
# Coordination v4, whose questions, hypotheses, topics and themes are owner-free shared
# views and which adds the inclusion kind: the fixture the shared-view commands use.
COORDINATION_V4 = 4
PROFILE_V4 = compile_profile(
    shipped_base_contract(),
    [shipped_domain_contract(namespace) for namespace in DOMAINS],
    coordination=shipped_coordination(COORDINATION_V4),
)
PINS_V4 = CorpusPins(
    science_contract="science:" + PROFILE_V4.base_contract_identity,
    domains={
        namespace: f"{namespace}:{identity}"
        for namespace, identity in PROFILE_V4.activated_contracts.items()
    },
)
BARE_PROFILE = compile_profile(
    shipped_base_contract(), [shipped_domain_contract(namespace) for namespace in DOMAINS]
)
STORE_IDS: dict[Path, str] = {}


def fixture_proposition_node(slug: str):
    return stored.proposition_node(slug, title=slug, claim={"operator": "affects"})


# A source has no slug: beliefs derives its address from the identifiers, so the slug
# reaches the id only through the DOI it names.
def fixture_source_node(slug: str):
    return stored.source_node(title=slug, identifiers={"doi": "10.1234/" + slug})


def short_socket(work: Path) -> Path:
    """The service socket a fixture world under `work` binds unless a test
    names one. AF_UNIX caps a socket path at 107 bytes and the certified work
    root takes most of that, so the socket lives under /tmp, named for `work`;
    the certified-work fixtures remove it with the directory."""
    return Path("/tmp") / f"sci-sock-{hashlib.sha256(str(work).encode()).hexdigest()[:16]}.sock"


def build_fixture_world(work: Path, *, coordination=COORDINATION) -> ScienceConfig:
    profile, pins = {2: (PROFILE, PINS), 3: (PROFILE_V3, PINS_V3), 4: (PROFILE_V4, PINS_V4)}[coordination]
    corpus_root = work / "corpus"
    config = WorldConfig(work / "world", secrets.token_hex(16), (corpus_root,))
    init_world_root(config, authority=FIXTURE_AUTHORITY)
    init_corpus_root(corpus_root, authority=FIXTURE_AUTHORITY)
    writer = open_corpus(corpus_root, authority=FIXTURE_AUTHORITY, profile=profile)
    writer.adopt_manifest(profile=pins)
    world = open_world(config, authority=FIXTURE_AUTHORITY)
    world.admit(corpus_root, provenance=Fresh())
    writer.add(fixture_proposition_node("p1"))
    store_root = work / "store"
    STORE_IDS[work] = init_store_root(store_root, authority=FIXTURE_AUTHORITY)
    _install_holdings_reducer(world)
    return ScienceConfig(
        world=config,
        operations_root=work / "ops",
        profile=profile,
        service_socket=short_socket(work),
        store_root=store_root,
        coordination=coordination,
        write_root=corpus_root,
    )


def build_world_without_coordination(work: Path) -> ScienceConfig:
    """A corpus adopted before coordination: its pins carry no coordination contract."""
    corpus_root = work / "corpus"
    config = WorldConfig(work / "world", secrets.token_hex(16), (corpus_root,))
    init_world_root(config, authority=FIXTURE_AUTHORITY)
    init_corpus_root(corpus_root, authority=FIXTURE_AUTHORITY)
    writer = open_corpus(corpus_root, authority=FIXTURE_AUTHORITY, profile=BARE_PROFILE)
    writer.adopt_manifest(profile=CorpusPins(
        science_contract="science:" + BARE_PROFILE.base_contract_identity,
        domains={ns: f"{ns}:{identity}" for ns, identity in BARE_PROFILE.activated_contracts.items()},
    ))
    open_world(config, authority=FIXTURE_AUTHORITY).admit(corpus_root, provenance=Fresh())
    STORE_IDS[work] = init_store_root(work / "store", authority=FIXTURE_AUTHORITY)
    return ScienceConfig(world=config, operations_root=work / "ops", profile=BARE_PROFILE,
                         service_socket=short_socket(work), store_root=work / "store",
                         coordination=None, write_root=corpus_root)


def _install_holdings_reducer(world) -> None:
    # The holdings reducer is a rule the world holds (an epoch-family act, so
    # operator-time): reads derive active and blocked heads through it.
    from beliefs.holdings.reduce import holdings_rule_bundle
    from beliefs.world.rules import install_rule_binding
    install_rule_binding(world, holdings_rule_bundle())


def write_cli_config(
    work: Path, operations_root: Path | None = None, service_socket: Path | None = None, *,
    coordination: int = COORDINATION,
) -> Path:
    """`operations_root` overrides where the session ledger lives and, absent
    `service_socket`, the socket beside it; with neither, the socket is the
    world's `short_socket`. `coordination` picks the write root's contract version."""
    cfg = build_fixture_world(work, coordination=coordination)
    ops = cfg.operations_root if operations_root is None else operations_root
    if service_socket is None and operations_root is None:
        service_socket = cfg.service_socket
    socket_line = "" if service_socket is None else f'service_socket = "{service_socket}"\n'
    path = work / "science.toml"
    path.write_text(f'''\
world_root = "{cfg.world.world_root}"
world_id = "{cfg.world.world_id}"
corpus_roots = ["{cfg.world.corpus_roots[0]}"]
operations_root = "{ops}"
domains = {list(DOMAINS)!r}
contracts = []
store_root = "{cfg.store_root}"
read_store_roots = {[str(root) for root in cfg.read_store_roots]!r}
coordination = {coordination}
{socket_line}''')
    return path


def write_config_for(cfg: ScienceConfig, service_socket: Path | None = None, *,
                     document: Path | None = None, domains: tuple[str, ...] = DOMAINS) -> Path:
    """Write the launcher settings, defaulting to the testing contract and the world's socket."""
    work = cfg.world.world_root.parent
    contract = work / "testing.yaml" if document is None else document
    assert contract.is_file(), "write_config_for needs the contract world's document"
    path = work / "science.toml"
    settings = {
        "world_root": str(cfg.world.world_root),
        "world_id": cfg.world.world_id,
        "corpus_roots": [str(root) for root in cfg.world.corpus_roots],
        "operations_root": str(cfg.operations_root),
        "domains": list(domains),
        "contracts": [str(contract)],
        "store_root": str(cfg.store_root),
        "read_store_roots": [str(root) for root in cfg.read_store_roots],
        "coordination": cfg.coordination,
        "service_socket": str(cfg.service_socket if service_socket is None else service_socket),
    }
    # TOML basic strings also require an escape for DEL.
    contents = "".join(
        f"{key} = {json.dumps(value, ensure_ascii=False)}\n" for key, value in settings.items()
    )
    path.write_text(contents.replace("\x7f", r"\u007f"), encoding="utf-8")
    return path


def add_one_more_record(cfg: ScienceConfig) -> None:
    open_corpus(
        cfg.world.corpus_roots[0], authority=FIXTURE_AUTHORITY, profile=PROFILE
    ).add(fixture_proposition_node("p2"))


TEST_CONTRACT = '''\
contract:
  contract: testing
  version: 1
  lineage: genesis
  sorts:
    concept:
      binding: {kind: dataset, dataset: "dataset:%(concepts)s"}
      identifier_class: {prefix: concept, pattern: 'concept:.+'}
    protein:
      binding: {kind: release, namespace: HGNC, release: "2026-07-01"}
      identifier_class: {prefix: protein, pattern: 'protein:.+'}
    level:
      binding: {kind: dataset, dataset: "dataset:%(levels)s"}
      identifier_class: {prefix: level, pattern: 'level:.+'}
    cohort:
      binding: {kind: release, namespace: testing-cohorts, release: "1"}
      identifier_class: {prefix: cohort, pattern: 'cohort:.+'}
  dimensions:
    scope:
      restriction_sort: cohort
      placement: applicability
      restriction: {form: term, sort: cohort}
      applies_to: [general/changes-under-intervention]
    setting:
      restriction_sort: cohort
      placement: applicability
      restriction: {form: term, sort: cohort}
      applies_to: [general/changes-under-intervention]
    stage:
      restriction_sort: level
      placement: applicability
      restriction: {form: term, sort: level}
      applies_to: [general/changes-under-intervention]
  instantiations:
    affects-concept-protein:
      template: general/changes-under-intervention
      roles: {intervention: [concept], response: [protein]}
    affects-concept-concept:
      template: general/changes-under-intervention
      roles: {intervention: [concept], response: [concept]}
  estimands:
    instantiation:affects-concept-protein:
      forms: [contrast]
      conditioning_sorts: [concept]
  identification_classes:
    randomized:
      definition: Synthetic fixture intervention identification.
      licenses_layers: [causal]
  procedure_kinds:
    model:
      definition: Synthetic fixture model requiring held inputs.
      fills_within_model: true
  measurements:
    protein: [general/relative-abundance]
  facets:
    gene-axis:
      attaches_to: [dataset]
      fields:
        axis: {type: string, required: true}
        namespace: {type: string, required: true}
    annotation:
      attaches_to: [dataset, proposition]
      fields:
        note: {type: string, required: true}
plan:
  sorts: {concept: concept, protein: protein}
  layers: {causal: causal}
  polarities: {positive: positive, negative: negative, not_applicable: null}
  operators:
    - {predicate: affects, subject: concept, object: protein, operator: general/changes-under-intervention, roles: {subject: intervention, object: response}}
    - {predicate: affects, subject: concept, object: concept, operator: general/changes-under-intervention, roles: {subject: intervention, object: response}}
'''
CONCEPTS = b"concept:disease-stage\nconcept:remission\n"
LEVELS = b"level:early\nlevel:late\n"


def _list_address(content: bytes, name: str) -> str:
    from hashlib import sha256
    from beliefs.dataset import DatasetDeclaration, ResourceDeclaration, dataset_address
    digest = "sha256:" + sha256(content).hexdigest()
    return dataset_address(DatasetDeclaration(resources=(ResourceDeclaration(name=name, digest=digest),)))


def concept_list_address() -> str:
    return _list_address(CONCEPTS, "concepts.txt")


def level_list_address() -> str:
    return _list_address(LEVELS, "levels.txt")


def fixture_contract_document(work: Path) -> Path:
    path = work / "testing.yaml"
    path.write_text(TEST_CONTRACT % {"concepts": concept_list_address().removeprefix("dataset:"),
                                     "levels": level_list_address().removeprefix("dataset:")})
    return path


def archive_contract_document(work: Path) -> Path:
    """A second corpus-local contract, `archive`: the test contract under
    another namespace, for a read mount the writer never activates."""
    path = work / "archive.yaml"
    path.write_text((TEST_CONTRACT % {"concepts": concept_list_address().removeprefix("dataset:"),
                                      "levels": level_list_address().removeprefix("dataset:")})
                    .replace("contract: testing", "contract: archive", 1))
    return path


def build_fixture_world_with_contract(work: Path, *, hold_concepts: bool = True,
                                      hold_levels: bool = True,
                                      extra_contracts: tuple[DomainContract, ...] = (),
                                      coordination: int = COORDINATION) -> ScienceConfig:
    """A world whose profile compiles the test contract, with the concept and
    level lists held (or not), on the given coordination contract version."""
    cfg = build_contract_world(work, fixture_contract_document(work), extra_contracts=extra_contracts,
                               coordination=coordination)
    if hold_concepts:
        hold_fixture_dataset(cfg, "concepts.txt", CONCEPTS, "concept vocabulary")
    if hold_levels:
        hold_fixture_dataset(cfg, "levels.txt", LEVELS, "level vocabulary")
    return cfg


def build_contract_world(work: Path, document: Path, *, domains: tuple[str, ...] = DOMAINS,
                         extra_contracts: tuple[DomainContract, ...] = (),
                         coordination: int = COORDINATION) -> ScienceConfig:
    """Initialize a disposable world for the supplied contract and operator plan, on the given
    coordination contract version."""
    from beliefs.profile import shipped_base_contract
    from science.contracts import load_contract_document
    base = shipped_base_contract()
    contract, plan = load_contract_document(document, base)
    profile = compile_profile(base, [shipped_domain_contract(ns) for ns in domains] + [contract, *extra_contracts],
                              coordination=shipped_coordination(coordination))
    pins = CorpusPins(
        science_contract="science:" + profile.base_contract_identity,
        domains={ns: f"{ns}:{identity}" for ns, identity in profile.activated_contracts.items()},
    )
    corpus_root = work / "corpus"
    config = WorldConfig(work / "world", secrets.token_hex(16), (corpus_root,))
    init_world_root(config, authority=FIXTURE_AUTHORITY)
    init_corpus_root(corpus_root, authority=FIXTURE_AUTHORITY)
    store_id = init_store_root(work / "store", authority=FIXTURE_AUTHORITY)
    STORE_IDS[work] = store_id
    writer = open_corpus(corpus_root, authority=FIXTURE_AUTHORITY, profile=profile)
    writer.adopt_manifest(profile=pins)
    world = open_world(config, authority=FIXTURE_AUTHORITY)
    world.admit(corpus_root, provenance=Fresh())
    _install_holdings_reducer(world)
    return ScienceConfig(world=config, operations_root=work / "ops", profile=profile,
                         service_socket=short_socket(work), store_root=work / "store",
                         coordination=coordination, write_root=corpus_root,
                         plans=(plan,) if plan is not None else (),
                         available_contracts=(contract, *extra_contracts))


def build_two_corpus_world(work: Path, *, coordination: int = COORDINATION) -> ScienceConfig:
    """the write root `corpus` (base, general, the
    `testing` contract and coordination) and the read mount `archive` (base,
    general and the corpus-local `archive` contract, no coordination — the mm30
    shape), in one world and one store. The archive holds the vocabulary lists
    and proposition:archived; `archive` reaches the mount through
    read_contracts alone."""
    from beliefs.claim import Referent, build_claim
    from beliefs.projection import project_claim
    from science.contracts import load_contract_document
    base = shipped_base_contract()
    testing, testing_plan = load_contract_document(fixture_contract_document(work), base)
    archive, archive_plan = load_contract_document(archive_contract_document(work), base)
    domain_packs = [shipped_domain_contract(ns) for ns in DOMAINS]
    writer_profile = compile_profile(base, domain_packs + [testing], coordination=shipped_coordination(coordination))
    archive_profile = compile_profile(base, domain_packs + [archive])
    archive_root, corpus_root = work / "archive", work / "corpus"
    config = WorldConfig(work / "world", secrets.token_hex(16), (archive_root, corpus_root))
    init_world_root(config, authority=FIXTURE_AUTHORITY)
    world = open_world(config, authority=FIXTURE_AUTHORITY)
    for root, profile in ((archive_root, archive_profile), (corpus_root, writer_profile)):
        init_corpus_root(root, authority=FIXTURE_AUTHORITY)
        open_corpus(root, authority=FIXTURE_AUTHORITY, profile=profile).adopt_manifest(profile=CorpusPins(
            science_contract="science:" + profile.base_contract_identity,
            domains={ns: f"{ns}:{identity}" for ns, identity in profile.activated_contracts.items()},
        ))
        world.admit(root, provenance=Fresh())
    STORE_IDS[work] = init_store_root(work / "store", authority=FIXTURE_AUTHORITY)
    _install_holdings_reducer(world)
    cfg = ScienceConfig(world=config, operations_root=work / "ops", profile=writer_profile,
                        service_socket=short_socket(work), store_root=work / "store",
                        coordination=coordination, write_root=corpus_root, plans=(testing_plan,),
                        available_contracts=(testing, archive))
    archived = archive_config(cfg)
    hold_fixture_dataset(archived, "concepts.txt", CONCEPTS, "concept vocabulary")
    hold_fixture_dataset(archived, "levels.txt", LEVELS, "level vocabulary")
    claim = build_claim(archive_profile, operator=archive_plan.row_for("affects", "concept", "protein").operator,
                        roles={"intervention": Referent(sort=archive_plan.sort_for("concept"), term="concept:disease-stage"),
                               "response": Referent(sort=archive_plan.sort_for("protein"), term="protein:PHF19")},
                        layer="causal", polarity="positive")
    open_corpus(archive_root, authority=FIXTURE_AUTHORITY, profile=archive_profile).add(stored.proposition_node(
        "archived", title="archived", claim=project_claim(claim),
        display_statement="concept:disease-stage affects protein:PHF19 (archived)"))
    return cfg


def archive_config(cfg: ScienceConfig) -> ScienceConfig:
    """`cfg`'s world with the archive as the write root, under the profile its
    manifest pins and its own plan: the fixture's way to write the archive's
    evidence through the commands."""
    import dataclasses
    from beliefs.mount import compile_mount_profile
    from science.contracts import load_contract_document
    archive_root = cfg.world.world_root.parent / "archive"
    _, plan = load_contract_document(archive_root.parent / "archive.yaml", shipped_base_contract())
    return dataclasses.replace(cfg, write_root=archive_root, coordination=None, plans=(plan,),
                               profile=compile_mount_profile(archive_root, available=cfg.available_contracts))


def hold_fixture_dataset(cfg: ScienceConfig, name: str, content: bytes, title: str, **facets) -> str:
    """Hold bytes the way the `dataset` command will: content-derived location,
    Found observation, dataset record under the content address. Tests hold the
    full authority; the command goes through the scoped writer."""
    from hashlib import sha256
    from beliefs import stored
    from beliefs.dataset import DatasetDeclaration, ResourceDeclaration, dataset_address
    from beliefs.holdings.boundary import ActContext, write
    from beliefs.holdings.records import StoreLocator
    from beliefs.root import holdings_seam
    digest = "sha256:" + sha256(content).hexdigest()
    root = cfg.write_root
    ctx = ActContext(root, cfg.store_root, "fixture", "fixture/hold.v1", FIXTURE_AUTHORITY,
                     holdings_seam(), profile=cfg.profile)
    write(ctx, StoreLocator(STORE_IDS[root.parent], f"{digest.removeprefix('sha256:')}/{name}"),
          content, expected=digest)
    address = dataset_address(DatasetDeclaration(resources=(ResourceDeclaration(name=name, digest=digest),)))
    node = stored.dataset_node(title=title, resources=[{"name": name, "digest": digest}], **facets)
    assert dataset_address(stored.dataset_declaration(node)) == address
    return open_corpus(root, authority=FIXTURE_AUTHORITY, profile=cfg.profile).add(node).id


def unhold_fixture_dataset(cfg: ScienceConfig, ref: str) -> None:
    """Delete the held bytes and publish the Absent observation that supersedes
    the Found: the state a later re-check would leave."""
    from beliefs import stored
    from beliefs.holdings.boundary import ActContext, delete
    from beliefs.root import holdings_seam
    from science.config import ReadContext
    root = cfg.write_root
    view = ReadContext.open(cfg).write_view()
    (resource,) = stored.dataset_declaration(view.get(ref)).resources
    relative = f"{resource.digest.removeprefix('sha256:')}/{resource.name}"
    standing = tuple(stored.holdings_observation_value(n) for n in view.iter_stored()
                     if n.kind == "holdings-observation"
                     and stored.holdings_observation_value(n).location.relative_path == relative)
    ctx = ActContext(root, cfg.store_root, "fixture", "fixture/hold.v1", FIXTURE_AUTHORITY,
                     holdings_seam(), profile=cfg.profile)
    delete(ctx, standing[0].location, standing=standing)


# An assessment is admissible only over a run whose observed dataset carries a
# valid empirical-observation facet (beliefs' eligibility rule, S7): data a run
# observes is held with a locator, as the `dataset` command's `locator` input
# holds it; a vocabulary list is not.
OBSERVED = {"empirical_observation": {"locator": "accession:GSE-FIXTURE", "attested_by": "fixture"}}





@contextmanager
def open_rig(cfg: ScienceConfig, names: tuple[str, ...]):
    """A dispatcher over the production declarations named, with an attended
    session over `cfg` bound to its store; yields (dispatcher, read context)."""
    from science.config import ReadContext
    from science.dispatch import Dispatcher
    from science.loader import production_tree, resolve_handlers
    from science.session import open_session
    decls = tuple(d for d in production_tree() if d.name in names)
    session = open_session(cfg)
    ctx = ReadContext.open(cfg)
    try:
        yield Dispatcher(decls, resolve_handlers(decls), ctx, session=session), ctx
    finally:
        session.close()


@contextmanager
def coordination_rig(work: Path, names: tuple[str, ...], *, selection=None, extra=(), coordination=COORDINATION):
    """A dispatcher over the named production commands (plus `extra`,
    `(declaration, handler)` pairs of synthetic ones — a Declaration holds a
    dict and is not hashable) on a coordination fixture world, with an
    attended session and the given selection."""
    from science.config import ReadContext
    from science.dispatch import Dispatcher
    from science.loader import production_tree, resolve_handlers
    from science.session import open_session
    cfg = build_fixture_world(work, coordination=coordination)
    decls = tuple(d for d in production_tree() if d.name in names)
    handlers = resolve_handlers(decls)
    for decl, handler in extra:
        decls += (decl,)
        handlers[decl.name] = handler
    session = open_session(cfg)
    ctx = ReadContext.open(cfg)
    try:
        yield Dispatcher(decls, handlers, ctx, session=session, selection=selection), ctx
    finally:
        session.close()


QUERY = "version: science.view-query.v1\nclauses:\n  - all:\n      - kinds: [proposition]\n"


def mint_view(dispatcher, kind: str = "question", name: str = "Does PHF19 track stage?", query: str | None = None):
    """Ask a shared view through its production command: its owner-free address."""
    import re

    from beliefs.coordination import CoordinationAddress
    out = dispatcher.invoke(kind, {"name": name, "query": QUERY if query is None else query})
    return CoordinationAddress(re.search(rf"{kind}:([0-9a-f]{{32}})\.[0-9a-f]{{32}}", out.text).group(1))


def coordination_content(kind: str, *, name: str | None = None, **fields) -> dict:
    """Content for a kernel-writer coordination mint in a fixture: the common envelope
    plus the kind's own fields."""
    return {"name": name or kind, "body": "", "author": "fixture", "at": "2026-11-28T12:00:00Z", **fields}


def fork_view(ctx, address, *, name: str = "a sibling tip", root=None):
    """A second standing tip at `address`, written beside the current one around the doors:
    the fork two writers with different visible histories would leave. Its predecessors are
    the current tip's own, so both tips stand."""
    import secrets as _secrets

    from beliefs import stored as _stored
    from nodes.core.corpus import Corpus
    from nodes.core.relations import Relation

    (tip,) = ctx.coordination().tips(address)
    uid = _secrets.token_hex(16)
    node_id = tip.node.id.rsplit(".", 1)[0] + "." + uid
    sibling = tip.node.model_copy(deep=True, update={"id": node_id, "uid": uid, "title": name})
    sibling.relations = [Relation(source=node_id, predicate=_stored.SUPERSEDES, target=target)
                         for target in tip.predecessors]
    Corpus(ctx.config.write_root if root is None else root).add(sibling)
    return sibling


def mint_project(dispatcher, name: str = "health"):
    import re

    from beliefs.coordination import CoordinationAddress
    out = dispatcher.invoke("project", {"name": name, "query": QUERY})
    return CoordinationAddress(re.search(r"project:([0-9a-f]{32})\.", out.text).group(1))


def mint_projects(cfg: ScienceConfig, *names: str) -> list:
    """Open a session over `cfg`, mint one project per name, and close it: the
    addresses, in order. For tests that need projects standing before a
    launcher or a sessionless read starts."""
    with open_rig(cfg, ("project",)) as (dispatcher, _):
        return [mint_project(dispatcher, name) for name in names]


def build_belief_world(work: Path, *, extra_contracts: tuple[DomainContract, ...] = (),
                       **holds: bool) -> ScienceConfig:
    """The contract world plus one proposition typed under the plan: the
    starting state for claim/spec/run/assess/verify/belief/next tests."""
    from beliefs import stored
    from beliefs.claim import Referent, build_claim
    from beliefs.projection import project_claim
    cfg = build_fixture_world_with_contract(work, extra_contracts=extra_contracts, **holds)
    from helpers.analysis import bootstrap_analysis
    bootstrap_analysis(cfg)
    (plan,) = cfg.plans
    claim = build_claim(cfg.profile, operator=plan.row_for("affects", "concept", "protein").operator,
                        roles={"intervention": Referent(sort=plan.sort_for("concept"), term="concept:disease-stage"),
                               "response": Referent(sort=plan.sort_for("protein"), term="protein:PHF19")},
                        layer="causal", polarity="positive")
    node = stored.proposition_node("p1", title="p1", claim=project_claim(claim),
                                   display_statement="concept:disease-stage affects protein:PHF19")
    open_corpus(cfg.world.corpus_roots[0], authority=FIXTURE_AUTHORITY, profile=cfg.profile).add(node)
    return cfg


FIXTURE_SNAKEFILE = '''\
rule outcome:
    input: "inputs/data.txt"
    output: "outputs/stats.tsv", "outputs/outcome.txt"
    run:
        import os, pathlib
        pathlib.Path(input[0]).read_text()
        pathlib.Path(output[0]).write_text(%(stats)s)
        pathlib.Path(output[1]).write_text("%(outcome)s\\n")
'''


def fixture_bundle(work: Path, outcome: str = "supported", *, varying: bool = False) -> tuple[Path, str, tuple[str, ...]]:
    """`varying` makes stats.tsv differ on every execution under one recipe, so a
    replay disagrees with its original: the equivalence rule's `failed` case."""
    code = work / "analysis"
    (code / "workflow").mkdir(parents=True, exist_ok=True)
    stats = '"n\\t" + os.urandom(8).hex() + "\\n"' if varying else '"n\\t1\\n"'
    (code / "workflow" / "Snakefile").write_text(FIXTURE_SNAKEFILE % {"outcome": outcome, "stats": stats})
    return code, "analysis/workflow/Snakefile", ("outputs/stats.tsv", "outputs/outcome.txt")


_UNSET = object()


def mint_fixture_run(cfg: ScienceConfig, spec_ref: str, dataset_ref: str, bundle, *, expected_inputs=_UNSET) -> str:
    """One assessment run under MINIMAL_POLICY through the kernel library, so
    assess/verify/belief/next tests have a run on hosts without bubblewrap."""
    import socket
    from datetime import UTC, datetime
    from beliefs import stored
    from beliefs.adapter import WorkflowDefinition
    from beliefs.boundary import RunMinted, execute_assessment_run
    from beliefs.dataset import dataset_address
    from beliefs.recipe import MINIMAL_POLICY
    from beliefs.root import durable_operation_port
    from beliefs.runrecord import run_ref
    from science.config import ReadContext
    code, entrypoint, targets = bundle
    ctx = ReadContext.open(cfg)
    spec = stored.analysis_spec_value(ctx.cited(spec_ref).view.get(spec_ref), profile=cfg.profile)
    declaration = stored.dataset_declaration(ctx.cited(dataset_ref).view.get(dataset_ref))
    address = dataset_address(declaration)
    assert address is not None
    (resource,) = declaration.resources
    expected = {address: resource.digest} if expected_inputs is _UNSET else expected_inputs
    root = cfg.write_root
    outcome = execute_assessment_run(
        spec=spec, port=durable_operation_port(root, FIXTURE_AUTHORITY, profile=cfg.profile),
        boundary_policy=MINIMAL_POLICY,
        definition=WorkflowDefinition(snakefile=(code / "workflow" / "Snakefile").read_bytes(), family_streams={}),
        code_roots=(code,), held_inputs={address: ctx.held_path(address)}, expected_inputs=expected,
        entrypoint=entrypoint, targets=targets, declared_outputs=targets, observer="fixture",
        started_at=datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        host_realization=socket.gethostname(), scratch_base=cfg.operations_root / "scratch" / "fixture")
    assert isinstance(outcome, RunMinted), outcome
    return run_ref(outcome.run.address())


def _minted_ref(text: str, kind: str) -> str:
    """The id of the `kind` record a command's report names."""
    return next(token for token in text.split() if token.startswith(f"{kind}:"))


def add_archived_assessment(cfg: ScienceConfig, work: Path) -> None:
    """The archive's evidence for proposition:archived — a spec over held data,
    one run and its assessment, no verification — written through the commands
    with the archive as write root. `next` then reads it assessed-not-admitted.
    """
    archived = archive_config(cfg)
    from helpers.analysis import bootstrap_analysis
    bootstrap_analysis(archived)
    data = hold_fixture_dataset(archived, "data.txt", b"x\n", "expression", **OBSERVED)
    with open_rig(archived, ("spec",)) as (d, _):
        out = d.invoke("spec", spec_inputs(archived, target="proposition:archived", dataset=data))
    spec = _minted_ref(out.text, "analysis-spec")
    run = mint_fixture_run(archived, spec, data, fixture_bundle(work))
    with open_rig(archived, ("assess",)) as (d, _):
        d.invoke("assess", {"run": run})


def build_two_corpus_walked_world(work: Path) -> ScienceConfig:
    """`build_two_corpus_world` with the archive's assessment, and in the write
    root proposition:claimed walked run → assess → verify and proposition:queued
    with a spec only; two projects and a published epoch. Every session it
    opens is closed."""
    import science.commands.run as run_module
    from beliefs.confinement import host_prerequisites
    from beliefs.recipe import MINIMAL_POLICY
    from science.world_belief import publish_session_epoch
    claim = {"subject": "concept:disease-stage", "predicate": "affects", "object": "protein:PHF19",
             "layer": "causal", "polarity": "positive", "slug": "claimed"}
    queued = dict(claim, object="protein:EZH2", slug="queued")

    def query(clause):
        return json.dumps({"version": "science.view-query.v1", "clauses": [{"all": [clause]}]})

    with pytest.MonkeyPatch.context() as monkeypatch:
        if host_prerequisites() is not None:
            monkeypatch.setattr(run_module, "POLICY", MINIMAL_POLICY)
        cfg = build_two_corpus_world(work)
        from helpers.analysis import bootstrap_analysis
        bootstrap_analysis(cfg)
        add_archived_assessment(cfg, work)
        data = hold_fixture_dataset(cfg, "data.txt", b"y\n", "expression", **OBSERVED)
        bundle = fixture_bundle(work)
        with open_rig(cfg, ("claim", "spec")) as (d, _):
            d.invoke("claim", claim)
            d.invoke("claim", queued)
            spec = _minted_ref(d.invoke("spec", spec_inputs(cfg, target="proposition:claimed", dataset=data)).text,
                               "analysis-spec")
            d.invoke("spec", spec_inputs(cfg, target="proposition:queued", dataset=data))
        run = mint_fixture_run(cfg, spec, data, bundle)
        code, entrypoint, _ = bundle
        with open_rig(cfg, ("assess", "verify")) as (d, _):
            assessment = _minted_ref(d.invoke("assess", {"run": run}).text, "assessment")
            d.invoke("verify", {"assessment": assessment, "code": str(code), "entrypoint": entrypoint})
        with open_rig(cfg, ("project",)) as (d, _):
            d.invoke("project", {"name": "all three", "query": query({"addresses": [
                "proposition:archived", "proposition:claimed", "proposition:queued"]})})
            d.invoke("project", {"name": "all", "query": query({"kinds": ["proposition"]})})
        publish_session_epoch(cfg)
    return cfg


def write_two_corpus_config(cfg: ScienceConfig) -> Path:
    """The launcher TOML for `build_two_corpus_world`: both roots, the write
    root, `testing` activated and `archive` available to the read mount only."""
    work = cfg.world.world_root.parent
    path = work / "science.toml"
    path.write_text(f'''\
world_root = "world"
world_id = "{cfg.world.world_id}"
corpus_roots = ["archive", "corpus"]
write_root = "corpus"
operations_root = "ops"
domains = {list(DOMAINS)!r}
contracts = ["testing.yaml"]
read_contracts = ["archive.yaml"]
store_root = "store"
coordination = {cfg.coordination if cfg.coordination is not None else "false"}
service_socket = "{cfg.service_socket}"
''')
    return path


def build_shared_contract_world(work: Path) -> ScienceConfig:
    """Two corpora pinning `testing` at one identity: the write root `corpus`
    (with coordination) and the read mount `shared`, which holds the vocabulary
    lists and proposition:shared. The shape a working corpus citing mm30 takes
   ."""
    from beliefs.claim import Referent, build_claim
    from beliefs.projection import project_claim
    from science.contracts import load_contract_document
    base = shipped_base_contract()
    testing, plan = load_contract_document(fixture_contract_document(work), base)
    domain_packs = [shipped_domain_contract(ns) for ns in DOMAINS]
    writer_profile = compile_profile(base, domain_packs + [testing], coordination=shipped_coordination(COORDINATION))
    mount_profile = compile_profile(base, domain_packs + [testing])
    mount_root, corpus_root = work / "shared", work / "corpus"
    config = WorldConfig(work / "world", secrets.token_hex(16), (mount_root, corpus_root))
    init_world_root(config, authority=FIXTURE_AUTHORITY)
    world = open_world(config, authority=FIXTURE_AUTHORITY)
    for root, profile in ((mount_root, mount_profile), (corpus_root, writer_profile)):
        init_corpus_root(root, authority=FIXTURE_AUTHORITY)
        open_corpus(root, authority=FIXTURE_AUTHORITY, profile=profile).adopt_manifest(profile=CorpusPins(
            science_contract="science:" + profile.base_contract_identity,
            domains={ns: f"{ns}:{identity}" for ns, identity in profile.activated_contracts.items()},
        ))
        world.admit(root, provenance=Fresh())
    STORE_IDS[work] = init_store_root(work / "store", authority=FIXTURE_AUTHORITY)
    _install_holdings_reducer(world)
    cfg = ScienceConfig(world=config, operations_root=work / "ops", profile=writer_profile,
                        service_socket=short_socket(work), store_root=work / "store",
                        coordination=COORDINATION, write_root=corpus_root, plans=(plan,),
                        available_contracts=(testing,))
    mounted = mount_config(cfg)
    hold_fixture_dataset(mounted, "concepts.txt", CONCEPTS, "concept vocabulary")
    hold_fixture_dataset(mounted, "levels.txt", LEVELS, "level vocabulary")
    claim = build_claim(mount_profile, operator=plan.row_for("affects", "concept", "protein").operator,
                        roles={"intervention": Referent(sort=plan.sort_for("concept"), term="concept:disease-stage"),
                               "response": Referent(sort=plan.sort_for("protein"), term="protein:PHF19")},
                        layer="causal", polarity="positive")
    mount = open_corpus(mount_root, authority=FIXTURE_AUTHORITY, profile=mount_profile)
    mount.add(stored.proposition_node(
        "shared", title="shared", claim=project_claim(claim),
        display_statement="concept:disease-stage affects protein:PHF19 (shared)"))
    # A second mounted proposition with no evidence anywhere: `next`'s readiness case.
    fresh = build_claim(mount_profile, operator=plan.row_for("affects", "concept", "protein").operator,
                        roles={"intervention": Referent(sort=plan.sort_for("concept"), term="concept:disease-stage"),
                               "response": Referent(sort=plan.sort_for("protein"), term="protein:EZH2")},
                        layer="causal", polarity="positive")
    mount.add(stored.proposition_node(
        "fresh", title="fresh", claim=project_claim(fresh),
        display_statement="concept:disease-stage affects protein:EZH2 (fresh)"))
    return cfg


def write_shared_config(cfg: ScienceConfig) -> Path:
    """The launcher TOML for `build_shared_contract_world`: both roots pin
    `testing`, so no read contract is needed."""
    work = cfg.world.world_root.parent
    path = work / "science.toml"
    path.write_text(f'''\
world_root = "world"
world_id = "{cfg.world.world_id}"
corpus_roots = ["shared", "corpus"]
write_root = "corpus"
operations_root = "ops"
domains = {list(DOMAINS)!r}
contracts = ["testing.yaml"]
store_root = "store"
coordination = {cfg.coordination if cfg.coordination is not None else "false"}
service_socket = "{cfg.service_socket}"
''')
    return path






def mount_config(cfg: ScienceConfig) -> ScienceConfig:
    """`cfg`'s world with the `shared` mount as the write root, under the
    profile its manifest pins: the fixture's way to write the mount's records
    through the commands."""
    import dataclasses
    from beliefs.mount import compile_mount_profile
    root = cfg.world.world_root.parent / "shared"
    return dataclasses.replace(cfg, write_root=root, coordination=None,
                               profile=compile_mount_profile(root, available=cfg.available_contracts))


def add_mounted_evidence(cfg: ScienceConfig, work: Path) -> dict[str, str]:
    """In the mount: an observed dataset, a spec on proposition:shared over it,
    one run and its assessment (unverified), written through the commands with
    the mount as write root."""
    mounted = mount_config(cfg)
    from helpers.analysis import bootstrap_analysis
    bootstrap_analysis(mounted)
    data = hold_fixture_dataset(mounted, "data.txt", b"z\n", "expression", **OBSERVED)
    with open_rig(mounted, ("spec",)) as (d, _):
        spec = _minted_ref(d.invoke("spec", spec_inputs(mounted, target="proposition:shared", dataset=data)).text,
                           "analysis-spec")
    run = mint_fixture_run(mounted, spec, data, fixture_bundle(work))
    with open_rig(mounted, ("assess",)) as (d, _):
        assessment = _minted_ref(d.invoke("assess", {"run": run}).text, "assessment")
    return {"data": data, "spec": spec, "run": run, "assessment": assessment}


def build_shared_world_with_evidence(work: Path) -> tuple[ScienceConfig, dict[str, str]]:
    """`build_shared_contract_world` with `add_mounted_evidence`: the shape the
    mount-citation and epoch tests start from. Every session it opens is closed."""
    cfg = build_shared_contract_world(work)
    return cfg, add_mounted_evidence(cfg, work)


BELIEF_PATH_COMMANDS = ("claim", "dataset", "spec", "run", "assess", "verify", "belief", "next")


def walk_belief_path(work: Path, *, confined: bool) -> tuple[ScienceConfig, str]:
    """claim -> dataset -> spec -> run -> assess -> verify through one dispatcher,
    the dispatcher closed at the end. Unconfined, the run command is patched to
    the minimal policy for the walk only."""
    import science.commands.run as run_module
    from beliefs.recipe import MINIMAL_POLICY

    def ref(text, prefix):
        return next(t for t in text.split() if t.startswith(prefix))
    with pytest.MonkeyPatch.context() as monkeypatch:
        if not confined:
            monkeypatch.setattr(run_module, "POLICY", MINIMAL_POLICY)
            monkeypatch.setattr(run_module, "host_prerequisites", lambda: None)
        cfg = build_fixture_world_with_contract(work)
        from helpers.analysis import bootstrap_analysis
        bootstrap_analysis(cfg)
        code, entrypoint, targets = fixture_bundle(work, "supported")
        data = work / "data.txt"
        data.write_bytes(b"x\n")
        with open_rig(cfg, BELIEF_PATH_COMMANDS) as (d, _):
            prop = ref(d.invoke("claim", {"subject": "concept:disease-stage", "predicate": "affects",
                                          "object": "protein:PHF19", "layer": "causal",
                                          "polarity": "positive"}).text, "proposition:")
            dataset = ref(d.invoke("dataset", {"path": str(data), "title": "expression",
                                               "locator": "accession:GSE-FIXTURE"}).text, "dataset:")
            spec = ref(d.invoke("spec", spec_inputs(cfg, target=prop, dataset=dataset)).text, "analysis-spec:")
            run = ref(d.invoke("run", {"spec": spec, "dataset": dataset, "code": str(code),
                                       "entrypoint": entrypoint, "targets": list(targets)}).text, "run:")
            assessment = ref(d.invoke("assess", {"run": run}).text, "assessment:")
            d.invoke("verify", {"assessment": assessment, "code": str(code), "entrypoint": entrypoint})
    return cfg, prop


def build_spec_rig_world(work: Path) -> tuple[ScienceConfig, str]:
    """`build_belief_world` holding one expression dataset: the spec command's
    starting point."""
    cfg = build_belief_world(work)
    return cfg, hold_fixture_dataset(cfg, "data.txt", b"x\n", "expression")


def build_verify_rig_world(work: Path) -> tuple[ScienceConfig, str, tuple[Path, str, tuple[str, ...]]]:
    """`build_belief_world` with one observed dataset, a spec, a minimal-policy
    run and its assessment: verify's starting point. The bundle lives under
    `work`, so a test that rewrites it is undone by the next restore."""
    cfg = build_belief_world(work)
    ref = hold_fixture_dataset(cfg, "data.txt", b"x\n", "expression", **OBSERVED)
    bundle = fixture_bundle(work, "supported")
    with open_rig(cfg, ("spec", "assess")) as (d, _):
        spec_ref = _minted_ref(d.invoke("spec", spec_inputs(cfg, target="proposition:p1", dataset=ref)).text,
                               "analysis-spec")
        run_ref = mint_fixture_run(cfg, spec_ref, ref, bundle)
        assessment_ref = _minted_ref(d.invoke("assess", {"run": run_ref}).text, "assessment")
    return cfg, assessment_ref, bundle


def walk_belief_path_portable(work: Path) -> tuple[ScienceConfig, str]:
    """`walk_belief_path` unconfined, as a snapshot builder."""
    return walk_belief_path(work, confined=False)


def walk_belief_path_confined(work: Path) -> tuple[ScienceConfig, str]:
    """`walk_belief_path` confined, as a snapshot builder."""
    return walk_belief_path(work, confined=True)


def record_url_observation(write_root: Path, store_root: Path, profile, content: bytes, url: str,
                           scratch: Path, monkeypatch) -> None:
    """Mint a found URL observation of `content` at `url` in `write_root`, as `look` would after a download;
    `retrieve` is replaced, so nothing touches the network."""
    from hashlib import sha256
    from beliefs.holdings import boundary
    from beliefs.holdings.records import url_locator
    from beliefs.holdings.transport import RetrievalBounds, Retrieved, url_seam
    from beliefs.root import holdings_seam
    scratch.mkdir(parents=True, exist_ok=True)
    downloaded = scratch / "retrieved"
    downloaded.write_bytes(content)
    digest = "sha256:" + sha256(content).hexdigest()
    act = boundary.ActContext(write_root, store_root, "fixture", "fixture/look.v1", FIXTURE_AUTHORITY,
                              holdings_seam(), profile=profile)
    with monkeypatch.context() as patch:
        patch.setattr(boundary, "retrieve", lambda *a, **k: Retrieved(digest, len(content), downloaded, 200, ()))
        looked = boundary.look(act, url_locator(url), bounds=RetrievalBounds(10, 1024, 1), seam=url_seam(),
                               scratch=scratch)
    assert type(looked) is boundary.PublishedLook
    looked.retrieved.path.unlink()


def build_shared_view_world(work: Path, *, records: dict | None = None, legacy: bool = False):
    """Two admitted coordination-v4 corpora, A and B, in one world and one store.

    Returns (ab, b_only): `ab` mounts both and writes to A; `b_only` mounts and writes B
    alone, so its captures miss admitted A and are incomplete. `records` maps "a"/"b" to
    world records each corpus holds (default: one proposition each). `legacy` adds a third
    admitted corpus C pinned to coordination v3, mounted by `ab`, for project-scoped views."""
    from dataclasses import replace as _replace

    records = {"a": (fixture_proposition_node("p-a"),), "b": (fixture_proposition_node("p-b"),)} \
        if records is None else records
    roots = {side: work / f"corpus-{side}" for side in (("a", "b", "c") if legacy else ("a", "b"))}
    config = WorldConfig(work / "world", secrets.token_hex(16), tuple(roots.values()))
    init_world_root(config, authority=FIXTURE_AUTHORITY)
    world = open_world(config, authority=FIXTURE_AUTHORITY)
    for side, root in roots.items():
        init_corpus_root(root, authority=FIXTURE_AUTHORITY)
        profile, pins = (PROFILE_V3, PINS_V3) if side == "c" else (PROFILE_V4, PINS_V4)
        writer = open_corpus(root, authority=FIXTURE_AUTHORITY, profile=profile)
        writer.adopt_manifest(profile=pins)
        for node in records.get(side, ()):
            writer.add(node)
        world.admit(root, provenance=Fresh())
    store_root = work / "store"
    STORE_IDS[work] = init_store_root(store_root, authority=FIXTURE_AUTHORITY)
    _install_holdings_reducer(world)
    ab = ScienceConfig(world=config, operations_root=work / "ops-ab", profile=PROFILE_V4,
                       service_socket=short_socket(work / "ab"), store_root=store_root,
                       coordination=COORDINATION_V4, write_root=roots["a"])
    b_only = _replace(ab, world=_replace(config, corpus_roots=(roots["b"],)), operations_root=work / "ops-b",
                      service_socket=short_socket(work / "b"), write_root=roots["b"])
    return ab, b_only


def kernel_writer(cfg: ScienceConfig):
    """A fixture writer on `cfg`'s write root with a resolver over its mounts: the
    kernel writer the walk seeds forks and incomplete-session inclusions with."""
    from beliefs.corpus import CoordinationResolver
    from science.config import mount_profiles
    return open_corpus(cfg.write_root, authority=FIXTURE_AUTHORITY,
                       coordination_resolver=CoordinationResolver(mount_profiles(cfg)), profile=cfg.profile)
