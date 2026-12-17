"""project-claim: add missing explicit addresses at one standing project revision."""
from beliefs.view_query import VIEW_QUERY_VERSION, parse_view_query, stored_query

from science.coordination import now, parse_address, refuse_coordination
from science.lookup import session_record
from science.project_claims import claimed_addresses
from science.refusal import Refusal, Refused
from science.report import Report, record_block
from science.reservation import kernel_reads

__all__ = ["handle"]


def _clause(addresses: list[str]) -> dict:
    return {"all": [{"addresses": addresses}]}


def _require_live(ctx, addresses: list[str]) -> None:
    unresolved, live = [], {}
    for address in addresses:
        record = session_record(ctx, address)
        if record is None:
            unresolved.append(address)
        elif record.address != address:
            live[address] = record.address
    if unresolved or live:
        data = {}
        if unresolved:
            data["unresolved"] = unresolved
        if live:
            data["live"] = live
        raise Refused(Refusal("invalid-input", "New claims must name exact live world records", data))


def _project_tip(ctx, project, expected_revision):
    tips = ctx.coordination().tips(project)
    if not tips or any(tip.node.kind != "project" for tip in tips):
        raise Refused(Refusal("unknown-project", f"{project} names no standing project"))
    if len(tips) > 1:
        refuse_coordination(project, "divergent-view", [tip.node.uid for tip in tips],
                            remedy="stop and reconcile the project before claiming records")
    node = tips[0].node
    if expected_revision is not None and expected_revision != node.uid:
        raise Refused(Refusal(
            "invalid-input", f"{project} has changed since revision {expected_revision}. Read it again before claiming.",
            {"reason": "stale-revision", "expected": expected_revision, "actual": node.uid},
        ))
    return node


def handle(ctx, writer, *, target, address, expected_revision=None) -> Report:
    project = parse_address(target, subordinate=False)
    requested = set(address)
    try:
        if expected_revision is not None:
            project.pinned(expected_revision)
        parse_view_query({"version": VIEW_QUERY_VERSION, "clauses": [_clause(sorted(requested))]})
    except ValueError as error:
        raise Refused(Refusal("invalid-input", str(error))) from error

    with kernel_reads():
        node = _project_tip(ctx, project, expected_revision)
        query = stored_query(node)
        missing = sorted(requested - claimed_addresses(query))
        if not missing:
            return ()
        _require_live(ctx, missing)

    updated = query.projection()
    updated["clauses"].append(_clause(missing))
    content = dict(name=node.title, body=node.body, query=updated, author=writer.actor, at=now())
    revised = writer.revise_coordination("project", project, predecessors=[node.uid], content=content)
    return (record_block(revised),)
