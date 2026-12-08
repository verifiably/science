"""Export the host's confirmed provider locations."""
from science.export import ExportOperation, encode_snapshot
from science.publication import require_remote_location
from science.refusal import Refusal, Refused
from science.report import Report
from science.side_artifacts import Envelope

__all__ = ["handle"]


def handle(ctx, writer, *, location=None, previous=None, resume=None) -> Report:
    operation = ExportOperation(ctx.config, writer, "providers")
    if resume is not None:
        if location is not None or previous is not None:
            raise Refused(Refusal("invalid-input", "resume accepts only the prepared token"))
        return operation.resume(resume)

    destination = require_remote_location(location)

    def entries():
        return tuple(
            {"world": world, "location": pair.location, "confirmed_at": pair.confirmed_at, "via": pair.via}
            for world, binding in operation.registry.bindings().items()
            for pair in binding.pairs
            if pair.confirmed_at is not None
        )

    frozen = operation.freeze(destination, entries)
    envelope = Envelope("providers", operation.author, previous, frozen)
    data = encode_snapshot(envelope)
    operation.check_predecessor(destination, previous)
    return operation.prepare(destination, envelope, data, unchanged=lambda: entries() == frozen)
