"""topic: a complete synthesis, a shared view whatever is selected."""
from __future__ import annotations

from science.coordination import now, parse_query_text, require_body, require_shared_write, require_topic_query
from science.report import Report, record_block


def handle(ctx, writer, *, name, body, query) -> Report:
    ctx.coordination()
    require_shared_write(ctx, "topic")
    require_body(body)
    parsed = parse_query_text(query)
    require_topic_query(ctx, parsed)
    content = {"name": name, "body": body, "author": writer.actor, "at": now(), "query": parsed}
    return (record_block(writer.mint_coordination("topic", content=content)),)
