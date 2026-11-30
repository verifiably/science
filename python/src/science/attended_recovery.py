"""Bound evidence for one attended migration attempt, without settling it."""
from __future__ import annotations

from hashlib import sha256
import json
import re

from beliefs.errors import ScienceError
from beliefs.intents.shapes import DecodedIntent, decode_intent
from beliefs.root import AtomsError, log_seam
from beliefs.session.ledger import LedgerMalformed, open_ledger_reader
from beliefs.world.logmodel import IntentEntryView, RegisteredEntryView, SettledEntryView, WellFormedView

from science.config import ScienceConfig, corpus_id_at
from science.refusal import INVOCATION_ID_RE, SESSION_ACTOR_RE, Refusal, Refused
from science.run_endpoint.evidence import heads
from science.serve import FENCED_WRITES

__all__ = ["read_attended_evidence"]

_RECORD_ID = re.compile(
    r"(?:source|exposure-event|reservation-assignment):[0-9a-f]{64}|project:[0-9a-f]{32}\.[0-9a-f]{32}"
)
_SHA256 = re.compile(r"[0-9a-f]{64}")


def _unknown(message: str, **data: object) -> Refused:
    return Refused(Refusal("outcome-unknown", message, data))


def _validate_lookup(actor, invocation_id, record_id, before_heads_sha256) -> None:
    if type(actor) is not str or SESSION_ACTOR_RE.fullmatch(actor) is None:
        raise Refused(Refusal("invalid-input", "expected a session actor"))
    if (invocation_id is None) == (record_id is None):
        raise Refused(Refusal("invalid-input", "give one invocation ID or exact record address"))
    if invocation_id is not None and (type(invocation_id) is not str or not INVOCATION_ID_RE.fullmatch(invocation_id)):
        raise Refused(Refusal("invalid-input", "invalid invocation ID"))
    if record_id is not None and (type(record_id) is not str or not _RECORD_ID.fullmatch(record_id)):
        raise Refused(Refusal("invalid-input", "invalid migration record address"))
    if before_heads_sha256 is not None and (
        invocation_id is None or type(before_heads_sha256) is not str or not _SHA256.fullmatch(before_heads_sha256)
    ):
        raise Refused(Refusal("invalid-input", "the heads digest requires an invocation lookup and a SHA-256 digest"))


def _require_commit(config, basis, act, actor) -> None:
    if act.corpus != basis["id"]:
        raise _unknown("the act names a different write corpus")
    try:
        view = log_seam().inspect_detached(config.write_root)
    except (AtomsError, ScienceError, OSError) as error:
        raise _unknown(f"cannot inspect the write chain: {error}") from error
    if not isinstance(view, WellFormedView) or view.pending or view.tip != basis["tip"]:
        raise _unknown("the write chain is pending, unreadable or changed during inspection")
    by_digest = {entry.digest: entry for entry in view.entries}
    registration = by_digest.get(act.entry)
    intent_entry = by_digest.get(act.intent)
    if not isinstance(registration, RegisteredEntryView) or registration.fulfills != act.intent:
        raise _unknown("no registration fulfills the act's intent")
    if not isinstance(intent_entry, IntentEntryView):
        raise _unknown("the act's intent is missing")
    intent = decode_intent(intent_entry.digest, intent_entry.payload)
    if not isinstance(intent, DecodedIntent) or intent.shape != "operation" or intent.value.actor != actor:
        raise _unknown("the intent does not authorize an operation by this actor")
    if not any(isinstance(entry, SettledEntryView) and entry.registration == act.entry and entry.committed
               for entry in view.entries):
        raise _unknown("the act's registration has no committed settlement")


def _terminal_source_reuse(invocation) -> str | None:
    if invocation is None or invocation.command != "source" or invocation.outcome is None:
        return None
    refusal = invocation.outcome.get("refusal")
    if refusal is None or refusal["code"] != "invalid-input":
        return None
    existing = refusal["data"].get("existing")
    if not isinstance(existing, list) or len(existing) != 1 or not isinstance(existing[0], dict):
        return None
    if existing[0].get("redirect", False) is not False:
        return None
    address = existing[0].get("address")
    if type(address) is str and address.startswith("source:") and _RECORD_ID.fullmatch(address):
        return address
    return None


def read_attended_evidence(
    config: ScienceConfig, *, actor: str, invocation_id: str | None = None,
    record_id: str | None = None, before_heads_sha256: str | None = None,
) -> dict[str, object]:
    _validate_lookup(actor, invocation_id, record_id, before_heads_sha256)
    try:
        ledger = open_ledger_reader(config.operations_root, actor.removeprefix("session:"))
    except (OSError, LedgerMalformed) as error:
        raise _unknown(f"cannot read the bound writer ledger: {error}") from error
    if ledger.actor != actor or ledger.torn_tail:
        raise _unknown("the bound writer ledger has a different actor or a torn tail")
    if ledger.world_id != config.world.world_id:
        raise Refused(Refusal("world-mismatch", "the writer ledger belongs to a different world"))

    (report,) = heads(config, resolve=False)
    snapshot = json.loads(report.text)
    if snapshot["world_pending"] or any(chain["pending"] for chain in snapshot["chains"]):
        raise _unknown("the configured world has pending work")
    write_corpus_id = corpus_id_at(config.write_root)
    basis = next((row for row in snapshot["chains"] if (
        row["role"] == "corpus" and row["root"] == str(config.write_root) and row["id"] == write_corpus_id
    )), None)
    if basis is None:
        raise _unknown("the configured write corpus does not match the detached snapshot")

    if record_id is not None:
        acts = tuple(act for act in ledger.acts() if any(address == record_id for _, address in act.record_ids))
        if not acts:
            raise _unknown("the writer ledger has no act for this address", reason="record-act-absent")
        invocation = ledger.invocation(acts[0].invocation)
    else:
        invocation = ledger.invocation(invocation_id)
        acts = () if invocation is None else invocation.acts
    if invocation is not None and invocation.command not in FENCED_WRITES:
        raise _unknown("the invocation is outside the attended migration commands")
    if not acts:
        reused_source = _terminal_source_reuse(invocation)
        if reused_source is not None:
            return {
                "version": 1, "verdict": "reused-source", "actor": actor, "invocation_id": invocation_id,
                "command": invocation.command, "input_digest": invocation.input_digest, "record_id": reused_source,
            }
        if sha256(report.text.encode()).hexdigest() != before_heads_sha256:
            raise _unknown("the detached heads do not match the pre-attempt snapshot")
        return {
            "version": 1, "verdict": "absent", "actor": actor, "invocation_id": invocation_id,
            "command": None if invocation is None else invocation.command,
            "input_digest": None if invocation is None else invocation.input_digest,
        }
    if len(acts) != 1 or len(acts[0].record_ids) != 1:
        raise _unknown("the invocation or address does not identify one recorded act and record")
    (act,) = acts
    ((_, address),) = act.record_ids
    if not _RECORD_ID.fullmatch(address) or address.split(":", 1)[0] != invocation.command:
        raise _unknown("the recorded address does not match the command's record kind")
    _require_commit(config, basis, act, actor)
    return {
        "version": 1, "verdict": "committed", "actor": actor, "invocation_id": act.invocation,
        "command": invocation.command, "input_digest": invocation.input_digest, "record_id": address,
    }
