"""hypothesis: a shared view, owner-free, whatever is selected."""
from __future__ import annotations

from science.coordination import now, parse_query_text, require_shared_write
from science.report import Report, record_block


def handle(ctx, writer, *, name, query, body=None) -> Report:
    ctx.coordination()
    require_shared_write(ctx, "hypothesis")
    content = {"name": name, "body": body or "", "author": writer.actor, "at": now(),
               "query": parse_query_text(query)}
    return (record_block(writer.mint_coordination("hypothesis", content=content)),)
