"""The dispatcher: the one path every invocation takes."""
from __future__ import annotations

import dataclasses
from contextlib import nullcontext
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass

from beliefs.errors import (AddressMapConflict, BuildContended, CitationContractMismatch,
                            SessionLedgerFailed, SessionSealed, StoreWriteRefused, WriteRefused)
from beliefs.permit import PermitExceeded
from beliefs.session import KernelRefusalValue

from science.canonical import canonicalize, input_digest
from science.cursor import ReadCursor, WriteCursor, decode, encode
from science.path_inputs import require_absolute_paths
from science.pretty import Presentation, render_pretty
from science.refusal import INVOCATION_ID_RE, READ_REFUSALS, Refusal, Refused, kernel_refusal, mint_token
from science.render import RenderedPage, render_page, render_terminal, report_digest
from science.report import ReadResult, Report, SelectionBlock, read_tail, serialize_block, sharing_block, write_tail
from science.schema import Declaration


# Every kernel refusal a write handler may raise; each write class closes them
# through `science.refusal.kernel_refusal`, the one normalization path.
# StoreWriteRefused follows a holdings intent append, but an intent is not an
# act: nothing published, so the invocation closes refused like any other.
# Pre-intent session refusals carry no report. A later boundary refusal can
# record a refusal report, which by itself still closes refused.
# A kernel refusal after a published prior act closes `done` with that act, as a
# surface refusal after an act does.
KERNEL_REFUSALS = (PermitExceeded, KernelRefusalValue, WriteRefused,
                   CitationContractMismatch, AddressMapConflict, BuildContended,
                   StoreWriteRefused, *READ_REFUSALS)
_VALIDATED_WRITE_CONTINUATIONS = frozenset({"derive", "run", "verify"})


class HandlerContractViolation(RuntimeError):
    """A write handler raised a surface refusal after it had already acted, a
    session handler broke its one-selection contract, or a sharing handler acted
    on a corpus.

    Validation precedes the first act. The acts
    committed are truth, so the invocation closes `done` with them; the
    refusal is not a refusal any more but a defect in the handler.
    """


@dataclass(frozen=True)
class Outcome:
    text: str
    invocation_id: str
    terminal_text: str | None = None
    data: dict[str, object] | None = None

    def metadata(self) -> dict[str, object]:
        meta: dict[str, object] = {"invocation_id": self.invocation_id}
        if self.data is not None:
            meta["data"] = self.data
        return meta


class SessionPort:
    """What a `session`-class handler receives in place of a scoped writer
  : one method, and no way to act on a corpus."""

    def __init__(self, select: Callable) -> None:
        self._select = select

    def select(self, address):
        """Make `address` — an unpinned project address, or None to clear —
        the session's selection. Returns it pinned to the revision it resolved
        to, or None."""
        return self._select(address)


