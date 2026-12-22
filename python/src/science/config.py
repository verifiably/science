"""Launcher configuration loaded directly into beliefs' WorldConfig."""
from __future__ import annotations

import json
import os
import re
import stat
import tomllib
from collections.abc import Callable, Mapping
from contextlib import AbstractContextManager, nullcontext
from dataclasses import dataclass, field, replace
from functools import cached_property
from hashlib import sha256
from pathlib import Path

from beliefs.boundary import HeldTree
from typing import Literal, NoReturn

from beliefs.contract import supports_base_repin
from beliefs.contract.domain import DomainContract
from beliefs.corpus import ReadView
from beliefs.errors import (
    ContractMismatch,
    CorpusRootRefused,
    ManifestMalformed,
    ManifestMissing,
    MountPinUnresolved,
    ProfileError,
)
from beliefs.profile import (
    ProfileSpec,
    compile_profile,
    shipped_base_contract,
    shipped_coordination,
    shipped_domain_contract,
)
from beliefs.root import (
    AtomsError,
    LifecycleState,
    open_world_detached,
    open_world_read,
    read_lifecycle_state,
    store_identity,
)
from beliefs.world import WorldConfig
from beliefs.world.registry import content_identity, load_manifest

from science.acquisition.bounds import AcquisitionBounds
from science.refusal import WORLD_READ_ERRORS, Refusal, Refused, kernel_refusal
from science.contracts import OperatorPlan, validate_plan, load_contract_chain, load_contract_document
from science.sharing import SharingRegistry, SharingRegistryMalformed, SharingRegistryStale, SharingReplayRefused, rebuild_pairs

_WORLD_ID_RE = re.compile(r"[0-9a-f]{32}")
_KEYS = (
    "world_root", "world_id", "corpus_roots", "operations_root", "domains", "contracts",
    "store_root", "coordination",
)
_OPTIONAL_KEYS = (
    "service_socket", "default_project", "write_root", "read_contracts",
    "sharing_root", "accept", "fetch", "keep", "read_store_roots", "acquire",
)
_DEFAULT_IMPORT_EVIDENCE_BYTES = 64 * 1024**2
_FETCH_POLICIES = ("records-only", "fetch")


@dataclass(frozen=True)
class FetchPolicy:
    policy: Literal["records-only", "fetch"]
    max_bytes: int


@dataclass(frozen=True)
class ScienceConfig:
    world: WorldConfig
    operations_root: Path
    profile: ProfileSpec
    service_socket: Path
    store_root: Path
    coordination: int | None
    # The one configured root the session writes; the others are
    # read mounts.
    write_root: Path
    plans: tuple[OperatorPlan, ...] = ()
    # An unpinned beliefs.coordination.CoordinationAddress or None: the project a
    # launcher opens under and a CLI read falls back to with no live session.
    default_project: object = None
    # What a read mount's pins may resolve against: the `contracts` documents,
    # which the writer activates, then the `read_contracts` documents, which it
    # never does.
    available_contracts: tuple[DomainContract, ...] = ()
    # The sharing registry's root, whose mounted pins join the corpus roots, and
    # what this installation accepts and may fetch from published corpora.
    sharing_root: Path | None = None
    accept: tuple[str, ...] = ()
    fetch: FetchPolicy = FetchPolicy("records-only", 0)
    keep: tuple[str, ...] = ()
    source: tuple[Path, str] | None = None
    read_store_roots: tuple[Path, ...] = ()
    acquire: AcquisitionBounds = AcquisitionBounds()
    operations_root_redirected: bool = False
    max_import_evidence_bytes: int = _DEFAULT_IMPORT_EVIDENCE_BYTES
    attended_configuration_sha256: str | None = None

    def acquisition_roots(self):
        if self.operations_root_redirected:
            _refuse("configured acquisition operations root redirects through a symbolic link")
        return self.operations_root, (self.store_root, *self.read_store_roots, *self.world.corpus_roots)



def _refuse(message: str) -> NoReturn:
    raise Refused(Refusal("invalid-input", message))


def _unique_store_roots(store_root: Path, read_store_roots: tuple[Path, ...]) -> tuple[Path, ...]:
    roots = tuple(Path(root).resolve() for root in (store_root, *read_store_roots))
    seen: set[Path] = set()
    for root in roots:
        if root in seen:
            _refuse(f"config store_root/read_store_roots repeat resolved root {root}")
        seen.add(root)
    return roots


