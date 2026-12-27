"""Sessionless local operations for starting, resuming and inspecting a set."""

import json
import os
import shlex
import sys
from collections import Counter
from dataclasses import fields, replace
from datetime import UTC, datetime
from pathlib import Path

from science.acquisition.bounds import AcquisitionBounds
from science.acquisition.export import export_set
from science.acquisition.file_rows import file_rows
from science.acquisition.imported import import_status
from science.acquisition.journal import Journal, locked_directory, prepare_root, set_directory, validate_root
from science.acquisition.plan import parse_plan
from science.acquisition.retrieve import retrieve_set, verified_members
from science.acquisition.traversal import Reconciliation
from science.acquisition.worker import worker_for
from science.config import load_config, resolve_config_path
from science.refusal import Refusal, Refused

__all__ = ["add_local_parsers", "operate"]


def add_local_parsers(subparsers):
    summaries = {"start": "Retrieve an acquisition plan into a new resumable set",
                 "resume": "Continue retrieval from a set journal",
                 "status": "Show request states and accepted dataset references"}
    summaries["check"] = "Check an accepted acquisition against its held evidence"
    summaries["export"] = "Copy a set's verified files to a new local directory"
    for verb, summary in summaries.items():
        parser = subparsers.add_parser(verb, help=summary)
        parser.set_defaults(command="acquire-" + verb)
        parser.add_argument("--config", type=Path)
        if verb == "start":
            parser.add_argument("--plan", required=True, type=Path)
            for field in fields(AcquisitionBounds):
                parser.add_argument("--" + field.name.replace("_", "-"), type=int)
        elif verb == "check":
            parser.add_argument("--report", required=True)
        else:
            parser.add_argument("--set", required=True)
        if verb == "status":
            parser.add_argument("--files", action="store_true", help="List every file with its state and last failure.")
        elif verb == "export":
            parser.add_argument("--to", required=True, type=Path, help="New external directory with an existing parent.")
            parser.add_argument("--allow-missing", action="store_true",
                                help="Export the fetched files of an incomplete set and list the rest.")


def _waiting(journal):
    """The hosts that asked for a wait which has not passed, and when it does."""
    now = datetime.now(UTC)
    return {host: until for host, until in journal.waits.items() if until > now}


def _print_rest(journal, config):
    """Say on stderr what a run left behind and how to fetch it. Silent when nothing is left."""
    counts = Counter(request.state for request in journal.requests)
    unexpanded = "traversal" in journal.plan.source and sum(
        request.state == "fetched" and not request.expanded for request in journal.requests)
    if counts["fetched"] == len(journal.requests) and not unexpanded:
        return
    resume = ["science", "acquire", "resume", *(["--config", str(config)] if config else []), "--set", journal.path.name]
    told = [f"{counts['fetched']} fetched, {counts['failed']} failed, {counts['pending']} pending"]
    if unexpanded:
        told.append(f"{unexpanded} responses still to expand")
    told += [f"{host} asked us to wait until {until.isoformat(timespec='seconds')}"
             for host, until in sorted(_waiting(journal).items())]
    try:
        print(f"{'; '.join(told)}. Continue with: {shlex.join(resume)}", file=sys.stderr, flush=True)
    except OSError:
        # Nobody is left to read it, as when the terminal closed. Without this, writing it
        # again at exit would replace the run's exit code.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stderr.fileno())


def _status(ops, token, *, files=False):
    path = set_directory(ops, token)
    if (path / "import.json").is_file():
        if files:
            raise Refused(Refusal("invalid-input", "an imported set has no request rows for --files"))
        meta, receipt = import_status(path)
        return {**{key: meta[key] for key in ("fetched", "failed", "abandoned", "bytes")},
                "set": token, "active": 0, "pending": 0, **(receipt or {})}
    j = Journal.open(ops, token)
    detail = {}
    if "traversal" in j.plan.source and not (j.partial or j.binding or j.receipt):
        try:
            with locked_directory(path, "set-busy"):
                j = Journal.open(ops, token)
                if not (j.receipt or j.binding or j.partial):
                    if any(r.state == "fetched" and not r.expanded for r in j.requests):
                        with worker_for(j.plan.source, j.bounds.max_requests) as worker:
                            pending = Reconciliation(j, worker).replay(verified_members(j))
                        detail["expansion"] = {"state": "recoverable", "parents": len(pending)}
        except Refused as exc:
            code = exc.refusal.code
            info = dict(exc.refusal.data)
            if seq := info.get("seq"):
                parent = j.requests[seq - 1]
                info.update(member=parent.seed.name, digest=parent.digest)
            detail["expansion"] = {"state": "active" if code == "set-busy" else code,
                                   "identity": j.plan.source["traversal_identity"], "detail": exc.refusal.message, **info}
    counts = Counter(dict.fromkeys(("active", "pending", "failed", "fetched", "abandoned"), 0))
    for seq, request in enumerate(j.requests, 1):
        state = "active" if seq in j.live else request.state
        counts[state] += 1
    if files:
        detail["files"] = file_rows(j)
        if waiting := _waiting(j):
            detail["waiting"] = {host: until.isoformat() for host, until in waiting.items()}
    return {"set": token, **detail, **counts, "bytes": sum(r.size or 0 for r in j.requests), **(j.receipt or {})}


def operate(args):
    cfg = load_config(resolve_config_path(args.config))
    if args.command == "acquire-check":
        from science.acquisition.check import check_report
        from science.config import ReadContext
        print(json.dumps(check_report(ReadContext.open_detached(cfg), args.report), sort_keys=True))
        return
    if args.command == "acquire-export":
        print(json.dumps(export_set(cfg, args.set, args.to, allow_missing=args.allow_missing), sort_keys=True))
        return
    ops, protected = cfg.acquisition_roots()
    if args.command == "acquire-status":
        validate_root(ops, protected)
        print(json.dumps(_status(ops, args.set, files=args.files), sort_keys=True))
        return
    if args.command == "acquire-start":
        overrides = {f.name: getattr(args, f.name) for f in fields(AcquisitionBounds) if getattr(args, f.name) is not None}
        policy = replace(cfg.acquire, **overrides)
        try:
            raw = sys.stdin.buffer.read() if str(args.plan) == "-" else args.plan.read_bytes()
        except OSError as exc:
            raise Refused(Refusal("invalid-input", f"Cannot read acquisition plan: {exc}")) from exc
        parse_plan(raw, max_requests=policy.max_requests)
    root = prepare_root(ops, protected)
    with locked_directory(root, "retrieval-busy"):
        if args.command == "acquire-start":
            journal = Journal.create(ops, raw, policy, protected=protected)
            token = journal.path.name
        else:
            token = args.set
        path = set_directory(ops, token)
        with locked_directory(path, "set-busy"):
            if (path / "import.json").exists():
                raise Refused(Refusal("invalid-input", "an imported set has no retrieval to resume"))
            journal = Journal.open(ops, token, repair=True)
            if journal.partial or journal.binding or journal.receipt:
                raise Refused(Refusal("invalid-input", "acceptance has started; inspect this set with acquire status"))
            if args.command == "acquire-start":
                print(token, flush=True)
            try:
                retrieve_set(journal)
            finally:
                _print_rest(journal, args.config)