class Dispatcher:
    def __init__(
        self, declarations, handlers: Mapping[str, Callable], read_context, session=None, selection=None, *,
        run_inputs=None, on_invocation_close=None, research=None, jobs=None
    ) -> None:
        self._decls = {decl.name: decl for decl in declarations}
        self._handlers = dict(handlers)
        self._ctx = read_context
        self._session = session
        self._run_inputs = run_inputs
        self._research = research
        self._jobs = jobs
        self._on_invocation_close = on_invocation_close
        self._selection = selection
        self._lock = threading.Lock()  # serializes write-class steps 4-7

    @property
    def selection(self):
        """The endpoint's current project: an unpinned address, or None."""
        return self._selection

    def _context(self):
        """The read context a handler receives: the dispatcher's, with the
        selection standing when the invocation runs."""
        return dataclasses.replace(self._ctx, selection=self._selection)

    def _read_context(self, decl: Declaration, project):
        """The context a read handler receives. `project` is the invocation's
        protocol field: offered on `selects` commands only, resolved
        here, and binding this invocation alone — the endpoint's selection is
        untouched, and the handler never sees the raw value."""
        ctx = self._context()
        if decl.name in {"belief", "record"}:
            ctx = dataclasses.replace(ctx, capture_guard=self._lock)
        if project is None:
            return ctx
        if type(project) is not str:
            raise Refused(Refusal("invalid-input", "project must be a string"))
        if not decl.selects:
            raise Refused(Refusal(
                "invalid-input",
                f"`project` binds a command that enumerates through the current project; {decl.name} does not",
            ))
        from science.coordination import resolve_project_ref

        return dataclasses.replace(ctx, selection=resolve_project_ref(self._ctx, project))

    def invoke(
        self,
        command: str,
        inputs: Mapping[str, object],
        *,
        invocation_id: str | None = None,
        cursor: str | None = None,
        project: str | None = None,
        terminal_width: int | None = None,
        pretty: Presentation | None = None,
    ) -> Outcome:
        valid_iid = type(invocation_id) is str and INVOCATION_ID_RE.fullmatch(invocation_id) is not None
        iid = invocation_id if valid_iid else mint_token()
        try:
            if invocation_id is not None and not valid_iid:
                raise Refused(Refusal("invalid-input", "invocation_id outside its grammar"))
            if type(command) is not str:
                raise Refused(Refusal("invalid-input", "command must be a string"))
            decl = None
            if cursor is None:
                decl = self._decls.get(command)
                if decl is None:
                    raise Refused(Refusal("unknown-command", f"no command {command!r}"))
            if not isinstance(inputs, Mapping):
                raise Refused(Refusal("invalid-input", "inputs must be a mapping"))
            if self._run_inputs is not None:
                from science.run_endpoint.policy import admit
                self._run_inputs.check()
                if self._research is None:
                    admit(command, inputs)
                else:
                    self._research.admit(command, inputs)
            if cursor is not None:
                return self._continue(command, inputs, decode(cursor), iid, project)
            assert decl is not None
            canonical = canonicalize(decl, inputs)
            if decl.write_class.kind != "read-only":
                if project is not None:
                    raise Refused(Refusal(
                        "invalid-input", "no write takes `project`; a write binds to the session's selection"))
                if decl.write_class.kind == "session":
                    return self._invoke_session(decl, canonical, iid)
                if decl.write_class.kind == "sharing":
                    return self._invoke_sharing(decl, canonical, iid)
                return self._invoke_write(decl, canonical, iid)
            result = self._read_result(decl, project, canonical)
            report = result.report
            page = self._render(decl, canonical, report, (0, 0))
            if pretty is not None:
                # A person asked for the whole report: no budget, cursor or digest applies to it.
                return Outcome(page.text, iid, terminal_text=render_pretty(report, pretty), data=result.data)
            if terminal_width is not None and decl.name in {"status", "next"} and page.next_position is None:
                text = render_terminal(report, width=terminal_width)
                if len(text.encode()) <= decl.output_budget:
                    return Outcome(page.text, iid, terminal_text=text, data=result.data)
            return Outcome(page.text, iid, data=result.data)
        except SessionSealed:
            raise Refused(Refusal("run-sealed", "The run session was sealed"), iid) from None
        except READ_REFUSALS as error:
            raise Refused(kernel_refusal(error), iid) from error
        except Refused as error:
            raise Refused(error.refusal, iid) from None

    def _render(
        self,
        decl: Declaration,
        canonical: Mapping[str, object],
        report: Report,
        position: tuple[int, int],
    ) -> RenderedPage:
        digest = input_digest(canonical)

        def cursor_for(next_position: tuple[int, int], report_hash: str) -> str:
            return encode(ReadCursor(decl.name, digest, report_hash, *next_position))

        return render_page(
            report,
            budget=decl.output_budget,
            position=position,
            cursor_for=cursor_for,
        )

    def _continue(
        self,
        command: str,
        inputs: Mapping[str, object],
        cursor: ReadCursor | WriteCursor,
        iid: str,
        project: str | None,
    ) -> Outcome:
        if isinstance(cursor, WriteCursor):
            if self._run_inputs is not None and cursor.session_id != self._session.session_id:
                raise Refused(Refusal("unknown-cursor", "This cursor belongs to another session"), iid)
            if project is not None:
                raise Refused(Refusal(
                    "invalid-input", "no write takes `project`; a write binds to the session's selection"))
            return self._continue_write(command, inputs, cursor, iid)
        decl = self._decls.get(cursor.command)
        if decl is None:
            raise Refused(Refusal("unknown-cursor", f"cursor names unknown command {cursor.command!r}"))
        if command != cursor.command:
            raise Refused(Refusal("input-mismatch", "cursor was issued for a different command"))
        canonical = canonicalize(decl, inputs)
        if input_digest(canonical) != cursor.input_digest:
            raise Refused(Refusal("input-mismatch", "cursor was issued for different inputs"))
        result = self._read_result(decl, project, canonical)
        if report_digest(result.report) != cursor.report_digest:
            raise Refused(Refusal("stale-cursor", "the world moved; re-run the command"))
        self._check_position(result.report, cursor.block, cursor.offset)
        page = self._render(decl, canonical, result.report, (cursor.block, cursor.offset))
        return Outcome(page.text, iid, data=result.data)

    def _read_result(self, decl, project, canonical) -> ReadResult:
        if self._research is not None and decl.name == "next":
            if project is not None:
                raise Refused(Refusal("allowance-scope", "Research selection is bound to its proposition"))
            return ReadResult(self._research.queue(self._context()))
        ctx = self._read_context(decl, project)
        if self._research is not None and decl.name == "belief":
            from science.commands.belief import belief_report
            report = belief_report(ctx, **canonical, bound_key=self._research.assessment_key(ctx))
            self._research.belief_read = {"proposition": canonical["proposition"],
                "assessment": self._research.records["assessment"], "verification": self._research.records.get("verification"),
                "answer": dict(report[1].pairs)}
            return ReadResult(report)
        require_absolute_paths(decl.name, canonical)
        result = self._handlers[decl.name](ctx, **canonical)
        return result if isinstance(result, ReadResult) else ReadResult(result)

    def _required(self, decl: Declaration):
        from beliefs.permit import RequiredCapabilities

        if self._research is not None and decl.name == "verify":
            return RequiredCapabilities.for_kinds({"act-report", "run", "verification"},
                                                 {"act-report": "run", "run": "run"})
        write_class = decl.write_class
        match write_class.kind:
            case "read-only":
                return RequiredCapabilities.none()
            case "coordination":
                return RequiredCapabilities.coordination()
            case "mints":
                return RequiredCapabilities.for_kinds(write_class.kinds, write_class.routes)
            case "publishes":
                return RequiredCapabilities.publishes()
            case "sharing":
                return RequiredCapabilities.sharing()
        raise AssertionError(write_class.kind)

    def _claim(self, decl: Declaration, canonical: Mapping[str, object], iid: str):
        """Claim `iid` for this command and payload: `ClaimDone` to replay or
        `ClaimFresh` to run, and every other claim refuses. The caller holds
        the dispatcher lock."""
        from beliefs.session import ClaimDone, ClaimFresh, ClaimMismatch, ClaimOpen

        if self._run_inputs is not None:
            self._run_inputs.check()
        claim = self._session.claim_invocation(iid, decl.name, input_digest(canonical))
        if isinstance(claim, ClaimOpen):
            raise Refused(
                Refusal("outcome-unknown", "a prior attempt is open; its outcome is unknown"), iid)
        if isinstance(claim, ClaimMismatch):
            raise Refused(
                Refusal("input-mismatch", "invocation_id was used with a different payload"), iid)
        if not isinstance(claim, (ClaimDone, ClaimFresh)):  # fail closed, never execute
            raise TypeError(f"unknown claim type from the session: {claim!r}")
        return claim

    def _invoke_write(self, decl: Declaration, canonical: Mapping[str, object], iid: str) -> Outcome:
        from beliefs.session import ClaimDone

        from science.render import audit_write_report

        # iid was minted at the top of `invoke`; every refusal here names it.
        if self._session is None:
            raise Refused(Refusal("permit-exceeded", "no writer session on this surface"), iid)
        # The requirement is computed before the session is touched: a write
        # class the framework cannot express refuses ahead of any session work.
        required = self._required(decl)
        try:
            writer = self._session.scoped(required, iid)
        except PermitExceeded as caught:
            raise Refused(kernel_refusal(caught), iid) from None
        with self._lock:
            claim = self._claim(decl, canonical, iid)
            if isinstance(claim, ClaimDone):
                return Outcome(self._replay_outcome(decl, claim.outcome, iid, (0, 0)), iid)
            try:
                ctx = self._context()
                if self._run_inputs is not None and decl.name == "fetch":
                    from science.commands.fetch import resolve_resource

                    digest, _ = resolve_resource(ctx, canonical["dataset"], canonical.get("resource"))
                    if digest.startswith("sha256-tree:"):
                        raise Refused(Refusal("permit-exceeded", "Fetching a tree requires an attended session"))
                if self._research is not None:
                    self._research.fresh(decl.name)
                prepared = (self._run_inputs.prepare(decl.name, iid, canonical)
                            if self._run_inputs is not None else nullcontext(canonical))
                with prepared as inputs:
                    require_absolute_paths(decl.name, inputs)
                    if self._run_inputs is not None and decl.name in ("run", "derive", "verify"):
                        self._run_inputs.retain_staging(writer)
                    if self._research is not None and decl.name in ("run", "verify"):
                        self._research.prepare_job(decl.name, inputs, ctx)
                        ctx = dataclasses.replace(ctx, job_slot=self._jobs.execution(self._session, iid,
                                                  "original" if decl.name == "run" else "replay"))
                    report = self._handlers[decl.name](ctx, writer, **inputs)
            except SessionSealed as caught:
                self._close_sealed(iid, caught)
            except (*KERNEL_REFUSALS, Refused) as caught:
                # A kernel refusal of a later act does not unmake an earlier
                # one: whichever kind refused, committed acts close `done`.
                # A pre-intent refusal has no report. A refusal report from a
                # later phase does not count as an earlier successful act.
                refusal = caught.refusal if isinstance(caught, Refused) else kernel_refusal(caught)
                acted = self._session.invocation_acts(iid)
                prior = (
                    acted if isinstance(caught, Refused)
                    else tuple(
                        pair for act in acted for pair in act.record_ids
                        if not (isinstance(caught, KernelRefusalValue) and pair[1].startswith("act-report:"))
                    )
                )
                if not prior:
                    return self._close_refused(iid, refusal)
                raise self._close_acted(
                    iid, acted,
                    f"{decl.name} refused {refusal.code!r} ({refusal.message}) after "
                    f"{len(acted)} act(s); a write handler validates before its first act",
                ) from caught
            minted = frozenset(
                tuple(pair)
                for act in self._session.invocation_acts(iid)
                for pair in act.record_ids
            )
            try:
                audit_write_report(report, minted)
                if self._research is not None:
                    self._research.record(decl.name, sorted(minted), self._context())
            finally:
                # Close FIRST in every case: the ledger records act truth, and
                # the acts committed whether or not the report survives audit.
                # The ledger's outcome shape is `[uid, id]` lists, not tuples.
                self._close_invocation(
                    iid, {"done": [list(pair) for pair in sorted(minted)]}
                )
            # An AuditViolation has propagated past the close above as an
            # internal error; the echoed report is never rendered. Even on
            # success the handler's report is only the audited *claim* — what
            # renders is the canonical ledger-rebuilt report, first response
            # and replay alike, so authored text around a real identity pair
            # has no path out.
            canonical_report = self._minted_report(sorted(minted))
            return Outcome(
                self._render_write(decl.output_budget, canonical_report, iid, (0, 0)), iid
            )

    def _close_invocation(self, iid, outcome):
        self._session.close_invocation(iid, outcome)
        if self._on_invocation_close is not None:
            self._on_invocation_close()

    def _close_sealed(self, iid, error):
        refusal = Refusal("run-sealed", "The run session was sealed")
        acts = self._session.invocation_acts(iid)
        if acts or self._session.invocation_selection(iid):
            pairs = sorted({tuple(pair) for act in acts for pair in act.record_ids})
            self._close_invocation(iid, {"done": [list(pair) for pair in pairs]})
            raise Refused(refusal, iid) from error
        self._close_refused(iid, refusal)

    def _close_acted(self, iid: str, acted, message: str) -> HandlerContractViolation:
        """An invocation whose handler broke its contract after acting: the acts
        committed, so it closes `done` with their pairs, and the handler is the
        defect `message` names."""
        minted = frozenset(tuple(pair) for act in acted for pair in act.record_ids)
        self._close_invocation(iid, {"done": [list(pair) for pair in sorted(minted)]})
        return HandlerContractViolation(message)

    def _invoke_sharing(self, decl: Declaration, canonical: Mapping[str, object], iid: str) -> Outcome:
        """A `sharing`-class invocation (commons 1a): a scoped writer whose doors
        record sharing events, with a report rebuilt from those events.

        Unlike an act, a sharing line may precede a refusal: it is evidence of
        state the handler leaves behind by design (, "a refusal
        at this stage leaves the candidate fetched"), so a refusal closes
        refused whether or not lines were written. An act is never this class's
        to make."""
        from beliefs.session import ClaimDone

        from science.render import audit_sharing_report

        if self._session is None:
            raise Refused(Refusal("permit-exceeded", "no writer session on this surface"), iid)
        required = self._required(decl)
        try:
            writer = self._session.scoped(required, iid)
        except PermitExceeded as caught:
            raise Refused(kernel_refusal(caught), iid) from None
        with self._lock:
            claim = self._claim(decl, canonical, iid)
            if isinstance(claim, ClaimDone):
                return Outcome(self._replay_outcome(decl, claim.outcome, iid, (0, 0)), iid)
            try:
                report = self._handlers[decl.name](self._context(), writer, **canonical)
            except SessionLedgerFailed as caught:
                # The ledger cannot accept an invocation-close. Keep the handler's recovery evidence.
                raise Refused(Refusal("outcome-unknown", str(caught)), iid) from caught
            except SessionSealed as caught:
                self._close_sealed(iid, caught)
            except (*KERNEL_REFUSALS, Refused) as caught:
                acted = self._session.invocation_acts(iid)
                if acted:
                    message = self._sharing_acted(decl, f"refused {caught}", acted)
                    raise self._close_acted(iid, acted, message) from caught
                refusal = caught.refusal if isinstance(caught, Refused) else kernel_refusal(caught)
                return self._close_refused(iid, refusal)
            acted = self._session.invocation_acts(iid)
            if acted:
                raise self._close_acted(iid, acted, self._sharing_acted(decl, "returned", acted))
            events = self._session.invocation_sharing_events(iid)
            try:
                audit_sharing_report(report)
                write_tail(self._ctx.config.operations_root, self._session.session_id, iid, report)
            finally:
                # Close first in every case, as a write does: the lines are
                # truth whether or not the report survives its audit.
                self._close_invocation(iid, {"done": []})
            return Outcome(self._render_write(decl.output_budget, self._sharing_report(events) + report, iid, (0, 0)), iid)

    @staticmethod
    def _sharing_acted(decl: Declaration, why: str, acted) -> str:
        return f"{decl.name} {why} after {len(acted)} act(s); a sharing handler records sharing lines, never acts"

    @staticmethod
    def _sharing_report(events) -> Report:
        """One evidence block per sharing event, in ledger order."""
        return tuple(sharing_block(event) for event in events)

    def _select(self, iid: str, address):
        # The ledger line first, the endpoint's state after it: a line that did
        # not append changed nothing, and a line that did is live even if this
        # invocation never closes.
        pinned = self._session.select_project(iid, address)
        self._selection = None if pinned is None else pinned.unpinned()
        return pinned

    def _invoke_session(self, decl: Declaration, canonical: Mapping[str, object], iid: str) -> Outcome:
        """A `session`-class invocation: the write
        protocol's claim, open and close, a port instead of a writer, and one
        selection block rebuilt from the ledger as its report."""
        from beliefs.errors import SessionProtocolError
        from beliefs.session import ClaimDone

        from science.render import audit_session_report

        if self._session is None:
            raise Refused(Refusal("permit-exceeded", "no writer session on this surface"), iid)
        with self._lock:
            claim = self._claim(decl, canonical, iid)
            if isinstance(claim, ClaimDone):
                return Outcome(self._replay_session(decl, claim.outcome, iid), iid)
            port = SessionPort(lambda address: self._select(iid, address))
            try:
                report = self._handlers[decl.name](self._context(), port, **canonical)
            except SessionSealed as caught:
                self._close_sealed(iid, caught)
            except (WriteRefused, Refused, SessionProtocolError, *READ_REFUSALS) as caught:
                if self._session.invocation_selection(iid) is None:
                    if isinstance(caught, SessionProtocolError):
                        raise
                    refusal = (
                        caught.refusal if isinstance(caught, Refused)
                        else kernel_refusal(caught)
                    )
                    return self._close_refused(iid, refusal)
                # A recorded selection is truth, even if the handler then
                # refuses or breaks the kernel's one-selection protocol.
                self._close_invocation(iid, {"done": []})
                raise HandlerContractViolation(
                    f"{decl.name} failed after selecting: {caught}; "
                    "a session handler validates first and selects exactly once"
                ) from caught
            line = self._session.invocation_selection(iid)
            try:
                if line is None:
                    raise HandlerContractViolation(
                        f"{decl.name} returned without selecting; a session handler selects exactly once")
                audit_session_report(report, None if line.project is None else str(line.project))
            finally:
                # Close first in every case, as a write does: the ledger records
                # what happened whether or not the report survives its audit.
                self._close_invocation(iid, {"done": []})
            return Outcome(
                self._render_write(decl.output_budget, self._selection_report(line), iid, (0, 0)), iid)

    def _selection_report(self, line) -> Report:
        """The canonical session report, rebuilt from the ledger's selection
        line. The name is read from the pinned revision, which is immutable, so
        a replay after a rename renders what the selection was."""
        if line.project is None:
            return (SelectionBlock(None, None),)
        node = self._ctx.coordination().resolve(line.project)
        if node is None:
            raise RuntimeError(f"{line.project}: the recorded selection's revision is not in the configured corpora")
        return (SelectionBlock(str(line.project), node.title),)

    def _replay_session(self, decl: Declaration, outcome: Mapping[str, object], iid: str) -> str:
        if "refusal" in outcome:
            refusal = outcome["refusal"]
            raise Refused(Refusal(refusal["code"], refusal["message"], refusal.get("data", {})), iid)
        line = self._session.invocation_selection(iid)
        if line is None:
            raise HandlerContractViolation(f"{decl.name} closed done with no selection line for {iid}")
        return self._render_write(decl.output_budget, self._selection_report(line), iid, (0, 0))

    def _close_refused(self, iid: str, refusal: Refusal) -> Outcome:
        from science.refusal import envelope

        self._close_invocation(iid, {"refusal": envelope(refusal)})
        raise Refused(refusal, iid)

    def _render_write(
        self, budget: int, report: Report, iid: str, position: tuple[int, int]
    ) -> str:
        def cursor_for(next_position: tuple[int, int], report_hash: str) -> str:
            return encode(
                WriteCursor(self._session.session_id, iid, report_hash, *next_position)
            )

        return render_page(
            report, budget=budget, position=position, cursor_for=cursor_for
        ).text

    def _minted_report(self, pairs) -> Report:
        """The canonical write report: record blocks rebuilt from ledger pairs,
        read through a context built after the write, since a context's views
        index the corpora as of its first read."""
        from science.report import record_block

        ctx = self._context()
        return tuple(record_block(ctx.load_record(uid, record_id)) for uid, record_id in pairs)

    def _replay_outcome(
        self, decl: Declaration, outcome: Mapping[str, object], iid: str, position: tuple[int, int]
    ) -> str:
        if "refusal" in outcome:
            refusal = outcome["refusal"]
            raise Refused(
                Refusal(refusal["code"], refusal["message"], refusal.get("data", {})), iid
            )
        if decl.write_class.kind == "sharing":
            report = self._sharing_report(self._session.invocation_sharing_events(iid)) + read_tail(
                self._ctx.config.operations_root, self._session.session_id, iid)
        else:
            report = self._minted_report(outcome["done"])
        return self._render_write(decl.output_budget, report, iid, position)

    def _continue_write(
        self, command: str, inputs: Mapping[str, object], cursor: WriteCursor, iid: str
    ) -> Outcome:
        """Re-render from the ledger: never a handler call; derive/run/verify
        validate non-empty resubmitted inputs against the recorded digest."""
        from beliefs.session import open_ledger_reader

        decl = self._decls.get(command)
        if decl is None:
            raise Refused(Refusal("unknown-command", f"no command {command!r}"))
        operations_root = self._ctx.config.operations_root
        try:
            reader = open_ledger_reader(operations_root, cursor.session_id)
        except FileNotFoundError:
            raise Refused(Refusal("unknown-cursor", "no such session ledger")) from None
        record = reader.invocation(cursor.invocation_id)
        if record is None:
            raise Refused(Refusal("unknown-cursor", "no such invocation in that session"))
        if record.command != command:  # the cursor is bound to its command
            raise Refused(
                Refusal("input-mismatch", "cursor was issued for a different command")
            )
        if "refusal" in record.outcome:
            raise Refused(
                Refusal("unknown-cursor", "that invocation refused; nothing to page")
            )
        if command in _VALIDATED_WRITE_CONTINUATIONS and inputs:
            canonical = canonicalize(decl, inputs)
            if input_digest(canonical) != record.input_digest:
                raise Refused(
                    Refusal("input-mismatch", "cursor was issued for different inputs")
                )
        if decl.write_class.kind == "session":
            if record.selection is None:
                raise HandlerContractViolation(
                    f"{command} closed done with no selection line for {cursor.invocation_id}")
            report = self._selection_report(record.selection)
        elif decl.write_class.kind == "sharing":
            report = self._sharing_report(record.sharing_events) + read_tail(
                operations_root, cursor.session_id, cursor.invocation_id)
        else:
            report = self._minted_report(record.outcome["done"])
        if report_digest(report) != cursor.report_digest:
            raise Refused(Refusal("stale-cursor", "the records changed; re-run"))
        self._check_position(report, cursor.block, cursor.offset)
        page = render_page(
            report,
            budget=decl.output_budget,
            position=(cursor.block, cursor.offset),
            cursor_for=lambda next_position, report_hash: encode(
                WriteCursor(
                    cursor.session_id, cursor.invocation_id, report_hash, *next_position
                )
            ),
        )
        return Outcome(page.text, iid)

    @staticmethod
    def _check_position(report: Report, block: int, offset: int) -> None:
        if block >= len(report):
            raise Refused(Refusal("stale-cursor", "cursor position is outside the report"))
        data = serialize_block(report[block]).encode()
        if offset >= len(data) or (data[offset] & 0xC0) == 0x80:
            raise Refused(Refusal("stale-cursor", "cursor position is not a boundary"))