def configured_stores(config: ScienceConfig) -> dict[str, Path]:
    """One explicitly admitted carrier per identity, inspected without recovery."""
    roots = _unique_store_roots(config.store_root, config.read_store_roots)
    stores: dict[str, Path] = {}
    for root in roots:
        try:
            identity = store_identity(root)
        except CorpusRootRefused as caught:
            raise Refused(Refusal("invalid-input", f"{root} is not a store: {caught}")) from caught
        except (AtomsError, OSError) as caught:
            raise Refused(kernel_refusal(caught, root=str(root))) from caught
        if identity is None:
            _refuse(f"{root} is not an initialized store")
        if identity in stores:
            _refuse(f"stores {stores[identity]} and {root} claim the same identity {identity}")
        stores[identity] = root
    for root in roots:
        try:
            state = read_lifecycle_state(root)
        except (AtomsError, OSError) as caught:
            raise Refused(kernel_refusal(caught, root=str(root))) from caught
        if state not in {LifecycleState.WRITABLE, LifecycleState.READ_ONLY_SERVICEABLE}:
            _refuse(f"store {root} is {state.value}; complete the kernel restore or initialization "
                    "route before reading it")
    return stores


def _project_address(value: object):
    """`default_project` is an address, never a name: names are content and may
    collide or change."""
    from beliefs.coordination import CoordinationAddress

    try:
        address = CoordinationAddress.parse(value)
    except ValueError:
        address = None
    if address is None or address.local is not None or address.revision is not None:
        _refuse("config default_project must be a project address, coord:<project>; "
                "a name is content and may change")
    return address


def _fetch_policy(value: object) -> FetchPolicy:
    if type(value) is not dict:
        _refuse("config fetch must be a table")
    extra = sorted(set(value) - {"policy", "max_bytes"})
    if extra or "policy" not in value:
        _refuse(f"config fetch takes exactly policy and optionally max_bytes; "
                f"missing policy: {'policy' not in value}, unknown {extra}")
    if value["policy"] not in _FETCH_POLICIES:
        _refuse(f"config fetch policy must be one of {list(_FETCH_POLICIES)}")
    max_bytes = value.get("max_bytes", 0)
    if type(max_bytes) is not int or max_bytes < 0:
        _refuse("config fetch max_bytes must be an integer, 0 or more")
    return FetchPolicy(value["policy"], max_bytes)


def _contract_entry_shape(raw: object, key: str) -> None:
    # An entry is a genesis document's path, or a successor document with the
    # predecessors its lineage compiles against, oldest first.
    if type(raw) is not list:
        _refuse(f"config {key} must be a list")
    for entry in raw:
        if type(entry) is str:
            continue
        if type(entry) is not dict or set(entry) - {"document", "predecessors"}:
            _refuse(f"config {key} entry must be a path or a table with document and predecessors")
        if type(entry.get("document")) is not str or not entry["document"]:
            _refuse(f"config {key} entry table needs `document`, a path")
        predecessors = entry.get("predecessors")
        if type(predecessors) is not list or not predecessors or any(
            type(value) is not str for value in predecessors
        ):
            _refuse(f"config {key} entry table needs `predecessors`, a non-empty list of paths "
                    "oldest first")


def _contract_entries(
    raw: list, located: Callable[[str], Path], base
) -> list[tuple[DomainContract, OperatorPlan | None]]:
    return [
        load_contract_document(located(entry), base)
        if type(entry) is str
        else load_contract_chain(
            located(entry["document"]), [located(value) for value in entry["predecessors"]], base
        )
        for entry in raw
    ]


@dataclass(frozen=True)
class RepinConfig:
    world_id: str
    world_root: Path
    corpus_roots: tuple[Path, ...]
    write_root: Path
    available: tuple[DomainContract, ...]
    write_profile: ProfileSpec


def _checked_path(path: Path, *, file: bool = False) -> Path:
    """Keep the original path through inspection and the kernel call."""
    path = path.absolute()
    if ".." in path.parts:
        _refuse(f"parent traversal in {path}")
    try:
        for part in (*reversed(path.parents), path):
            info = part.lstat()
            expected = stat.S_ISREG if file and part == path else stat.S_ISDIR
            if not expected(info.st_mode):
                _refuse(f"unexpected path type or symlink at {part}")
    except OSError as caught:
        _refuse(f"cannot inspect {path}: {caught}")
    return path


def load_repin_config(path: Path) -> RepinConfig:
    result = _load_config(_checked_path(path, file=True), offline=True)
    assert isinstance(result, RepinConfig)
    return result


def load_config(path: Path) -> ScienceConfig:
    result = _load_config(path, offline=False)
    assert isinstance(result, ScienceConfig)
    return result


