"""List exposure events over every configured live mount."""
from __future__ import annotations

from beliefs.reservation import exposure_events

from science.lookup import located_among
from science.refusal import Refusal, Refused
from science.report import KeyVals, Report
from science.reservation import LiveRecords, event_block, kernel_reads, read_claims, require_reference

__all__ = ["handle"]


def _claimed(ctx, events) -> tuple[tuple, str]:
    """The events the selected project's query claims, and the project at the revision read."""
    ctx.coordination()  # a world without coordination refuses as such, before any selection is asked for
    claims = read_claims(ctx)
    if claims.project is None:
        raise Refused(Refusal(
            "no-current-project",
            "claimed lists a project's events and no project is selected; select one with `project-select`, "
            "or name one with `--project`",
        ))
    return tuple(event for event in events if event.id in claims.own), str(claims.project)


def _addresses(records: LiveRecords, ref: str | None) -> set[str] | None:
    """Expand the filter, leaving unrelated records unread and unheld addresses literal."""
    if ref is None:
        return None
    found = located_among(records.ctx, records.mounts, ref)
    if found is None:
        return {ref}
    # A different mount may also hold a former address. Keep the usual copy-conflict refusal.
    return {
        address for address in (found.address, *found.node.deprecated_ids)
        if address == ref or records.live_address(address) == found.address
    }


def _titles(records: LiveRecords, events) -> dict[str, str | None]:
    """Each subject's title, or None for one no configured corpus holds."""
    titles: dict[str, str | None] = {}
    for ref in sorted({ref for event in events for ref in event.subjects}):
        found = located_among(records.ctx, records.mounts, ref)
        titles[ref] = None if found is None else found.node.title
    return titles


def handle(ctx, *, subject: str | None = None, proposition: str | None = None, claimed: bool | None = None) -> Report:
    require_reference("subject", subject, ("dataset:", "source:"))
    require_reference("proposition", proposition, ("proposition:",))
    with kernel_reads():
        records = LiveRecords.capture(ctx, "exposure-event")
        subjects = _addresses(records, subject)
        propositions = _addresses(records, proposition)
        events = tuple(
            event for event in exposure_events(records)
            if (subjects is None or not subjects.isdisjoint(event.subjects))
            and (propositions is None or not propositions.isdisjoint(event.propositions))
        )
        project = "any"
        if claimed:
            events, project = _claimed(ctx, events)
        titles = _titles(records, events)
    summary = KeyVals("exposure log", (("subject", subject or "any"), ("proposition", proposition or "any"),
                                       ("claimed by", project), ("events", str(len(events)))))
    return (summary, *(event_block(event, titles) for event in events))
