"""Check a chain's checked-in statement against the configured live corpora, or write it."""
from __future__ import annotations

from pathlib import Path
from typing import TypedDict

from beliefs.coordination import CoordinationAddress
from beliefs.publication import MARKER_KIND
from beliefs.reservation import exposure_events

from science.config import Mount
from science.coordination import selected_project
from science.refusal import Refusal, Refused
from science.report import KeyVals, ReadResult, Report
from science.reservation import (
    LiveRecords,
    Statement,
    gate_of,
    kernel_reads,
    read_claims,
    read_statement,
    require_chain,
    require_current,
    require_reference,
    statement_digest,
    statement_paths,
    unconsidered_blocks,
    unconsidered_events,
    write_files,
)

__all__ = ["handle", "write"]


def _asked(chain: str, scope: str | None, as_of: str | None) -> None:
    require_chain(chain)
    require_reference("scope", scope, ("proposition:",))
    require_reference("as_of", as_of, ("reservation-assignment:",))


def _directory(text: str, field: str) -> Path:
    directory = Path(text)
    if not directory.is_absolute():
        raise Refused(Refusal("invalid-input", f"{field} {text!r} is not an absolute path", {"field": field}))
    return directory


class _ExaminedCorpus(TypedDict):
    corpus_id: str
    publication_markers: list[str]
    holds_head: bool


def _corpus(mount: Mount, head: str) -> _ExaminedCorpus:
    return {
        "corpus_id": mount.corpus_id,
        "publication_markers": sorted(node.uid for node in mount.view.iter_stored() if node.kind == MARKER_KIND),
        "holds_head": mount.view.holds(head),
    }


def _corpus_text(corpus: _ExaminedCorpus) -> str:
    markers = corpus["publication_markers"]
    return (f"{'publication marker ' + ', '.join(markers) if markers else 'no publication marker'}; "
            f"{'holds' if corpus['holds_head'] else 'does not hold'} the head")


def _result(
    statement: Statement,
    paths: tuple[Path, Path],
    records: LiveRecords,
    project: CoordinationAddress | None,
    as_of: str | None,
    additional: Report = (),
) -> ReadResult:
    head = statement.head
    address_field = "head" if as_of is None else "as_of"
    files = {paths[0].name: statement_digest(statement.json), paths[1].name: statement_digest(statement.page)}
    summary = KeyVals("reservation statement", (
        ("chain", head.chain), ("scope", head.scope or "none"),
        (address_field.replace("_", " "), head.id), *files.items()))
    revision = str(project) if project is not None else None
    # Even a corpus holding only exposure events contributes to the gate.
    corpora = [_corpus(mount, head.id) for mount in records.mounts]
    examined = KeyVals("examined", (
        ("project", revision or "none"),
        *((f"corpus {corpus['corpus_id']}", _corpus_text(corpus)) for corpus in corpora)))
    return ReadResult((summary, examined, *additional), {
        address_field: head.id,
        "files": files,
        "examined": {"project": revision, "corpora": corpora},
    })


def handle(ctx, *, chain: str, check: str, scope: str | None = None, as_of: str | None = None,
           block_on: list[str] | None = None, all_considered: bool | None = None) -> ReadResult:
    _asked(chain, scope, as_of)
    gate = gate_of(block_on or (), bool(all_considered))
    if as_of is not None and (block_on or all_considered):
        raise Refused(Refusal("invalid-input", "as_of checks an earlier statement; the gate options apply to the "
                                               "current head only", {"field": "as_of"}))
    directory = _directory(check, "check")
    paths = statement_paths(directory, chain, scope)
    with kernel_reads():
        records = LiveRecords.capture(ctx, "reservation-assignment")
        statement = read_statement(records, chain, scope, as_of)
        require_current(statement, directory, paths)
        claims = read_claims(ctx)
        outstanding = () if as_of is not None else unconsidered_events(
            statement.head, exposure_events(records.of("exposure-event")), claims, records.live_address)
    gate.require(statement.head, outstanding)
    additional = () if as_of is not None else unconsidered_blocks(outstanding)
    return _result(statement, paths, records, claims.project, as_of, additional)


def write(ctx, *, chain: str, directory: Path, scope: str | None = None, as_of: str | None = None) -> ReadResult:
    """The attended CLI's `--write`: replace the two files. Nothing is written to the world."""
    _asked(chain, scope, as_of)
    paths = statement_paths(_directory(str(directory), "write"), chain, scope)
    with kernel_reads():
        records = LiveRecords.capture(ctx, "reservation-assignment")
        statement = read_statement(records, chain, scope, as_of)
        project = selected_project(ctx)
        revision = None if project is None else ctx.selection.pinned(project.uid)
        result = _result(statement, paths, records, revision, as_of)
    write_files(statement, paths)
    return result
