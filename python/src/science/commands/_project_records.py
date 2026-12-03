"""Standing project-owned records and their report rows."""
from __future__ import annotations

from beliefs import stored

from science.coordination import selected_project, tip_nodes
from science.refusal import Refusal, Refused
from science.report import KeyVals, Report, Text

__all__ = [
    "entries", "list_section", "owned_listing", "record_label", "record_title",
    "require_project", "task_label", "task_status",
]


def require_project(ctx):
    # Check coordination first so a disabled configuration gets its own refusal.
    resolver = ctx.coordination()
    project = selected_project(ctx)
    if project is None:
        raise Refused(Refusal(
            "no-current-project",
            "no project is selected; select one with `project-select`, or name one with `--project`",
        ))
    return resolver, project


def entries(resolver, kind: str, project) -> list:
    """(sort name, address, tips) for every address of this kind, by name then address."""
    found = []
    for address, resolved in resolver.standing(kind, project=project).items():
        tips = tip_nodes(resolver, resolved)
        found.append((min((tip.title for tip in tips), default=""), str(address), tips))
    return sorted(found, key=lambda entry: entry[:2])


def task_status(node) -> str:
    return node.facets[stored.COORDINATION_FACET]["status"]


def task_label(node) -> str:
    return f"{task_status(node)}: {node.title}"


def record_title(node) -> str:
    return node.title


def record_label(tips, describe, *, describe_tip=record_title) -> str:
    if not tips:
        return "no standing revision"
    if len(tips) > 1:
        return "divergent: " + "; ".join(f"{describe_tip(tip)} @{tip.uid}" for tip in tips)
    return describe(tips[0])


def list_section(title, records, describe, *, describe_tip=record_title) -> tuple[KeyVals | Text, ...]:
    if not records:
        return (Text(f"{title}: none"),)
    rows = tuple(
        (address, record_label(tips, describe, describe_tip=describe_tip))
        for _, address, tips in records
    )
    return (KeyVals(title, rows, named=True),)


def owned_listing(ctx, kind: str, title: str, describe=record_title) -> Report:
    resolver, _ = require_project(ctx)
    return list_section(title, entries(resolver, kind, ctx.selection), describe, describe_tip=describe)
