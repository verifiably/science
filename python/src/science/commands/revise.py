"""revise: a whole new revision naming its predecessors."""
from __future__ import annotations

from science.coordination import (content_of, now, parse_query_text, parse_unpinned, refuse_coordination,
                                 require_body, require_shared_write, require_topic_query,
                                 standing_tips)
from science.refusal import Refusal, Refused
from science.report import Report, record_block

# The content fields each kind carries beyond name and body (coordination contract).
_FIELDS = {
    "project": {"query"}, "question": {"query"}, "hypothesis": {"query"}, "topic": {"query"},
    "theme": {"query"}, "task": {"status", "depends"}, "decision": set(),
}
_SHARED = frozenset({"question", "hypothesis", "topic", "theme"})


def _refuse(message: str):
    raise Refused(Refusal("invalid-input", message))


def handle(ctx, writer, *, address, expected_revision=None, name=None, body=None, query=None,
           status=None, depends=None, clear_depends=None, repair=None) -> Report:
    # Canonicalization supplies each bool's declared `false`; the handler
    # default is None because the loader requires it of every optional input.
    parsed = parse_unpinned(address)
    if expected_revision is not None:
        if repair:
            _refuse("expected_revision cannot be combined with repair")
        try:
            parsed.pinned(expected_revision)
        except ValueError as caught:
            _refuse(str(caught))
    if clear_depends and depends is not None:
        _refuse("give `depends` or `clear_depends`, not both")
    if clear_depends:
        depends = []
    given = {field: value for field, value in
             (("name", name), ("body", body), ("query", query), ("status", status), ("depends", depends))
             if value is not None}
    if not given:
        _refuse("revise names no field to change")
    tips = standing_tips(ctx, parsed)
    kind = tips[0].node.kind
    if kind == "inclusion":
        _refuse(f"{address} is an inclusion; include or withdraw it with `include`")
    if kind not in _FIELDS:
        _refuse(f"{address} is a {kind}, which `revise` does not edit")
    _require_write_shape(ctx, kind, parsed)
    lacking = sorted(set(given) - {"name", "body"} - _FIELDS[kind])
    if lacking:
        _refuse(f"a {kind} has no {', '.join(lacking)} field")
    if "query" in given:
        given["query"] = parse_query_text(given["query"])
    if "depends" in given:
        given["depends"] = list(given["depends"])
    if len(tips) > 1 and not repair:
        refuse_coordination(address, "divergent-view", [tip.node.uid for tip in tips])
    if expected_revision is not None and expected_revision != tips[0].node.uid:
        raise Refused(Refusal(
            "invalid-input",
            f"{address} has changed since revision {expected_revision}. Read it again before revising.",
            {"reason": "stale-revision", "expected": expected_revision, "actual": tips[0].node.uid},
        ))
    if repair:
        missing = sorted(({"name", "body"} | _FIELDS[kind]) - set(given))
        if missing:
            _refuse(f"repair takes every field, since no one tip carries over; missing {', '.join(missing)}")
        content = dict(given)
    else:
        content = {**content_of(tips[0].node), **given}
    if kind == "topic":
        require_body(content["body"])
        if "query" in given:
            require_topic_query(ctx, content["query"])
    content.update(author=writer.actor, at=now())
    node = writer.revise_coordination(kind, parsed, predecessors=[tip.node.uid for tip in tips],
                                      content=content)
    return (record_block(node),)


def _require_write_shape(ctx, kind, address) -> None:
    """The write root's pin decides the address family a revision lands in: an owner-free
    view needs a pin that shares its kind, and a project-scoped view one that does not."""
    if kind not in _SHARED:
        return
    if address.local is None:
        require_shared_write(ctx, kind)
    elif kind in ctx.config.profile.coordination_shared_view_kinds:
        _refuse(f"{address} is a project-scoped {kind}; this session's write root pins coordination "
                f"v{ctx.config.coordination}, which revises a {kind} only at its owner-free address; revise "
                "it through a write root on its original contract")
