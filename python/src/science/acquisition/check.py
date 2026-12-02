"""Replay a governed acquisition from its digest-bound log and store objects."""
from collections import defaultdict
from dataclasses import asdict
import hashlib
import os
from pathlib import Path
import tempfile

from beliefs import stored
from beliefs.errors import MalformedRecord
from beliefs.holdings.acquisition_log import log_summary, log_tree, parse_acquisition_log
from beliefs.holdings.records import StoreTreeLocator
from beliefs.holdings.seal import LOG_NAME
from beliefs.identity import v1
from beliefs.tree import object_path, tree_file_bytes
from science.acquisition.plan import MemberNames, parse_plan, parse_request
from science.acquisition.staging import copy_regular, read_regular
from science.acquisition.traversal import batches
from science.acquisition.worker import worker_for
from science.config import configured_stores
from science.refusal import Refusal, Refused

__all__ = ["check_report"]


def _require(ok, message):
    if not ok:
        raise Refused(Refusal("invalid-input", message))


def _match(rows, requests, names, context, identity):
    if len(rows) == len(requests):
        for row, req in zip(rows, requests):
            if (row.url != req.url.url or row.expected != req.expected
                    or row.result == "fetched" and row.member != req.name):
                break
            names.add(req.name)
        else:
            return
    if identity:
        raise Refused(Refusal("traversal-drift", f"{context}: children differ at recorded and observed {identity}"))
    _require(False, f"{context}: recorded requests differ")


def _check_graph(log, root):
    children = defaultdict(list)
    for row in log.lines:
        children[row.parent].append(row)
    count = len(log.lines)
    names = MemberNames()
    if log.header.plan is None:
        plan = {}
    else:
        parsed = parse_plan(v1.encode(log.header.plan), max_requests=count)
        plan = parsed.source
        _require(all(row.seq == seq for seq, row in enumerate(children[None], 1)), "seeds must precede children")
        _match(children[None], parsed.seeds, names, "seeds", plan.get("traversal_identity"))
        _require(all(r.parent is None for r in log.lines) or "traversal" in plan, "children in a static plan")
    held = (r for r in log.lines if r.result == "fetched")
    with worker_for(plan, count) as worker, open(os.devnull, "wb") as discard:
        for batch in batches(held):
            with tempfile.TemporaryDirectory() as scratch:
                items = []
                for row in batch:
                    path = Path(scratch) / str(row.seq)
                    source = root / object_path(row.digest)
                    if worker:
                        with path.open("xb") as target:
                            digest = copy_regular(source, target, max_bytes=row.size)
                            size = target.tell()
                    else:
                        digest = copy_regular(source, discard, max_bytes=row.size)
                        size = source.stat().st_size
                    _require(size == row.size and digest == row.digest, f"member {row.member} failed verification")
                    if log.header.origin == "fetched" and row.expected is not None:
                        _require(digest == row.expected, f"member {row.member} differs from its expected digest")
                    if worker:
                        request = {"url": row.url, "member": row.member}
                        if row.expected is not None:
                            request["expected"] = row.expected
                        items.append(dict(seq=row.seq, request=request, path=str(path)))
                if worker:
                    for row, result in zip(batch, worker.expand(items), strict=True):
                        requested = [parse_request(r, "member") for r in result]
                        _match(children[row.seq], requested, names, f"response {row.seq} ({row.digest})", plan["traversal_identity"])
    return "held-responses" if "traversal" in plan else "recorded-seeds" if plan else "unavailable-import"


def check_report(ctx, report):
    try:
        matches = [view.get(report) for _, view in ctx.read_views() if view.holds(report)]
        _require(matches and matches[0].kind == "act-report", f"missing acquisition report {report}")
        entries = [e for e in stored.act_report_facet(matches[0])["entries"] if e["kind"] == "acquisition-set"]
        _require(len(entries) == 1, "expected one acquisition-set outcome")
        entry, = entries
        schema, store, tree = entry["subject"].split(":")
        locator = StoreTreeLocator(store, tree)
        summary = entry["outcome"]
        _require(schema == "store-tree" and locator.digest() == summary["tree"], "report tree binding differs")
        stores = configured_stores(ctx.config)
        _require(store in stores, f"store {store} is unavailable")
        root = stores[store]
        hex_digest = summary["log"].removeprefix("sha256:")
        _require(len(hex_digest) == 64 and all(c in "0123456789abcdef" for c in hex_digest), "invalid log digest")
        log_path = root / hex_digest / LOG_NAME
        raw = read_regular(log_path, max_bytes=log_path.stat(follow_symlinks=False).st_size)
        _require(hashlib.sha256(raw).hexdigest() == hex_digest, "acquisition log digest differs")
        log = parse_acquisition_log(raw)
        expected = asdict(log_summary(log))
        _require(all(summary[k] == v for k, v in expected.items()), "report summary differs from held log")
        tree_bytes = tree_file_bytes(log_tree(log))
        _require(read_regular(root / object_path(summary["tree"]), max_bytes=len(tree_bytes)) == tree_bytes,
                 "held tree differs from the log")
        method = _check_graph(log, root)
        return {"report": report, "checked": method, **expected}
    except (ValueError, KeyError, OSError, MalformedRecord) as exc:
        raise Refused(Refusal("invalid-input", f"Invalid acquisition evidence: {exc}")) from exc
