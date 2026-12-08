"""Derive catalog facts from frozen local evidence and the kernel's readers."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
import re

from beliefs import stored
from beliefs.corpus import ReadView
from beliefs.decode import stored_claim_terms
from beliefs.errors import (
    DecodeError, FacetPayloadRefused, LogEvidenceRefused, MalformedRecord, ObserverCarrierInvalid,
    PublicationArrivalRefused, RecordError,
)
from beliefs.holdings.adapter import dataset_observations
from beliefs.holdings.records import Found, UrlLocator
from beliefs.record import OUTCOMES
from beliefs.root import evaluate_copy, log_seam
from beliefs.runrecord import decode_projection, decode_run_closure, decode_run_record
from beliefs.session.ledger import LedgerReader, LedgerUnreadable, read_ledger_evidence
from beliefs.verify import decode_verification
from beliefs.world import Fresh
from beliefs.world.anchors import CorpusSubject
from beliefs.world.logmodel import WellFormedView
from beliefs.world.verify import ArtifactCarrier, ObserverSet
from nodes.core.errors import RefError

from science.holdings import reduced_heads
from science.publication import MarkerFields, artifact_identity, marker_fields, marker_of, require_remote_location
from science.refusal import Refusal, Refused
from science.sharing import Observation, Pin


def _refuse(message: str) -> Refused:
    return Refused(Refusal("invalid-input", message))


def _pin_fields(pin: Pin) -> dict:
    return {"corpus_id": pin.corpus_id, "marker": pin.marker, "artifact": pin.artifact}


@dataclass(frozen=True)
class _Publication:
    pin: Pin
    marker: MarkerFields
    view: ReadView
    history: tuple[Observation, ...]


@dataclass(frozen=True)
class HeldEvidence:
    author: str
    publications: dict[str, _Publication]
    views: dict[str, ReadView]
    worlds: dict[str, str]
    write_corpus: str
    verified: frozenset[tuple[str, str]]
    active: tuple[dict, ...]
    heads: tuple

    @property
    def pins(self) -> tuple[Pin, ...]:
        return tuple(item.pin for item in self.publications.values())

    def basis(self) -> tuple:
        return (
            tuple((item.pin, item.marker, item.history) for item in self.publications.values()),
            tuple((cid, tuple(sorted(node.model_dump_json() for node in view.iter_stored())))
                  for cid, view in sorted(self.views.items())),
            self.worlds, self.write_corpus, self.verified, self.active, self.heads,
        )

    def _record(self, ref: str):
        for view in self.views.values():
            if view.holds(ref):
                return view.get(ref)
        raise _refuse(f"held record {ref} is unavailable")

    def _world(self, corpus: str, ref: str) -> str | None:
        publication = self.publications.get(corpus)
        if publication is not None and ref in publication.marker.attributions:
            origin, marker = publication.marker.attributions[ref]
            carrier = self.publications.get(origin)
            if carrier is None or carrier.pin.marker != marker:
                return None
            return carrier.pin.world
        return self.worlds.get(corpus)

    def entries(self) -> tuple[dict, ...]:
        try:
            return tuple(self._entry(item) for item in self.publications.values())
        except (RecordError, DecodeError, FacetPayloadRefused, RefError) as error:
            raise _refuse(str(error)) from error

    def _entry(self, item: _Publication) -> dict:
        pin, marker, view = item.pin, item.marker, item.view
        records = [view.get(ref) for ref in sorted(marker.selection)]
        propositions = {stored.assessment_reference(node).proposition for node in records if node.kind == "assessment"}
        terms = {ref.term for node in records if node.kind == "proposition"
                 for group in stored_claim_terms(node) for ref in group}
        locations = [
            {"url": require_remote_location(fetch.location).locator, "observer": self.author,
             "outcome": "present", "at": fetch.at, "digest": pin.artifact, "revision": None, "from": None}
            for fetch in item.history if fetch.verdict == "validated" and fetch.location.startswith("https://")
        ]
        sources = [] if pin.source is None else [
            {"kind": pin.source.kind, "reference": pin.source.reference, "by": self.author, "from": None},
        ]
        return {
            **_pin_fields(pin), "world": pin.world, "view": marker.view, "supersedes": marker.supersedes,
            "superseded_by": [], "locations": locations, "pin_sources": sources,
            "kinds": dict(Counter(node.kind for node in records)), "propositions": sorted(propositions),
            "terms": sorted(terms), "datasets": [self._dataset(node) for node in records if node.kind == "dataset"],
            "execution": [], "inclusions": [], "contributed_by": [],
        }

    def _dataset(self, dataset) -> dict:
        declaration = stored.dataset_declaration(dataset)
        locations = []
        for head in self.active:
            if not dataset_observations(declaration, (head,), ()).observations:
                continue
            ref = stored.typed_ref("holdings-observation", head["head"])
            observations = [(cid, view.get(ref)) for cid, view in self.views.items() if view.holds(ref)]
            if not observations:
                raise _refuse(f"holdings head {ref} is unavailable in the frozen views")
            for cid, node in observations:
                observation = stored.holdings_observation_value(node)
                if self._world(cid, ref) != self.author:
                    continue
                if not isinstance(observation.outcome, Found) or not isinstance(observation.location, UrlLocator):
                    continue
                if re.fullmatch(r"sha256:[0-9a-f]{64}", observation.outcome.digest) is None:
                    continue
                try:
                    url = require_remote_location(observation.location.url).locator
                except Refused:
                    continue  # The kernel's URL vocabulary includes locations the wire cannot represent.
                locations.append({"url": url, "observer": self.author, "outcome": "present",
                                  "digest": observation.outcome.digest.removeprefix("sha256:"),
                                  "revision": None, "at": observation.observed_at, "from": None})
        return {"identity": dataset.id, "locations": locations,
                "redistribution": [{"by": self.author, "from": None, "status": "unknown",
                                    "basis": f"{dataset.id} has no declared redistribution terms"}]}

    def execution(self, corpus_id: str, claim: dict) -> dict:
        ref = claim["verification"]
        try:
            repository = require_remote_location(claim["repository"]).locator
            bundle = require_remote_location(claim["bundle"]).locator
            if re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", claim["commit"]) is None:
                raise _refuse(f"execution claim {ref}: expected an immutable Git commit")
            publication = self.publications.get(corpus_id)
            if publication is None or claim["run"] not in publication.marker.selection:
                raise _refuse(f"execution claim {ref}: {claim['run']} is not a selected held run of {corpus_id}")

            host = self.views[self.write_corpus]
            if not host.holds(ref):
                raise _refuse(f"execution claim {ref}: no such verification in the host write corpus")
            node = host.get(ref)
            if (node.uid, node.id) not in self.verified:
                raise _refuse(f"execution claim {ref}: no durable host verify invocation minted this record")
            verified = decode_verification(node)
            if verified is None or verified.verdict != "passed":
                raise _refuse(f"execution claim {ref}: a passed verification report is required")
            original_ref = stored.typed_ref("run", verified.original)
            if original_ref != claim["run"]:
                raise _refuse(f"execution claim {ref}: verification names {original_ref}, expected {claim['run']}")
            replayed_ref = stored.typed_ref("run", verified.replayed)
            original = decode_run_closure(publication.view.get(original_ref))
            replayed = decode_run_closure(self._record(replayed_ref))
            if original.recipe.identity() != replayed.recipe.identity():
                raise _refuse(f"execution claim {ref}: replayed recipe differs from the original")
            if verified.assessment is not None:
                assessment = self._assessment_target(node, verified)
                if assessment.id not in publication.marker.selection:
                    raise _refuse(f"execution claim {ref}: assessment {assessment.id} is outside the selection")
            elif original.recipe.shape != "dataset-production":
                raise _refuse(f"execution claim {ref}: an assessment run requires a verification target")
            return {"run": original_ref, "by": self.author, "from": None, "repository": repository,
                    "commit": claim["commit"], "bundle": bundle, "verification": node.id,
                    "original": original_ref, "replayed": replayed_ref, "scope": verified.scope,
                    "at": replayed.occurrence.started_at}
        except (RecordError, DecodeError, FacetPayloadRefused, RefError) as error:
            raise _refuse(f"execution claim {ref}: {error}") from error

    def _assessment_target(self, node, verification):
        assessment = self._record(_verification_target(node))
        basis = stored.assessment_reference(assessment)
        if basis.identity() != verification.assessment or basis.run != verification.original:
            raise _refuse(f"{node.id}: claimed assessment or run differs from {assessment.id}")
        return assessment

    def summary(self) -> dict:
        try:
            return self._summary()
        except (RecordError, DecodeError, FacetPayloadRefused, RefError) as error:
            raise _refuse(str(error)) from error

    def _summary(self) -> dict:
        references = {}
        assessments = {}
        producers = defaultdict(set)
        verifications = defaultdict(list)
        for corpus, view in self.views.items():
            for raw in view.iter_stored():
                if raw.kind == "holdings-observation":
                    at = stored.holdings_observation_value(view.get(raw.id)).observed_at
                elif raw.kind == "run":
                    at = _run_time(view.get(raw.id))
                else:
                    at = None
                references[raw.id] = {"reference": raw.id, "at": at}
                world = self._world(corpus, raw.id)
                if raw.kind == "assessment":
                    node = view.get(raw.id)
                    assessed = stored.assessment_reference(node)
                    outcome = node.facets[stored.ASSESSMENT_FACET].get("outcome")
                    if outcome not in OUTCOMES:
                        raise _refuse(f"{node.id}: malformed assessment outcome {outcome!r}")
                    if node.id in assessments and assessments[node.id] != (assessed, outcome):
                        raise _refuse(f"{node.id}: held assessment evidence disagrees between corpora")
                    assessments[node.id] = assessed, outcome
                    if world is not None:
                        producers[node.id].add(world)
                elif raw.kind == "verification":
                    node = view.get(raw.id)
                    checked = decode_verification(node)
                    observed = stored.verification_value(node) if checked is None else checked
                    if observed.assessment is not None:
                        target = _verification_target(node)
                        derivation = stored.verification_derivation(node)
                        original = None if derivation is None else stored.local_id("run", derivation[0])
                        verifications[target].append((node.id, world, observed, original))

        opposition = {"supported": "refuted", "refuted": "supported"}
        rows = []
        for assessment, (basis, direction) in sorted(assessments.items()):
            groups = defaultdict(set)
            for ref, world, observed, original in verifications[assessment]:
                if observed.assessment != basis.identity() or (original is not None and basis.run != original):
                    raise _refuse(f"{ref}: claimed assessment or run differs from {assessment}")
                groups[observed.scope, observed.verdict].add((ref, world))
            for (scope, outcome), findings in (groups or {(None, None): set()}).items():
                rows.append({
                    "assessment": assessment, "spec": basis.spec, "proposition": basis.proposition,
                    "verifications": sorted({ref for ref, _ in findings}), "scope": scope, "outcome": outcome,
                    "producing_worlds": sorted(producers[assessment] | {world for _, world in findings if world is not None}),
                    "opposite": sorted(ref for ref, (other, outcome) in assessments.items()
                                       if basis.proposition == other.proposition and opposition.get(direction) == outcome),
                })
        holdings = [{**_pin_fields(item.pin), "at": item.pin.fetch.at} for item in self.publications.values()]
        return {"by": self.author, "from": None, "holdings": holdings,
                "records": list(references.values()), "assessments": rows}


def _verification_target(node) -> str:
    targets = [str(relation.target) for relation in node.relations if relation.predicate == stored.VERIFIES]
    if len(targets) != 1:
        raise _refuse(f"{node.id}: an assessment verification names exactly one target")
    return targets[0]


def _run_time(node) -> str | None:
    if stored.RUN_CLOSURE_FACET not in node.facets:
        return None
    if decode_run_record(node) is None:
        raise _refuse(f"{node.id}: malformed run closure")
    projection = node.facets[stored.RUN_CLOSURE_FACET]["projection"]
    return decode_projection(projection.encode("utf-8"))["occurrence"]["started_at"]


def _local_verifications(operations, author: str, corpus: str) -> frozenset[tuple[str, str]]:
    records = set()
    sessions = operations / "sessions"
    if sessions.is_dir():
        for directory in sorted(path for path in sessions.iterdir() if path.is_dir()):
            ledger = read_ledger_evidence(operations, directory.name)
            if isinstance(ledger, LedgerUnreadable):
                raise _refuse(f"{directory.name}: {ledger.error}")
            if not isinstance(ledger, LedgerReader) or ledger.world_id != author:
                continue
            for call in ledger.invocations():
                # A committed act survives a lost invocation-close.
                if call.command == "verify":
                    for act in call.acts:
                        if act.corpus == corpus:
                            records.update(act.record_ids)
    return frozenset(records)


def _heads(roots) -> tuple:
    seam = log_seam()
    heads = []
    for root in sorted(roots):
        chain = seam.inspect_detached(root)
        if not isinstance(chain, WellFormedView):
            raise _refuse(f"{root}: held corpus has no readable chain head")
        heads.append((root, chain.tip, chain.pending))
    return tuple(heads)


def capture_evidence(ctx, registry) -> HeldEvidence:
    """Read detached local state. Call again before preparing to detect input drift."""
    config = ctx.config
    author = config.world.world_id
    try:
        pins = tuple(pin for pin in registry.pins() if pin.state in ("mounted", "retired"))
        live = frozenset(cid for cid, _ in ctx.read_views() if ctx.world.status(cid).live)
        roots = set(config.world.corpus_roots) | {registry.root_for(pin.corpus_id) for pin in pins}
        heads = _heads(roots)
        publications = {}
        for pin in pins:
            root = registry.root_for(pin.corpus_id)
            sibling = registry.head_artifact_for(pin.corpus_id).read_bytes()
            if artifact_identity(sibling) != pin.artifact:
                raise _refuse(f"{pin.corpus_id}: retained head artifact differs from pin")
            observers = ObserverSet((ArtifactCarrier.from_bytes(sibling),))
            verdict = evaluate_copy(root, CorpusSubject(pin.corpus_id), observers)
            if verdict != "validated":
                raise _refuse(f"{pin.corpus_id}: retained publication evaluates {verdict}")
            fields = marker_fields(marker_of(root))
            if (fields.uid, fields.world, fields.view) != (pin.marker, pin.world, pin.view):
                raise _refuse(f"{pin.corpus_id}: retained publication marker differs from pin")
            publications[pin.corpus_id] = _Publication(
                pin, fields, ReadView.opened_at(root).captured(), registry.pin_observations(pin.corpus_id),
            )

        admitted = {item.corpus_id for item in ctx.world.registry().admissions if isinstance(item.provenance, Fresh)}
        views = {cid: view.captured() for cid, view in ctx.read_views()
                 if cid in live and cid not in publications}
        worlds = {cid: author for cid in views if cid in admitted}
        worlds.update({cid: item.pin.world for cid, item in publications.items()})
        views.update({cid: item.view for cid, item in publications.items()})
        write_corpus = ctx.write_view().corpus_id
        active, _ = reduced_heads(ctx.world, live)
        verified = _local_verifications(config.operations_root, author, write_corpus)
        if _heads(roots) != heads:
            raise Refused(Refusal("config-stale", "held corpus heads changed during catalog capture"))
        return HeldEvidence(author, publications, views, worlds, write_corpus, verified, tuple(active), heads)
    except (RecordError, DecodeError, FacetPayloadRefused, PublicationArrivalRefused, ObserverCarrierInvalid,
            LogEvidenceRefused, OSError, RefError) as error:
        raise _refuse(f"cannot capture held catalog evidence: {error}") from error
