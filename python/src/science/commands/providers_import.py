"""Import candidates from a retained provider list."""
from beliefs.session import ArtifactEvidence
from beliefs.session.ledger import require_hex

from science.evidence import EvidenceStore
from science.refusal import Refusal, Refused
from science.report import KeyVals, Report
from science.sharing import SharingRegistry, SharingReplayRefused, follow_receipts, read_followed_artifact, replay

__all__ = ["handle"]


def handle(ctx, writer, *, artifact: str) -> Report:
    try:
        require_hex(artifact, 64, "artifact")
    except ValueError as error:
        raise Refused(Refusal("invalid-input", str(error))) from error
    config = ctx.config
    if config.sharing_root is None:
        raise Refused(Refusal("invalid-input", "configure sharing_root to import provider candidates"))
    registry = SharingRegistry(config.sharing_root)
    operations = config.operations_root
    store = EvidenceStore(operations)

    try:
        with registry.locked():
            receipts = follow_receipts(operations, "providers", artifact)
            if not receipts:
                raise Refused(Refusal("invalid-input", f"no followed provider list with digest {artifact}"))
            receipt, *other_receipts = receipts
            envelope = read_followed_artifact(store, receipt)
            for other in other_receipts:
                if (other.predecessor, other.size) != (receipt.predecessor, receipt.size):
                    raise SharingReplayRefused(f"{other.session}:{other.invocation}", artifact,
                                               "followed receipts disagree")
            replay(registry, operations, artifacts=True)
            known = {(world, pair.location) for world, binding in registry.bindings().items()
                     for pair in binding.pairs}
            writer.record_artifact(
                ArtifactEvidence(receipt.kind, artifact, receipt.size, receipt.location, receipt.predecessor, None),
                transition="imported",
            )
            replay(registry, operations, artifacts=True)
            candidates = {(world, pair.location): pair for world, binding in registry.bindings().items()
                          for pair in binding.pairs}
    except (OSError, SharingReplayRefused) as error:
        raise Refused(Refusal("read-unavailable", f"provider list {artifact}: {error}")) from error

    blocks = [KeyVals("Provider list import", (("digest", artifact), ("entry count", str(len(envelope.entries)))))]
    for row in envelope.entries:
        pair = (row["world"], row["location"])
        blocks.append(KeyVals("Already known" if pair in known else "New candidate", (
            ("world", pair[0]), ("location", pair[1]), ("via", ", ".join(candidates[pair].via)),
        )))
    return tuple(blocks)
