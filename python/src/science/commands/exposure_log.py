"""List exposure events over every configured live mount."""
from __future__ import annotations

from beliefs.reservation import exposure_events

from science.lookup import world_record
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


def _titles(ctx, events) -> dict[str, str | None]:
    """Each subject's title, or None for one no configured corpus holds."""
    titles: dict[str, str | None] = {}
    for ref in sorted({ref for event in events for ref in event.subjects}):
        found = world_record(ctx, ref)
        titles[ref] = None if found is None else found.node.title
    return titles


def handle(ctx, *, subject: str | None = None, proposition: str | None = None, claimed: bool | None = None) -> Report:
    require_reference("subject", subject, ("dataset:", "source:"))
    require_reference("proposition", proposition, ("proposition:",))
    with kernel_reads():
        events = exposure_events(LiveRecords.capture(ctx, "exposure-event"), subject=subject, proposition=proposition)
        project = "any"
        if claimed:
            events, project = _claimed(ctx, events)
        titles = _titles(ctx, events)
    summary = KeyVals("exposure log", (("subject", subject or "any"), ("proposition", proposition or "any"),
                                       ("claimed by", project), ("events", str(len(events)))))
    return (summary, *(event_block(event, titles) for event in events))
