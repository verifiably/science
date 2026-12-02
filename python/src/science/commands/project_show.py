"""project-show: one project, the shared views it shows, and its own records."""
from __future__ import annotations

import json

from beliefs import stored
from beliefs.view_query import stored_query

from science.coordination import selected_project, tip_nodes
from science.placement import CAPTURE_KINDS, forward
from science.refusal import Refusal, Refused
from science.report import Heading, KeyVals, Report, Text

# Read by address under the project: an effort's own records.
_OWN = (("decision", "decisions"), ("note", "notes"))
# Placed by the rule over one capture (§6.1): the shared views the project shows.
_SHOWN = (("question", "questions"), ("hypothesis", "hypotheses"), ("topic", "topics"), ("theme", "themes"))


def _entries(resolver, kind: str, project) -> list:
    """(sort name, address, tips) for every address of `kind` under `project`,
    by name then address."""
    found = []
    for address, resolved in resolver.standing(kind, project=project).items():
        tips = tip_nodes(resolver, resolved)
        found.append((min((tip.title for tip in tips), default=""), str(address), tips))
    return sorted(found, key=lambda entry: entry[:2])


def _status(node) -> str:
    return node.facets[stored.COORDINATION_FACET]["status"]


def _label(tips, describe) -> str:
    if not tips:
        return "no standing revision"
    if len(tips) > 1:  # listed once, never dropped
        return "divergent: " + "; ".join(f"{tip.title} @{tip.uid}" for tip in tips)
    return describe(tips[0])


def _named(node) -> str:
    return node.title


def _task(node) -> str:
    return f"{_status(node)}: {node.title}"


def _shown(ctx):
    """The project's captured revision and its view sections, or None and the reason the
    capture or the project's own query was refused: then only the view sections are
    unevaluated, and the project's own records still print."""
    from science.commands.views import forward_sections, label

    try:
        capture = ctx.coordination_capture(CAPTURE_KINDS)
        listing = forward(capture, ctx.selection, tuple(kind for kind, _ in _SHOWN))
    except Refused as caught:
        if caught.refusal.code == "kernel-refused" and caught.refusal.data.get("reason") == "divergent-view":
            raise
        return None, [KeyVals("views", (("unevaluated", caught.refusal.message),))]
    sections = forward_sections(listing)
    by_kind = []
    for kind, title in _SHOWN:
        rows = tuple((str(row.address), label(row.tips)) for row in listing.rows
                     if row.kind == kind and row.pair is not None and row.pair.shows == "yes")
        undetermined = sum(1 for row in listing.rows if row.kind == kind and row.pair is not None
                           and (row.side.refusals or row.pair.shows == "undetermined"))
        if rows:
            by_kind.append(KeyVals(title, tuple(sorted(rows, key=lambda row: (row[1], row[0])))))
        elif undetermined:  # whether these show is not known, so `none` would overstate
            by_kind.append(Text(f"{title}: none shown; {undetermined} undetermined, listed below"))
        else:
            by_kind.append(Text(f"{title}: none"))
    others = [section for section in sections if section.title != "shown"]
    return listing.project, by_kind + others


def handle(ctx) -> Report:
    # First, before the selection is looked at: with `coordination = false`
    # nothing can be selected, and the refusal that says so must not be
    # pre-empted by `no-current-project`.
    resolver = ctx.coordination()
    project = selected_project(ctx)
    if project is None:
        raise Refused(Refusal(
            "no-current-project",
            "no project is selected; select one with `project-select`, or name one with `--project`",
        ))
    captured, view_sections = _shown(ctx)
    uid, name = captured if captured is not None else (project.uid, project.title)
    node = project if captured is None or uid == project.uid else resolver.revision(uid)
    query = json.dumps(stored_query(node).projection(), sort_keys=True, separators=(",", ":"))
    blocks: list = [
        Heading(f"Project: {name}"),
        KeyVals("project", (("address", str(ctx.selection)), ("revision", uid),
                            ("name", name), ("query", query))),
    ]
    open_tasks, closed_tasks = [], []
    for entry in _entries(resolver, "task", ctx.selection):
        tips = entry[2]
        # A task with no one tip has no one status, and wants attention: open.
        closed = len(tips) == 1 and _status(tips[0]) != "open"
        (closed_tasks if closed else open_tasks).append(entry)
    blocks += _section("open tasks", open_tasks, _task)
    blocks += view_sections
    for kind, title in _OWN:
        blocks += _section(title, _entries(resolver, kind, ctx.selection), _named)
    blocks += _section("closed tasks", closed_tasks, _task)
    return tuple(blocks)


def _section(title, entries, describe) -> list:
    """The section's rows, or a line saying it has none: an empty section is stated, never omitted."""
    if not entries:
        return [Text(f"{title}: none")]
    return [KeyVals(title, tuple((address, _label(tips, describe)) for _, address, tips in entries))]
