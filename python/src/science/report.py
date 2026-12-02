"""Typed report blocks: what handlers return instead of prose."""
from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from dataclasses import dataclass


@dataclass(frozen=True)
class Heading:
    text: str


@dataclass(frozen=True)
class KeyVals:
    """`omitted` and `named` are presentation only: neither is serialized or digested.
    `named` says each key is an address and each value leads with the name it carries,
    so a rendering for a person may put the name first."""
    title: str
    pairs: tuple[tuple[str, str], ...]
    omitted: int = 0
    named: bool = False


@dataclass(frozen=True)
class RecordBlock:
    uid: str
    record_id: str
    kind: str
    title: str
    detail: tuple[str, ...] = ()


def _observation_detail(node) -> tuple[str, ...]:
    from beliefs import stored
    from beliefs.holdings.records import Found
    value = stored.holdings_observation_value(node)
    location = value.location.canonical()
    if isinstance(value.outcome, Found):
        return (f"found {value.outcome.digest} at {location}",)
    return (f"absent at {location}",)


def _recheck_entry(entry) -> str:
    outcome = entry["outcome"]
    match outcome["type"]:
        case "published-observation":
            return f"{entry['subject']}: observed {outcome['ref']}"
        case "byte-locator-untested" | "retrieval-failed":
            return f"{entry['subject']}: {outcome['type']} {outcome['reason']}"
    raise RuntimeError(f"a re-check report entry carries outcome type {outcome['type']!r}")


def _assessment_detail(node) -> tuple[str, ...]:
    from beliefs import stored
    from beliefs.errors import MalformedRecord
    facet = node.facets.get(stored.ASSESSMENT_FACET)
    if not isinstance(facet, dict) or type(facet.get("outcome")) is not str or not facet["outcome"]:
        raise MalformedRecord(f"{node.id}: assessment record carries no outcome")
    return (f"outcome: {facet['outcome']}",)


def _verification_detail(node) -> tuple[str, ...]:
    from beliefs import stored
    value = stored.verification_value(node)
    return (f"scope: {value.scope}", f"verdict: {value.verdict}")


def _run_detail(node) -> tuple[str, ...]:
    from beliefs import stored
    from beliefs.runrecord import decode_run_closure
    if stored.RUN_CLOSURE_FACET not in node.facets:
        return ()
    closure = decode_run_closure(node)
    return tuple(f"output: {name} {digest}" for name, digest in closure.result.outputs)


def _coordination_detail(node) -> tuple[str, ...]:
    """The address commands take (`--address`, `--target`, a `Focus:` line) and its revision-pinned form,
    which the stored id (`<kind>:<root>[.<local>].<revision>`) printed beside them does not spell."""
    from beliefs.coordination import stored_id_address
    address = stored_id_address(node.id)
    if address is None:
        raise RuntimeError(f"{node.id}: a {node.kind} record carries no coordination address")
    return (f"address: {address}", f"pinned: {address.pinned(node.uid)}")


def _detail(node) -> tuple[str, ...]:
    """What the kernel observed, read from the stored record: a coordination
    record's address, an assessment's outcome, a verification's scope and
    verdict, a run's result manifest, a holdings observation's outcome, and a
    re-check report's entries."""
    from beliefs import stored
    from beliefs.coordination import ORDINARY_COORDINATION_KINDS
    if node.kind in ORDINARY_COORDINATION_KINDS:
        return _coordination_detail(node)
    if node.kind == "assessment":
        return _assessment_detail(node)
    if node.kind == "verification":
        return _verification_detail(node)
    if node.kind == "run":
        return _run_detail(node)
    if node.kind == "holdings-observation":
        return _observation_detail(node)
    if node.kind == "act-report":
        facet = stored.act_report_facet(node)
        if facet["operation"] == "re-check":
            return tuple(_recheck_entry(entry) for entry in facet["entries"])
    return ()


def record_block(node) -> RecordBlock:
    """Derive a record block from a kernel record; handlers never author one."""
    return RecordBlock(node.uid, node.id, node.kind, node.title, _detail(node))


@dataclass(frozen=True)
class Finding:
    text: str
    corpus_id: str | None = None


@dataclass(frozen=True)
class Text:
    text: str


