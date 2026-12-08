"""Verify and retain an explicitly named catalog or provider list."""
from beliefs.session import ArtifactEvidence
from beliefs.session.ledger import require_hex

from science import publication
from science.evidence import EvidenceCorrupt, EvidenceStore
from science.refusal import Refusal, Refused
from science.report import KeyVals, Report
from science.sharing import SharingRegistry, SharingReplayRefused, follow_receipts, read_followed_artifact, replay
from science.side_artifacts import ArtifactInvalid, decode, digest
from science.transport_git import GitTransportFault

__all__ = ["handle"]


def handle(ctx, writer, *, location: str, kind: str, artifact: str) -> Report:
    destination = publication.require_remote_location(location)
    try:
        require_hex(artifact, 64, "artifact")
    except ValueError as error:
        raise Refused(Refusal("invalid-input", str(error))) from error
    if kind not in ("catalog", "providers"):
        raise Refused(Refusal("invalid-input", "follow kind must be catalog or providers"))
    config = ctx.config
    if config.sharing_root is None:
        raise Refused(Refusal("invalid-input", "configure sharing_root to follow sharing evidence"))
    registry = SharingRegistry(config.sharing_root)
    operations = config.operations_root
    store = EvidenceStore(operations)

    try:
        with registry.locked():
            existing = next((receipt for receipt in follow_receipts(operations, kind, artifact)
                             if receipt.location == destination.locator), None)
            if existing is not None:
                envelope = read_followed_artifact(store, existing)
            else:
                transport = publication.provider_transport(config, destination)
                data = transport.fetch_object(destination, kind, artifact).data
                envelope = decode(data, kind=kind)
                if digest(data) != artifact:
                    raise ArtifactInvalid("object digest differs from the requested digest")
                replay(registry, operations, artifacts=True)
                obj = store.install(data)
                writer.record_artifact(
                    ArtifactEvidence(kind, obj.sha256, obj.size, destination.locator, envelope.predecessor, None),
                    transition="followed",
                )
            replay(registry, operations, artifacts=True)
    except ArtifactInvalid as error:
        raise Refused(Refusal("invalid-input", f"{destination.locator}: {artifact}: {error}")) from error
    except (EvidenceCorrupt, GitTransportFault, OSError, SharingReplayRefused) as error:
        raise Refused(Refusal("read-unavailable", f"{destination.locator}: {artifact}: {error}")) from error

    return (KeyVals("Follow receipt", (
        ("kind", kind), ("digest", artifact), ("location", destination.locator),
        ("publisher claim", envelope.author), ("predecessor", envelope.predecessor or "none"),
        ("entry count", str(len(envelope.entries))),
    )),)
