"""Pause a disposable production launcher at a selected durable boundary."""
from __future__ import annotations

import argparse
import os
from pathlib import Path
import threading

from atoms.coordinator import execute
from beliefs.root import DurableOperationPort
from beliefs.session.ledger import LedgerWriter
from beliefs.session.writer import ClaimFresh, WriterSession

from science.cli import main
from science.config import load_config

__all__ = ["BOUNDARIES"]

BOUNDARIES = ("before-claim", "after-claim", "intent", "registration", "committed", "act")


def _launch(args) -> int:
    cfg = load_config(args.config)
    assert cfg.write_root == args.write_root and args.disposable in cfg.write_root.parents
    writer_thread = None
    invocation = None

    def pause(boundary):
        if boundary == args.boundary and threading.get_ident() == writer_thread:
            os.write(args.control_fd, (boundary + "\n").encode())
            threading.Event().wait(45)
            raise TimeoutError("crash test controller did not kill its child")

    claim = WriterSession.claim_invocation
    append_intent = DurableOperationPort.append_intent
    apply_effect = execute._apply_effect
    record = WriterSession._record_committed
    append = LedgerWriter.append

    def claim_at_boundary(self, invocation_id, command, input_digest):
        nonlocal writer_thread, invocation
        if command == args.command and self.corpus_root == args.write_root:
            writer_thread = threading.get_ident()
            invocation = invocation_id
            pause("before-claim")
        result = claim(self, invocation_id, command, input_digest)
        if invocation_id == invocation and isinstance(result, ClaimFresh):
            pause("after-claim")
        return result

    def intent_at_boundary(self, payload):
        result = append_intent(self, payload)
        if self.root == args.write_root:
            pause("intent")
        return result

    def effect_at_boundary(*args, **kwargs):
        pause("registration")
        return apply_effect(*args, **kwargs)

    def commit_at_boundary(self, invocation_id, **kwargs):
        if invocation_id == invocation:
            pause("committed")
        return record(self, invocation_id, **kwargs)

    def act_at_boundary(self, row):
        append(self, row)
        if row["line"] == "act" and row["invocation"] == invocation:
            pause("act")

    WriterSession.claim_invocation = claim_at_boundary
    DurableOperationPort.append_intent = intent_at_boundary
    execute._apply_effect = effect_at_boundary
    WriterSession._record_committed = commit_at_boundary
    LedgerWriter.append = act_at_boundary
    return main(["serve", "--config", str(args.config)])


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--write-root", required=True, type=Path)
    parser.add_argument("--disposable", required=True, type=Path)
    parser.add_argument("--command", required=True)
    parser.add_argument("--boundary", choices=BOUNDARIES, required=True)
    parser.add_argument("--control-fd", type=int, required=True)
    raise SystemExit(_launch(parser.parse_args()))
