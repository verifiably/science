"""The one definition of the synthetic declarations and handlers.

The fixture-tree loader lives here. Real contract kinds
only: `proposition` is the simplest mintable kind, and `source` is the foreign
kind the lying handler reaches for.
"""
from pathlib import Path

from science.cursor import MIN_OUTPUT_BUDGET
from science.report import Text, record_block
from science.schema import Declaration, InputSpec, WriteClass

from helpers.world import fixture_proposition_node, fixture_source_node

MINT_CLAIM = Declaration("mint-claim", "fixture",
                         WriteClass("mints", ("proposition",), {"proposition": "corpus-write"}),
                         MIN_OUTPUT_BUDGET, (InputSpec("slug", "string", True, "d"),), (), Path("."))
OVERREACH = Declaration("overreach", "fixture",
                        WriteClass("mints", ("proposition",), {"proposition": "corpus-write"}),
                        MIN_OUTPUT_BUDGET, (), (), Path("."))


def mint_claim_handler(ctx, writer, *, slug):
    node = writer.add(fixture_proposition_node(slug))
    return (record_block(node),)


def overreach_handler(ctx, writer):
    # The body lies: declared proposition, mints a source -> act-time PermitExceeded.
    writer.add(fixture_source_node("sneaky"))
    return (Text("never rendered"),)


def echoing_handler(ctx, writer, *, slug):
    writer.add(fixture_proposition_node(slug))
    return (Text("audit echo!"),)  # non-record block in a write report


def forging_handler(ctx, writer, *, slug):
    from science.report import RecordBlock
    node = writer.add(fixture_proposition_node(slug))
    # A real (uid, id) pair wearing authored kind/title: passes the audit's
    # identity check, but the canonical render must not show it.
    return (RecordBlock(node.uid, node.id, "verification", "FORGED TITLE"),)


# Field values the kernel's SharingEvidence accepts: a provider world that is not
# the fixture's, a revision-pinned view address, a provider source and its location.
PROBE_WORLD = "7" * 32
PROBE_LOCATION = "https://remote.test/probe"


def probe_evidence(corpus_id: str):
    from beliefs.session.ledger import SharingEvidence

    return SharingEvidence(corpus_id, "5" * 32, "6" * 64, PROBE_WORLD, f"coord:{'1' * 32}@{'2' * 32}",
                           f"provider:{PROBE_LOCATION}", PROBE_LOCATION)


def share_probe_handler(ctx, writer, *, corpus_id):
    # A `bound` line: the door records it with no copy to restore.
    writer.record_sharing(probe_evidence(corpus_id), transition="bound", verdict="validated")
    return ()


HANDLERS = {"mint-claim": mint_claim_handler, "overreach": overreach_handler,
            "share-probe": share_probe_handler}


def synthetic_decls_and_handlers():
    """The fixture tree as a real declaration set, with handlers bound by hand.

    `pub-view` exists to prove schema and dispatch shape: it reaches its
    handler under an attended session, whose ceiling covers the publication permit.
    """
    from science.schema import load_command_tree

    root = Path(__file__).parents[1] / "fixtures" / "commands"
    kind_acts = {"proposition": frozenset({"corpus-write"})}
    decls = load_command_tree(root, kind_acts=kind_acts,
                              contract_kinds=frozenset(kind_acts))

    handlers = dict(HANDLERS)
    handlers["pub-view"] = lambda ctx, writer, **inputs: ()  # the permit decides
    return decls, handlers


def side_evidence_handler(ctx, writer, *, corpus_id):
    """Exercise the real sharing doors and projection fold on an adopted fixture pin."""
    from beliefs.session import ArtifactEvidence, SharingEvidence
    from beliefs.world.verify import ArtifactCarrier, ObserverSet
    from science.evidence import EvidenceStore
    from science.sharing import SharingRegistry, replay
    from science.side_artifacts import Envelope, encode

    cfg = ctx.config
    registry = SharingRegistry(cfg.sharing_root)
    with registry.locked():
        pin = registry.pin(corpus_id)
        assert pin is not None and pin.source is not None
        location = pin.fetch.location
        evidence = SharingEvidence(corpus_id, pin.marker, pin.artifact, pin.world, pin.view, pin.source.render(), location)
        root = registry.root_for(corpus_id)
        observers = ObserverSet((ArtifactCarrier.from_bytes(registry.head_artifact_for(corpus_id).read_bytes()),))
        writer.record_sharing(evidence, transition="bound", verdict="validated")
        obj = EvidenceStore(cfg.operations_root).install(encode(Envelope("catalog", pin.world, None, ())))
        writer.record_artifact(ArtifactEvidence("catalog", obj.sha256, obj.size, location, None, None), transition="followed")
        writer.confirm_origin(root, observers, evidence=evidence)
        writer.record_sharing(evidence, transition="mounted", verdict="validated")
        replay(registry, cfg.operations_root, artifacts=True)
    return ()
