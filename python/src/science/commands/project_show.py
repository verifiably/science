"""project-show: one project, the shared views it shows, and its own records."""
from __future__ import annotations

import json
from collections import Counter
from datetime import datetime, timezone

from beliefs import stored
from beliefs.view_query import Addresses, Closure, Kinds, ReferencesTerm, ViewQuery, stored_query

from science.coordination import selected_project, tip_nodes
from science.placement import CAPTURE_KINDS, forward
from science.refusal import Refusal, Refused
from science.report import Heading, KeyVals, Report, Text

__all__ = ["handle", "query_summary"]

# Read by address under the project: an effort's own records.
_OWN = (("decision", "decisions"), ("note", "notes"))
# Placed by the rule over one capture (§6.1): the shared views the project shows.
_SHOWN = (("question", "questions"), ("hypothesis", "hypotheses"), ("topic", "topics"), ("theme", "themes"))
_RECENT = 5
"""How many record changes the overview lists, newest first (this design's choice)."""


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


def _at(node) -> datetime:
    """When the revision was recorded. The kernel admits any offset and fractions of a
    second, so the instant is parsed, never compared or cut as text."""
    return datetime.fromisoformat(node.facets[stored.COORDINATION_FACET]["at"]).astimezone(timezone.utc)


def _when(at: datetime) -> str:
    """A UTC instant to the minute, `2026-12-02 21:14`."""
    return at.strftime("%Y-%m-%d %H:%M")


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


def query_summary(query: ViewQuery) -> str:
    """One line for a stored query: each clause's predicates, with addresses counted by
    kind in place of the list. A record is selected by any one clause and must meet every
    predicate of that clause, so several clauses are introduced as alternatives."""
    if not query.clauses:
        return "selects nothing"
    clauses = []
    for clause in query.clauses:
        terms = []
        for predicate in clause.predicates:
            match predicate:
                case Addresses(values):
                    counts = Counter(value.split(":", 1)[0] for value in values)
                    terms.append(", ".join(f"{count} {kind} address{'' if count == 1 else 'es'}"
                                           for kind, count in sorted(counts.items())))
                case Kinds(values):
                    terms.append("kinds " + ", ".join(values))
                case ReferencesTerm(value):
                    terms.append(f"references {value}")
                case Closure(anchor, predicates, direction):
                    terms.append(f"closure {direction} from {anchor} over {', '.join(predicates)}")
                case _:
                    raise TypeError(f"not a query predicate: {predicate!r}")
        clauses.append(" and ".join(terms))
    return clauses[0] if len(clauses) == 1 else "any of: " + "; ".join(clauses)


def _shown(ctx):
    """The project's captured revision, its shared views and the sections that want
    attention. Each view entry is (kind, title, rows, undetermined), a row being an
    address and its (uid, name) tips. When the capture or the project's own query is
    refused the revision and views are None and the one section says why: then only the
    views are unevaluated, and the project's own records still print."""
    from science.commands.views import forward_sections, label

    try:
        capture = ctx.coordination_capture(CAPTURE_KINDS)
        listing = forward(capture, ctx.selection, tuple(kind for kind, _ in _SHOWN))
    except Refused as caught:
        if caught.refusal.code == "kernel-refused" and caught.refusal.data.get("reason") == "divergent-view":
            raise
        return None, None, [KeyVals("views", (("unevaluated", caught.refusal.message),))]
    views = []
    for kind, title in _SHOWN:
        rows = sorted(((str(row.address), row.tips) for row in listing.rows
                       if row.kind == kind and row.pair is not None and row.pair.shows == "yes"),
                      key=lambda row: (label(row[1]), row[0]))
        undetermined = sum(1 for row in listing.rows if row.kind == kind and row.pair is not None
                           and (row.side.refusals or row.pair.shows == "undetermined"))
        views.append((kind, title, tuple(rows), undetermined))
    others = [section for section in forward_sections(listing) if section.title != "shown"]
    return listing.project, views, others


def _view_blocks(views, *, merge_empty: bool) -> list:
    """One block per shared kind. With `merge_empty` the kinds that show nothing share one line."""
    from science.commands.views import label

    blocks, empty = [], []
    for _, title, rows, undetermined in views:
        if rows:
            blocks.append(KeyVals(title, tuple((address, label(tips)) for address, tips in rows), named=True))
        elif undetermined:  # whether these show is not known, so `none` would overstate
            blocks.append(Text(f"{title}: none shown; {undetermined} undetermined, listed below"))
        elif merge_empty:
            empty.append(title)
        else:
            blocks.append(Text(f"{title}: none"))
    return blocks + ([Text(f"{', '.join(empty)}: none")] if empty else [])


