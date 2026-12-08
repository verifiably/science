"""Prepare immutable side-artifact evidence and reconcile its publication."""
from __future__ import annotations

from beliefs.errors import SessionLedgerFailed
from beliefs.session import ArtifactEvidence

from science import publication
from science.evidence import EvidenceStore
from science.refusal import Refusal, Refused
from science.report import KeyVals, Report
from science.sharing import SharingRegistry, SharingReplayRefused, replay
from science.side_artifacts import ArtifactInvalid, Envelope, decode, digest, encode
from science.transport_git import GitTransportFault

__all__ = ["ExportOperation", "encode_snapshot"]


def encode_snapshot(envelope: Envelope) -> bytes:
    try:
        return encode(envelope)
    except ArtifactInvalid as error:
        raise Refused(Refusal("invalid-input", str(error))) from error


def _report(location: str, sha256: str, envelope: Envelope) -> Report:
    return (KeyVals("Export receipt", (
        ("kind", envelope.kind), ("digest", sha256), ("predecessor", envelope.predecessor or "none"),
        ("destination", location), ("entry count", str(len(envelope.entries))),
    )),)


class ExportOperation:
    def __init__(self, config, writer, kind: str) -> None:
        if config.sharing_root is None:
            raise Refused(Refusal("invalid-input", "configure sharing_root to export sharing evidence"))
        self.config = config
        self.writer = writer
        self.kind = kind
        self.author = config.world.world_id
        self.registry = SharingRegistry(config.sharing_root)
        self.store = EvidenceStore(config.operations_root)

    def _replay(self) -> None:
        try:
            replay(self.registry, self.config.operations_root, artifacts=True)
        except SharingReplayRefused as error:
            raise Refused(Refusal("read-unavailable", str(error))) from error

    def _admit(self, location: str) -> None:
        self._replay()
        pending = self.registry.unfinished_exports(location)
        if pending:
            tokens = ", ".join(sorted(item.token for item in pending))
            raise Refused(Refusal("outcome-unknown", f"{location}: unfinished export, resume {tokens}",
                                  {"location": location, "tokens": sorted(item.token for item in pending)}))

    def freeze(self, destination, read_inputs):
        with self.registry.locked():
            self._admit(destination.locator)
            return read_inputs()

    def check_predecessor(self, destination, previous: str | None) -> None:
        if previous is None:
            return
        try:
            transport = publication.provider_transport(self.config, destination)
            data = transport.fetch_object(destination, self.kind, previous).data
            if digest(data) != previous:
                raise ArtifactInvalid("object digest differs")
            if decode(data, kind=self.kind).author != self.author:
                raise ArtifactInvalid("author differs from this host")
        except (ArtifactInvalid, GitTransportFault, OSError) as error:
            raise Refused(Refusal("invalid-input", f"{destination.locator}: predecessor {previous}: {error}")) from error

    def prepare(self, destination, envelope: Envelope, data: bytes, *, unchanged) -> Report:
        with self.registry.locked():
            self._admit(destination.locator)
            if not unchanged():
                raise Refused(Refusal("config-stale", "export inputs changed during preparation"))
            try:
                obj = self.store.install(data)
            except (OSError, ValueError) as error:
                raise Refused(Refusal("read-unavailable", f"cannot install export evidence: {error}")) from error
            evidence = ArtifactEvidence(self.kind, obj.sha256, obj.size, destination.locator, envelope.predecessor, None)
            token = f"{self.writer.actor.removeprefix('session:')}:{self.writer.invocation_id}"
            self._record(evidence, transition="prepared", token=token)
            return self._publish(destination, evidence, token, envelope, data)

    def resume(self, token: str) -> Report:
        with self.registry.locked():
            self._replay()
            item = self.registry.export(token)
            if item is None or item.kind != self.kind:
                raise Refused(Refusal("invalid-input", f"{token}: no matching {self.kind} preparation"))
            try:
                data = self.store.read(item.sha256, item.size)
                envelope = decode(data, kind=self.kind)
                if envelope.author != self.author or envelope.predecessor != item.predecessor:
                    raise ArtifactInvalid("prepared author or predecessor differs from retained evidence")
            except (OSError, ValueError) as error:
                raise Refused(Refusal("read-unavailable", f"{token}: cannot read prepared export: {error}")) from error
            if item.completed_at is not None:
                return _report(item.location, item.sha256, envelope)
            destination = publication.require_remote_location(item.location)
            evidence = ArtifactEvidence(item.kind, item.sha256, item.size, item.location, item.predecessor, None)
            return self._publish(destination, evidence, token, envelope, data)

    def _publish(self, destination, evidence: ArtifactEvidence, token: str, envelope: Envelope, data: bytes) -> Report:
        try:
            self._replay()
            transport = publication.provider_transport(self.config, destination)
            transport.publish_object(destination, self.kind, data)
            remote = transport.fetch_object(destination, self.kind, evidence.sha256)
            if remote.data != data:
                raise GitTransportFault("remote read-back differs from the prepared bytes")
            completion = ArtifactEvidence(evidence.kind, evidence.sha256, evidence.size,
                                          evidence.location, evidence.predecessor, token)
            self._record(completion, transition="completed", token=token)
            self._replay()
        except (Refused, GitTransportFault, OSError) as error:
            raise Refused(Refusal("outcome-unknown", f"{destination.locator}: pending export {token}: {error}",
                                  {"token": token, "digest": evidence.sha256})) from error
        return _report(destination.locator, evidence.sha256, envelope)


    def _record(self, evidence: ArtifactEvidence, *, transition: str, token: str) -> None:
        try:
            self.writer.record_artifact(evidence, transition=transition)
        except SessionLedgerFailed as error:
            raise SessionLedgerFailed(
                f"{evidence.location}: {transition} append uncertain for export {token}, digest {evidence.sha256}: {error}"
            ) from error
