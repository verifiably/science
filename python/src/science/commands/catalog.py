"""Prepare a host catalog and publish it through the sharing ledger."""
from science import publication
from science.catalog import PinIdentity, aggregate, capture_evidence, distinct_rows, followed_catalogs, read_manifest
from science.config import ReadContext
from science.export import ExportOperation, encode_snapshot
from science.refusal import Refusal, Refused
from science.report import Report
from science.side_artifacts import Envelope

__all__ = ["handle"]


def handle(ctx, writer, *, location=None, manifest=None, resume=None) -> Report:
    operation = ExportOperation(ctx.config, writer, "catalog")
    if resume is not None:
        if location is not None or manifest is not None:
            raise Refused(Refusal("invalid-input", "resume accepts only the prepared token"))
        return operation.resume(resume)

    destination = publication.require_remote_location(location)

    def freeze_inputs():
        request = read_manifest(manifest, operation.author)
        facts = capture_evidence(ctx, operation.registry)
        followed = followed_catalogs(operation.registry, operation.store, request.follows)
        return request, facts, followed

    request, facts, followed = operation.freeze(destination, freeze_inputs)
    local = facts.entries()
    entries, screening, reproducibility = aggregate(local, followed, request.screening, facts.summary())
    known = {PinIdentity.of(entry): entry for entry in entries.values()}
    missing = [PinIdentity.of(entry) for entry in local if PinIdentity.of(entry) not in request.statements]
    if missing:
        raise Refused(Refusal("invalid-input", f"missing host statements for established pins {missing}"))
    for pin, statement in request.statements.items():
        if pin not in known:
            raise Refused(Refusal("invalid-input", f"host statement names unknown full pin {pin}"))
        entry = known[pin]
        entry["inclusions"] = distinct_rows([*entry["inclusions"], statement.inclusion])
        claims = [facts.execution(pin.corpus_id, claim) for claim in statement.execution]
        entry["execution"] = distinct_rows([*entry["execution"], *claims])

    for entry in entries.values():
        entry["locations"] = distinct_rows(entry["locations"])
        for dataset in entry["datasets"]:
            dataset["locations"] = distinct_rows(dataset["locations"])
    envelope = Envelope("catalog", operation.author, request.previous, tuple(entries.values()),
                        screening=screening, reproducibility=reproducibility)
    encode_snapshot(envelope)
    operation.check_predecessor(destination, request.previous)

    for statement in sorted(request.statements.values(), key=lambda row: row.pin.corpus_id):
        observations = [
            publication.probe(ctx.config, publication.require_remote_location(url), statement.pin,
                              ctx.config.operations_root)
            for url in statement.locations
        ]
        entry = known[statement.pin]
        entry["locations"] = distinct_rows([*entry["locations"], *observations])

    data = encode_snapshot(envelope)
    basis = facts.basis()

    def unchanged() -> bool:
        current = capture_evidence(ReadContext.open_detached(ctx.config), operation.registry)
        return (current.basis() == basis
                and followed_catalogs(operation.registry, operation.store, request.follows) == followed)

    return operation.prepare(destination, envelope, data, unchanged=unchanged)