def _load_config(path: Path, *, offline: bool) -> ScienceConfig | RepinConfig:
    if not path.is_file():
        _refuse(f"config file not found: {path}")
    try:
        contents = path.read_bytes()
        raw = tomllib.loads(contents.decode("utf-8"))
    except (OSError, UnicodeDecodeError, tomllib.TOMLDecodeError):
        _refuse("config is not valid TOML")
    if type(raw) is not dict:
        _refuse("config must be a table")
    missing, unknown = set(_KEYS) - set(raw), set(raw) - set(_KEYS) - set(_OPTIONAL_KEYS)
    if missing or unknown:
        _refuse(f"config must contain exactly the required keys; missing {sorted(missing)}, "
                f"unknown {sorted(unknown)}")
    if any(type(raw[key]) is not str for key in ("world_root", "world_id", "operations_root")):
        _refuse("config paths and world_id must be strings")
    if "service_socket" in raw and type(raw["service_socket"]) is not str:
        _refuse("config service_socket must be a string")
    if type(raw["corpus_roots"]) is not list or any(
        type(value) is not str for value in raw["corpus_roots"]
    ):
        _refuse("config corpus_roots must be a list of strings")
    if type(raw["domains"]) is not list or any(
        type(value) is not str for value in raw["domains"]
    ):
        _refuse("config domains must be a list of strings")
    _contract_entry_shape(raw["contracts"], "contracts")
    if "write_root" in raw and type(raw["write_root"]) is not str:
        _refuse("config write_root must be a string")
    read_contracts = raw.get("read_contracts", [])
    _contract_entry_shape(read_contracts, "read_contracts")
    if "sharing_root" in raw and type(raw["sharing_root"]) is not str:
        _refuse("config sharing_root must be a string")
    accept = raw.get("accept", [])
    if type(accept) is not list or any(
        type(value) is not str or not _WORLD_ID_RE.fullmatch(value) for value in accept
    ):
        _refuse("config accept must be a list of world ids, 32 lowercase hex characters each")
    keep = raw.get("keep", [])
    if type(keep) is not list:
        _refuse("config keep must be a list of corpus ids, 32 lowercase hex characters each")
    for entry in keep:
        if type(entry) is not str or not _WORLD_ID_RE.fullmatch(entry):
            _refuse(f"config keep entry {entry!r} must be a corpus id, 32 lowercase hex characters")
    acquire = raw.get("acquire", {})
    if not isinstance(acquire, dict):
        _refuse("config acquire must be a table")
    acquire = dict(acquire)
    evidence_limit = acquire.pop("max_import_evidence_bytes", _DEFAULT_IMPORT_EVIDENCE_BYTES)
    if type(evidence_limit) is not int or evidence_limit < 1:
        _refuse("acquire max_import_evidence_bytes must be a positive integer")
    fetch = _fetch_policy(raw["fetch"]) if "fetch" in raw else FetchPolicy("records-only", 0)
    if type(raw["store_root"]) is not str:
        _refuse("config store_root must be a string")
    read_store_roots = raw.get("read_store_roots", [])
    if type(read_store_roots) is not list or any(
        type(value) is not str or not value for value in read_store_roots
    ):
        _refuse("config read_store_roots must be a list of nonempty path strings")
    coordination = raw["coordination"]
    if coordination is False:
        coordination = None
    elif type(coordination) is not int or coordination < 1:
        _refuse("config coordination must be a coordination contract version (an integer) or false")
    default_project = None
    if "default_project" in raw:
        if coordination is None:
            _refuse("config default_project needs a resolver, and this configuration sets "
                    "`coordination = false`")
        default_project = _project_address(raw["default_project"])
    if not _WORLD_ID_RE.fullmatch(raw["world_id"]):
        _refuse("config world_id must be 32 lowercase hex characters")
    if offline and "sharing_root" in raw:
        _refuse("offline base maintenance cannot use sharing_root")
    base_dir = path.parent if offline else path.resolve().parent

    def located(value: str) -> Path:
        return (base_dir / value).resolve()

    def managed(value: str) -> Path:
        return _checked_path(base_dir / value) if offline else located(value)

    world_root = managed(raw["world_root"])
    corpus_roots = tuple(managed(value) for value in raw["corpus_roots"])
    write_root = managed(raw["write_root"]) if "write_root" in raw else None
    store_root, *read_roots = _unique_store_roots(
        located(raw["store_root"]), tuple(located(value) for value in read_store_roots))

    try:
        domains = [shipped_domain_contract(namespace) for namespace in raw["domains"]]
    except ProfileError as caught:
        _refuse(f"config domains do not compile: {caught}")
    base = shipped_base_contract()
    local = _contract_entries(raw["contracts"], located, base)
    readable = _contract_entries(read_contracts, located, base)
    activated = {contract.content_identity for contract, _ in local}
    both = sorted(contract.namespace for contract, _ in readable if contract.content_identity in activated)
    if both:
        _refuse(f"config lists {both} in both contracts and read_contracts; a document is "
                "activated for the writer or available to read mounts only")
    try:
        profile = compile_profile(
            base,
            domains + [contract for contract, _ in local],
            coordination=None if coordination is None else shipped_coordination(coordination),
        )
    except ProfileError as caught:
        _refuse(f"config contracts do not compile: {caught}")
    plans = tuple(plan for _, plan in local if plan is not None)
    for plan in plans:
        validate_plan(plan, profile)
    if write_root is not None:
        if write_root not in corpus_roots:
            _refuse(f"config write_root {write_root} is not one of corpus_roots")
    elif len(corpus_roots) == 1:
        (write_root,) = corpus_roots
    else:
        _refuse(f"config names {len(corpus_roots)} corpus_roots and no write_root; "
                "name the one the session writes")
    available = tuple(contract for contract, _ in local + readable)
    acquisition = AcquisitionBounds.from_mapping(acquire)
    if offline:
        return RepinConfig(raw["world_id"], world_root, corpus_roots, write_root, available, profile)
    operations_root = located(raw["operations_root"])
    sharing_root = located(raw["sharing_root"]) if "sharing_root" in raw else None
    if sharing_root is not None:
        # The write root is decided over the configured roots above; mounts only add reads.
        try:
            registry = SharingRegistry(sharing_root)
            rebuild_pairs(registry, operations_root)
            mounted = registry.mounted_roots()
        except SharingRegistryMalformed as caught:
            _refuse(f"sharing registry entry {caught.entry} is malformed: {caught.reason}")
        except (SharingRegistryStale, SharingReplayRefused) as caught:
            _refuse(f"sharing registry {sharing_root}: {caught}")
        for root in mounted:
            if not (root / "corpus.yaml").is_file():
                _refuse(f"mounted pin for corpus {root.name} has no corpus at {root}")
        corpus_roots = tuple(sorted({*corpus_roots, *(root.resolve() for root in mounted)}))
        if write_root not in corpus_roots:
            _refuse(f"config write_root {write_root} is not one of the corpus roots")
    # The socket defaults beside the operations root. AF_UNIX caps the path at
    # 107 bytes and a worktree checkout's operations root already exceeds it,
    # so the key exists to name a short path; both `science serve` and the
    # CLI's write routing read it here, which is what keeps them agreeing.
    service_socket = (
        located(raw["service_socket"])
        if "service_socket" in raw
        else operations_root / "service.sock"
    )
    attended_scope = {
        "settings": {name: value for name, value in raw.items() if name != "service_socket"},
        "paths": list(map(str, (world_root, operations_root, write_root, store_root, *corpus_roots, *read_roots))),
        "sharing_root": None if sharing_root is None else str(sharing_root),
        "base_contract": profile.base_contract_identity,
        "domains": dict(profile.activated_contracts),
        "read_contracts": [contract.content_identity for contract, _ in readable],
    }
    scope_json = json.dumps(attended_scope, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return ScienceConfig(
        world=WorldConfig(
            world_root=world_root,
            world_id=raw["world_id"],
            corpus_roots=corpus_roots,
        ),
        operations_root=operations_root,
        operations_root_redirected=Path(os.path.abspath(base_dir / raw["operations_root"])) != operations_root,
        profile=profile,
        service_socket=service_socket,
        store_root=store_root,
        read_store_roots=tuple(read_roots),
        coordination=coordination,
        write_root=write_root,
        plans=plans,
        default_project=default_project,
        available_contracts=available,
        sharing_root=sharing_root,
        accept=tuple(accept),
        fetch=fetch,
        acquire=acquisition,
        max_import_evidence_bytes=evidence_limit,
        keep=tuple(keep),
        source=(path, sha256(contents).hexdigest()),
        attended_configuration_sha256=sha256(scope_json.encode()).hexdigest(),
    )


def resolve_config_path(cli_value: str | None, env: Mapping[str, str] | None = None) -> Path:
    env = os.environ if env is None else env
    if cli_value:
        return Path(cli_value)
    if "SCIENCE_CONFIG" in env:
        return Path(env["SCIENCE_CONFIG"])
    _refuse("no --config and no SCIENCE_CONFIG")
    raise AssertionError


def _base_pin_message(root: Path, pinned: str, shipped: str) -> str:
    reason = (
        f"Corpus manifest {root / 'corpus.yaml'} pins base {pinned}. "
        f"The corpus cannot be read under the shipped base {shipped}. "
    )
    if supports_base_repin(pinned, shipped):
        return reason + (
            "Back up the complete world and take it offline before checking eligibility "
            "with science-repin-base prepare."
        )
    return reason + (
        "Beliefs provides neither a compatibility reader nor a migration for this pair. "
        "To use the shipped base, recreate the records in a new corpus. "
        "Where identities change, this is a new measurement."
    )


def require_write_root_pins(config: ScienceConfig) -> None:
    """the writer's stated profile must be exactly what the write
    root's manifest pins, and a configuration that disagrees is refused by name.
    Only the write root is checked: a read mount is mounted under whatever it
    pins. Report a verified base mismatch before advising on domain pins.
    Two domain mistakes reach this check: a pre-coordination configuration
    upgraded with `coordination = N`, and a read
    mount's contract listed under `contracts`, which activates it for the
    writer, instead of `read_contracts`. A root whose manifest is missing or
    malformed is left to the kernel's own named `SessionRefused` for a session,
    and to `corpus_id_at` for a sessionless read."""
    root = config.write_root
    try:
        pins = load_manifest(root).profile
    except (ManifestMissing, ManifestMalformed):
        return
    shipped = f"science:{shipped_base_contract().content_identity}"
    if pins.science_contract != shipped:
        error = ContractMismatch(_base_pin_message(root, pins.science_contract, shipped))
        raise Refused(kernel_refusal(error))
    pinned = pins.domains
    wanted = {namespace: f"{namespace}:{identity}"
              for namespace, identity in config.profile.activated_contracts.items()}
    if config.coordination is not None:
        namespace = shipped_coordination(config.coordination).namespace
        if namespace not in pinned:
            _refuse(f"the configuration asks for coordination the corpus at {root} does not pin; "
                    "set `coordination = false` for a corpus adopted before coordination")
        if pinned[namespace] != wanted[namespace]:
            _refuse(f"the corpus at {root} pins coordination contract {pinned[namespace]}, not the one "
                    f"`coordination = {config.coordination}` compiles; set `coordination` to the version it pins")
    unpinned = sorted(set(wanted) - set(pinned))
    if unpinned:
        _refuse(f"the writer activates {unpinned}, which the write root {root} does not pin; a contract "
                "only a read mount pins belongs in read_contracts, not contracts")
    disagreeing = sorted(namespace for namespace in pinned if pinned[namespace] != wanted.get(namespace))
    if disagreeing:
        _refuse(f"the write root {root} pins {[pinned[namespace] for namespace in disagreeing]}, which the "
                "writer's profile does not activate; the writer's profile is exactly the write root's pins")


@dataclass(frozen=True)
class Mount:
    """One configured root as a read sees it: its corpus id, a view opened at
    the context's first read, and the profile its records decode under."""
    corpus_id: str
    root: Path
    view: ReadView
    profile: ProfileSpec


def mount_profiles(config: ScienceConfig) -> dict[Path, ProfileSpec]:
    """Every configured root under the profile its own manifest pins:
    the write root under the writer's stated profile, every other root compiled
    from its pins against the shipped packs and the available documents.
    Availability never becomes activation."""
    from beliefs.mount import compile_mount_profile

    profiles = {}
    for root in config.world.corpus_roots:
        if root == config.write_root:
            profiles[root] = config.profile
            continue
        try:
            profiles[root] = compile_mount_profile(root, available=config.available_contracts)
        except MountPinUnresolved as caught:
            if caught.namespace == "science":
                shipped = f"science:{shipped_base_contract().content_identity}"
                _refuse(_base_pin_message(root, caught.pin, shipped))
            _refuse(f"the read mount {root} pins {caught.pin}, which no shipped pack and no "
                    "document in contracts or read_contracts carries")
        except (ManifestMissing, ManifestMalformed) as caught:
            _refuse(f"the read mount {root} has no readable manifest: {caught}")
    return profiles


def live_mounts(config: ScienceConfig, world, registry) -> tuple[Mount, ...]:
    """Current admitted live inputs, reopened by root rather than the session's frozen mounts."""
    admitted = {item.corpus_id for item in world.registry().admissions}
    roots = {root.resolve() for root in config.world.corpus_roots}
    roots.update(registry.root_for(pin.corpus_id).resolve() for pin in registry.pins()
                 if pin.corpus_id in admitted and world.status(pin.corpus_id).live)
    keyed = sorted((corpus_id_at(root), root) for root in roots)
    keyed = [(corpus, root) for corpus, root in keyed if corpus in admitted and world.status(corpus).live]
    live_config = replace(config, world=replace(config.world, corpus_roots=tuple(root for _, root in keyed)))
    profiles = mount_profiles(live_config)
    return tuple(Mount(corpus, root, ReadView.opened_at(root), profiles[root]) for corpus, root in keyed)


def corpus_id_at(root: Path) -> str:
    """The root's corpus id, or a refusal naming the root: a missing or
    malformed manifest is a configuration state, never an internal error."""
    try:
        return load_manifest(root).corpus_id
    except (ManifestMissing, ManifestMalformed) as caught:
        _refuse(f"the corpus root {root} has no readable manifest: {caught}")


def _retired(status) -> bool:
    return status.known and not status.live


@dataclass(frozen=True)
class ReadContext:
    world: object
    config: ScienceConfig
    selection: object = None  # a beliefs.coordination.CoordinationAddress or None; typed
    # `object` because `beliefs.coordination` is imported lazily like the rest
    # of this module's kernel reads.

    capture_guard: AbstractContextManager = field(default_factory=nullcontext, compare=False, repr=False, kw_only=True)

    # Installed for one trusted run or replay invocation only.
    job_slot: AbstractContextManager = field(default_factory=nullcontext, compare=False, repr=False)

    @classmethod
    def open(cls, config: ScienceConfig) -> ReadContext:
        return cls(world=open_world_read(config.world), config=config)

    @classmethod
    def open_detached(cls, config: ScienceConfig) -> ReadContext:
        """Open the actor's read context without recovering world transactions."""
        try:
            world = open_world_detached(config.world)
        except WORLD_READ_ERRORS as error:
            raise Refused(kernel_refusal(error)) from error
        return cls(world=world, config=config)

    def current_project(self):
        """The selected project's unpinned address, or refuse: a subordinate
        record's address is (project identity, local id), and with nothing
        selected there is no project identity to bind."""
        if self.selection is None:
            raise Refused(Refusal(
                "no-current-project",
                "no project is selected; select one with `project-select` (questions, hypotheses "
                "and topics need none)",
            ))
        return self.selection

    @cached_property
    def _profiles(self) -> dict[Path, ProfileSpec]:
        # Compiled once per context; a dispatcher's per-invocation `replace`
        # builds a fresh context, so a command compiles once.
        return mount_profiles(self.config)

    @cached_property
    def _views(self) -> tuple[tuple[str, Path, ReadView], ...]:
        # Every configured root opened once per context, ordered by corpus id
        # then root, every manifest read before any view opens; a refusal is
        # never cached, so it repeats at each read entry point. A view indexes
        # its corpus as of its opening, and a read command reads the corpora as
        # of its first read: the dispatcher's per-invocation `replace` builds a
        # fresh context, so the cache never outlives an invocation.
        keyed = sorted((corpus_id_at(root), str(root), root) for root in self.config.world.corpus_roots)
        return tuple((corpus_id, root, ReadView.opened_at(root)) for corpus_id, _, root in keyed)

    def mounts(self) -> tuple[Mount, ...]:
        """One mount per configured root, ordered by corpus id then root, over
        the context's views. Profiles first, so a root that cannot be mounted
        refuses by name before any view opens."""
        profiles = self._profiles
        return tuple(Mount(corpus_id, root, view, profiles[root]) for corpus_id, root, view in self._views)

    def read_views(self) -> tuple[tuple[str, ReadView], ...]:
        """One view per configured root, ordered by corpus id then root. Two
        roots carrying the same corpus id both appear: that state is the
        registry's `duplicate-carrier` finding, which `status` reports, and a
        read context that refused or deduplicated would hide it."""
        return tuple((corpus_id, view) for corpus_id, _, view in self._views)

    def load_record(self, uid: str, record_id: str):
        for _, read_view in self.read_views():
            if read_view.holds(record_id):
                node = read_view.get(record_id)
                if node.uid == uid:
                    return node
        raise Refused(Refusal("unknown-cursor", f"record {record_id!r} not found"))

    def write_view(self) -> ReadView:
        """The write root's view, opened now, never the context's cached one:
        what a write command reads the records it is given in, after its own
        writes."""
        return ReadView.opened_at(self.config.write_root)

    def dataset_at(self, address: str):
        from science.holdings import dataset_at
        return dataset_at([(cid, view) for cid, view in self.read_views()
                           if not _retired(self.world.status(cid))], address)

    def snapshot(self, profile: ProfileSpec | None = None, *, nodes, observations):
        """Resolution over the caller's selected local or epoch capture."""
        from science.vocabulary import snapshot
        return snapshot(self.config.profile if profile is None else profile, nodes, self._stores, observations)

    def authoring_snapshot(self, profile: ProfileSpec | None = None, *, records):
        """Resolution over the same accepted live session used for dependencies."""
        return self.snapshot(profile, nodes=records.iter_stored(), observations=records.observations)

    @cached_property
    def _observations(self):
        from science.holdings import found_observations
        return found_observations(self.read_views(), self.world)

    def observations(self):
        """The holdings reduced once per context, over the context's views."""
        return self._observations

    @cached_property
    def _stores(self) -> dict[str, Path]:
        return configured_stores(self.config)

    def store_id(self) -> str:
        """The write store's identity within this context's admitted mapping."""
        root = self.config.store_root.resolve()
        return next(identity for identity, carrier in self._stores.items() if carrier == root)

    def held_path(self, address: str) -> Path:
        from science.holdings import held_path
        return held_path(self.read_views(), self.world, self._stores, address)

    def held_resources(self, address: str) -> dict[str, Path | HeldTree]:
        from science.holdings import held_resources

        return held_resources(self.read_views(), self.world, self._stores, address)

    def is_held(self, node) -> bool:
        from science.holdings import is_held
        return is_held(self.read_views(), self.world, node)

    def coordination(self):
        """A live resolver over every configured root, each under its own
        manifest's profile."""
        from beliefs.corpus import CoordinationResolver

        if self.config.coordination is None:
            raise Refused(Refusal("invalid-input",
                                  "coordination = false in this configuration; there is no resolver to ask"))
        # Every root's manifest read by name first: a resolver over a root
        # without one would stop at a bare ManifestMissing.
        for root in self.config.world.corpus_roots:
            corpus_id_at(root)
        require_write_root_pins(self.config)
        return CoordinationResolver(self._profiles)

    def coordination_capture(self, kinds):
        """One bound read of the session's mounted coordination history and the world's
        live evidence (beliefs `capture_coordination`), for placement. Every kernel
        refusal of the read arrives as `kernel-refused`, its class name in `data.kind`."""
        from beliefs.errors import (AddressMapConflict, BuildContended, CaptureDrift, ContractMismatch,
                                    CoordinationHistoryMalformed, CorpusStateMalformed, ResolutionRefused,
                                    SelectionRefused)
        from beliefs.world.live import capture_coordination

        self.coordination()
        try:
            return capture_coordination(self.world, self._profiles, kinds)
        except (AddressMapConflict, BuildContended, CaptureDrift, ContractMismatch, CoordinationHistoryMalformed,
                CorpusStateMalformed, ResolutionRefused, SelectionRefused) as caught:
            raise Refused(kernel_refusal(caught)) from None

    def pins(self, root: Path | None = None):
        return load_manifest(self.config.write_root if root is None else root).profile

    def epoch_identity(self, *, absent: str | None = None) -> str:
        """The current epoch's packaging identity, or `absent` when none is
        published — the evaluator's snapshot literal unless a caller names the
        field it fills (a verification's epoch is spelled differently)."""
        from beliefs.errors import EpochUnknown
        from beliefs.world.read import current_epoch

        from science.closure import NO_EPOCH_SNAPSHOT
        try:
            return current_epoch(self.world).packaging_identity
        except EpochUnknown:
            return NO_EPOCH_SNAPSHOT if absent is None else absent

    def mount_holding(self, ref: str) -> Mount:
        """A configured holder of `ref`: equal copies prefer the write root,
        then the least corpus id; differing copies refuse naming every holder."""
        holders = [mount for mount in self.mounts() if mount.view.holds(ref)]
        if not holders:
            raise Refused(Refusal("invalid-input", f"{ref!r} is not in the configured corpora"))
        return self._holder_among(holders, ref)

    def _holder_among(self, holders: list[Mount], ref: str) -> Mount:
        if len(holders) > 1 and len({content_identity(mount.view.get(ref)) for mount in holders}) > 1:
            raise Refused(Refusal("invalid-input",
                                  f"{ref!r} is held by corpora {', '.join(m.corpus_id for m in holders)}; "
                                  "the copies differ"))
        return min(holders, key=lambda mount: (mount.root != self.config.write_root, mount.corpus_id))

    def _require_live(self, mount: Mount, ref: str) -> None:
        if _retired(self.world.status(mount.corpus_id)):
            raise Refused(Refusal(
                "corpus-retired",
                f"corpus {mount.corpus_id} holding {ref!r} is retired; reopen the session",
                {"corpus": mount.corpus_id, "record": ref},
            ))

    def session_mounts(self) -> tuple[Mount, ...]:
        """The corpora a write may cite: the write
        root, plus every read mount when coordination is on, which is exactly
        what `open_session` hands the kernel writer as its read mounts."""
        mounts = self.mounts()
        if self.config.coordination is None:
            return tuple(mount for mount in mounts if mount.root == self.config.write_root)
        return mounts

    def has_read_mounts(self) -> bool:
        """Whether the session mounts more than the write root, answered from
        the configuration alone: with coordination on the session is every
        configured root (one mount each), and with it off the write root only."""
        return self.config.coordination is not None and len(self.config.world.corpus_roots) > 1

    @cached_property
    def _world_read(self):
        """The session's epoch currency, computed once per context: a `Current`,
        or the `Refused` saying why there is none."""
        from science.world_belief import epoch_currency
        try:
            return epoch_currency(self.world, self.session_ids())
        except Refused as caught:
            return caught

    def world_read(self):
        current = self._world_read
        if isinstance(current, Refused):
            raise current
        return current

    @cached_property
    def _world_inputs(self):
        """The current epoch, the observations and the world read's supplied
        context, computed once per context: none depends on the proposition.
        A context without a current epoch refuses on every access, uncached."""
        return self.world_inputs(self.world_read())

    def world_inputs(self, current):
        from science.world_belief import world_context
        from science.holdings import found_observations
        observations = found_observations([(cid, current.view) for cid in self.session_ids()], self.world)
        pins = {mount.corpus_id: self.pins(mount.root) for mount in self.session_mounts()}
        return current, observations, world_context(current, observations, pins)

    def session_ids(self) -> frozenset[str]:
        return frozenset(mount.corpus_id for mount in self.session_mounts())

    def cited(self, ref: str) -> Mount:
        """A live session holder of `ref`, choosing among equal copies as
        `mount_holding` does; none names any configured holder outside the session."""
        session = self.session_mounts()
        holders = [mount for mount in session if mount.view.holds(ref)]
        if holders:
            mount = self._holder_among(holders, ref)
            self._require_live(mount, ref)
            return mount
        inside = {mount.root for mount in session}
        outside = [corpus_id_at(root) for root in self.config.world.corpus_roots
                   if root not in inside and ReadView.opened_at(root).holds(ref)]
        where = (f"; corpus {', '.join(outside)} holds it, but coordination = false, so this session "
                 "mounts only the write root" if outside else "")
        raise Refused(Refusal("invalid-input", f"{ref!r} is not in the session's corpora{where}"))

    def own(self, ref: str) -> ReadView:
        """The write root's view, holding `ref`: a record a command changes is
        the write root's own."""
        view = self.write_view()
        if view.holds(ref):
            return view
        elsewhere = [mount.corpus_id for mount in self.mounts()
                     if mount.root != self.config.write_root and mount.view.holds(ref)]
        where = (f"; read mount {', '.join(elsewhere)} holds it, and a record this command changes must "
                 "be in the write root" if elsewhere else "")
        raise Refused(Refusal("invalid-input", f"{ref!r} is not in the write root{where}"))

    def _context(self, mount: Mount, observations, proposition: str):
        from science.closure import supplied_context
        from beliefs import stored
        assessments = [(node, stored.assessment_value(node, profile=mount.profile))
                       for node in mount.view.iter_stored() if node.kind == "assessment"]
        # Keyed as `gather` reads it: the stored assessment's identity, attributed
        # to the one corpus that holds it.
        node_corpus = {value.identity(): (mount.corpus_id,) for _, value in assessments}
        # The lineage snapshot walks from each observed dataset through this
        # mount's view, which resolves only its own datasets; evidence resting
        # outside the corpus is the kernel's input-outside-corpus refusal.
        declared = {address: found for address, found in observations.items() if mount.view.holds(address)}
        return supplied_context(mount.view, corpus_id=mount.corpus_id, pins=self.pins(mount.root),
                                epoch_identity=self.epoch_identity(), observations=declared,
                                node_corpus=node_corpus)

    def evaluation_observations(self, proposition: str):
        """Observations from the same holder or current epoch as belief inputs."""
        if self.has_read_mounts():
            return self._world_inputs[1]
        from science.holdings import found_observations
        mount = self.mount_holding(proposition)
        return found_observations(((mount.corpus_id, mount.view),), self.world)

    @cached_property
    def _acceptance(self):
        from science import acceptance
        return acceptance.acceptance_inputs(self)

    def acceptance_inputs(self):
        """The accept policy's inputs, read once per context: the kernel's predicate, `next`'s classification,
        `show` and belief's explanation all describe this one snapshot, whatever the registry does meanwhile.
        A dispatcher's per-invocation `replace` builds a fresh context, so the next invocation reads the
        registry again; a refusal is never cached."""
        return self._acceptance

    def _evaluation_context(self, proposition: str):
        mount = self.mount_holding(proposition)
        if self.has_read_mounts():
            current, observations, context = self._world_inputs
            view = current.view
        else:
            view = mount.view
            observations = self.evaluation_observations(proposition)
            context = self._context(mount, observations, proposition)
        return view, self.evaluation_arguments(view, mount, observations, context)

    def evaluation_arguments(self, view, mount, observations, context):
        from science.acceptance import policy
        return dict(observations=observations, context=context, profile=mount.profile,
            resolution=self.snapshot(mount.profile, nodes=view.iter_stored(), observations=observations),
            acceptance=policy(self))

    def gather_inputs(self, proposition: str, *, key: str):
        """Accepted, unretracted evidence for exactly one assessed target key."""
        from science.closure import gather_inputs
        view, arguments = self._evaluation_context(proposition)
        return gather_inputs(view, proposition, key=key, **arguments)

    def claim_view(self, proposition: str):
        """Discover and evaluate native target keys under one captured read."""
        from science.closure import claim_view
        view, arguments = self._evaluation_context(proposition)
        return claim_view(view, proposition, **arguments)

    def evaluate(self, proposition: str, *, key: str | None = None):
        from science.closure import evaluate
        view, arguments = self._evaluation_context(proposition)
        return evaluate(view, proposition, key=key, **arguments)