@dataclass(frozen=True)
class SelectionBlock:
    """What a `session` invocation reports: the
    selection it recorded, as the project's address pinned to the revision it
    resolved to and the name that revision carries, or nothing selected."""
    address: str | None
    name: str | None


@dataclass(frozen=True)
class PinBlock:
    """What a `sharing` invocation reports: one ledger sharing line of it, with
    the facts the line attests and the transition it records."""
    corpus_id: str
    marker: str
    artifact: str
    world: str
    view: str
    source: str
    location: str
    verdict: str
    transition: str


def pin_block(line) -> PinBlock:
    """Derive a pin block from a kernel `SharingLine`; handlers never author one."""
    return PinBlock(line.corpus, line.marker, line.artifact, line.world, line.view,
                    line.source, line.location, line.verdict, line.transition)


Block = Heading | KeyVals | RecordBlock | Finding | Text | SelectionBlock | PinBlock
Report = tuple[Block, ...]


def serialize_block(block: Block) -> str:
    match block:
        case Heading(text):
            return f"## {text}\n"
        case KeyVals(title, pairs):
            lines = [f"{title}:"] + [f"  {k}: {v}" for k, v in pairs]
            return "\n".join(lines) + "\n"
        case RecordBlock(uid, record_id, kind, title, detail):
            return f"[{kind}] {record_id} uid={uid}\n{title}\n" + "".join(f"{line}\n" for line in detail)
        case Finding(text):
            return f"! {text}\n"
        case Text(text):
            return text + "\n"
        case SelectionBlock(None, _):
            return "selected: none\n"
        case SelectionBlock(address, name):
            return f"selected: {address}\nname: {name}\n"
        case PinBlock(corpus_id, marker, artifact, world, view, source, location, verdict, transition):
            facts = (("marker", marker), ("artifact", artifact), ("world", world), ("view", view),
                     ("source", source), ("location", location), ("verdict", verdict))
            lines = [f"[pin] {corpus_id} {transition}"] + [f"{k}: {v}" for k, v in facts]
            if transition == "mounted":
                # A session's mounts are fixed at open.
                lines.append("takes effect at the next session open")
            return "\n".join(lines) + "\n"
    raise TypeError(f"not a block: {block!r}")


def tail_to_json(blocks: Report) -> list[dict]:
    """The sharing tail contains presentation only, never ledger evidence."""
    from science.render import audit_sharing_report
    audit_sharing_report(blocks)
    return [{"kind": "keyvals", "title": block.title, "pairs": [list(pair) for pair in block.pairs]}
            if isinstance(block, KeyVals) else {"kind": "finding", "text": block.text} for block in blocks]


def tail_from_json(raw: object) -> Report:
    if type(raw) is not list:
        raise ValueError("sharing tail must be a list")
    blocks = []
    for item in raw:
        if type(item) is not dict:
            raise ValueError("sharing tail block must be an object")
        if set(item) == {"kind", "text"} and item["kind"] == "finding" and type(item["text"]) is str:
            blocks.append(Finding(item["text"]))
        elif (set(item) == {"kind", "title", "pairs"} and item["kind"] == "keyvals"
              and type(item["title"]) is str and type(item["pairs"]) is list
              and all(type(pair) is list and len(pair) == 2 and all(type(value) is str for value in pair)
                      for pair in item["pairs"])):
            blocks.append(KeyVals(item["title"], tuple(tuple(pair) for pair in item["pairs"])))
        else:
            raise ValueError("invalid sharing tail block")
    return tuple(blocks)


def write_tail(operations_root: Path, session_id: str, invocation_id: str, blocks: Report) -> None:
    payload = json.dumps(tail_to_json(blocks), ensure_ascii=False).encode()
    directory = operations_root / "tails" / session_id
    directory.mkdir(parents=True, exist_ok=True)
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=directory, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, directory / f"{invocation_id}.json")
        # Sync parents even after an earlier attempt left their entries behind.
        for parent in (directory, directory.parent, operations_root):
            fd = os.open(parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(fd)
            finally:
                os.close(fd)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def read_tail(operations_root: Path, session_id: str, invocation_id: str) -> Report:
    """Missing sidecars carry no historical commentary, including invocations before tails existed."""
    path = operations_root / "tails" / session_id / f"{invocation_id}.json"
    try:
        payload = path.read_text()
    except FileNotFoundError:
        return ()
    return tail_from_json(json.loads(payload))