def handle(ctx, *, full: bool | None = None) -> Report:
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
    captured, views, attention = _shown(ctx)
    uid, name = captured if captured is not None else (project.uid, project.title)
    node = project if captured is None or uid == project.uid else resolver.revision(uid)
    open_tasks, closed_tasks = [], []
    for entry in _entries(resolver, "task", ctx.selection):
        tips = entry[2]
        # A task with no one tip has no one status, and wants attention: open.
        closed = len(tips) == 1 and _status(tips[0]) != "open"
        (closed_tasks if closed else open_tasks).append(entry)
    own = [(kind, title, _entries(resolver, kind, ctx.selection)) for kind, title in _OWN]
    if full is False:
        return _overview(ctx, resolver, node, name, views, attention, open_tasks, closed_tasks, own)
    query = json.dumps(stored_query(node).projection(), sort_keys=True, separators=(",", ":"))
    blocks: list = [
        Heading(f"Project: {name}"),
        KeyVals("project", (("address", str(ctx.selection)), ("revision", uid),
                            ("name", name), ("query", query))),
    ]
    blocks += _section("open tasks", open_tasks, _task)
    blocks += attention if views is None else _view_blocks(views, merge_empty=False) + attention
    for _, title, entries in own:
        blocks += _section(title, entries, _named)
    blocks += _section("closed tasks", closed_tasks, _task)
    return tuple(blocks)


def _overview(ctx, resolver, node, name, views, attention, open_tasks, closed_tasks, own) -> Report:
    """The project at a glance: what it is, what is open, what it shows and what changed
    last. The query is summarised and the secondary records are counted, not listed."""
    from science.commands.views import label

    blocks: list = [Heading(f"Project: {name}")]
    if node.body:
        blocks.append(Text(node.body))
    blocks.append(KeyVals("project", (("address", str(ctx.selection)), ("revised", _when(_at(node))),
                                      ("query", query_summary(stored_query(node))))))
    standing = [entry for entry in open_tasks if entry[2]]
    lost = [entry for entry in open_tasks if not entry[2]]
    if standing or not lost:
        blocks += _section("open tasks", standing, _named)
    if lost:  # nothing names such a task but its address, so its row is not a named one
        blocks.append(KeyVals("tasks wanting attention", tuple((address, _label(tips, _named))
                                                               for _, address, tips in lost)))
    blocks += attention if views is None else _view_blocks(views, merge_empty=True) + attention
    changes = [(max(map(_at, tips)), address, f"{kind} — {_label(tips, describe)}")
               for kind, entries, describe in (("task", open_tasks + closed_tasks, _task),
                                               *((kind, entries, _named) for kind, _, entries in own))
               for _, address, tips in entries if tips]
    for kind, _, rows, _ in views or ():
        for address, tips in rows:
            name = label(tips) if len(tips) > 1 else tips[0][1]  # a divergent view lists every tip
            changes.append((max(_at(resolver.revision(uid)) for uid, _ in tips), address, f"{kind} — {name}"))
    changes.sort(key=lambda change: change[1])
    changes.sort(key=lambda change: change[0], reverse=True)
    # The shared views could not be read: what is listed, or its absence, covers less than the project.
    if changes:
        blocks.append(KeyVals("recent" if views is not None else "recent, own records only",
                              tuple((address, f"{_when(at)} {text}") for at, address, text in changes[:_RECENT]),
                              named=True))
    elif views is None:
        blocks.append(Text("recent: none among the project's own records; views unevaluated"))
    else:
        blocks.append(Text("recent: none"))
    blocks.append(KeyVals("more", (*((title, str(len(entries))) for _, title, entries in own),
                                   ("closed tasks", str(len(closed_tasks))))))
    blocks.append(Text("Set `full` (`--full`) to list every record with its address."))
    return tuple(blocks)


def _section(title, entries, describe) -> list:
    """The section's rows, or a line saying it has none: an empty section is stated, never omitted."""
    if not entries:
        return [Text(f"{title}: none")]
    return [KeyVals(title, tuple((address, _label(tips, describe)) for _, address, tips in entries), named=True)]
