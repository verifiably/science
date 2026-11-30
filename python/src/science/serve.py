"""The CLI's service process: one attended session behind a Unix socket."""
from __future__ import annotations

import json
import os
import socketserver
import sys
import threading
from pathlib import Path

from science.config import ReadContext, ScienceConfig
from science.dispatch import Dispatcher
from science.findings import report_findings
from science.refusal import SESSION_ACTOR_RE, Refusal, Refused, envelope

FENCED_WRITES = frozenset({"source", "exposure-event", "reservation-assignment", "project"})
_REQUEST_KEYS = frozenset({"command", "inputs", "invocation_id", "cursor", "project", "expected_writer"})
# Linux `sockaddr_un.sun_path` is 108 bytes including the terminating NUL, so
# 107 are usable. `bind` past that raises a bare `OSError: AF_UNIX path too
# long`, which says nothing about which path or what the limit is.
MAX_SOCKET_PATH_BYTES = 107


def _validated(request) -> tuple[str, dict, str | None, str | None, str | None]:
    def refuse(message: str):
        raise Refused(Refusal("invalid-input", message))

    if not isinstance(request, dict):
        refuse("request must be an object")
    unknown = set(request) - _REQUEST_KEYS
    if unknown:
        refuse(f"unknown request keys {sorted(unknown)}")
    command = request.get("command")
    if not isinstance(command, str):
        refuse("command must be a string")
    inputs = request.get("inputs")
    if inputs is None:
        inputs = {}
    if not isinstance(inputs, dict):  # a list or scalar never becomes {}
        refuse("inputs must be an object or null")
    invocation_id, cursor, project = request.get("invocation_id"), request.get("cursor"), request.get("project")
    for label, value in (("invocation_id", invocation_id), ("cursor", cursor), ("project", project)):
        if value is not None and not isinstance(value, str):
            refuse(f"{label} must be a string or null")
    return command, inputs, invocation_id, cursor, project


def check_socket_path(socket_path: Path) -> None:
    """Every pre-session socket refusal, so a launcher refuses before its session exists."""
    encoded = len(str(socket_path).encode())
    if encoded > MAX_SOCKET_PATH_BYTES:
        raise Refused(Refusal(
            "invalid-input",
            f"socket path is {encoded} bytes; the AF_UNIX limit is "
            f"{MAX_SOCKET_PATH_BYTES}: {socket_path}",
        ))
    if socket_path.exists():
        raise Refused(Refusal(
            "invalid-input",
            f"socket already exists: {socket_path}; another launcher holds this world, or a "
            "crashed one left it — a stale one is the operator's to remove",
        ))


def _answer_query(dispatcher, query, writer) -> dict:
    """Answer from the endpoint's state without opening an invocation."""
    if query == "writer" and writer is not None:
        return writer
    if query != "selection":
        raise Refused(Refusal("invalid-input", f"unknown query {query!r} for this service"))
    selection = dispatcher.selection
    return {"project": None if selection is None else str(selection)}


def answer_request(dispatcher, request, *, admit=None, writer=None):
    """Answer the same service request on either authenticated or attended transport."""
    try:
        if isinstance(request, dict) and set(request) == {"query"}:
            return _answer_query(dispatcher, request["query"], writer)
        else:
            command, inputs, invocation_id, cursor, project = _validated(request)
            if "expected_writer" in request:
                expected = request["expected_writer"]
                if type(expected) is not str or SESSION_ACTOR_RE.fullmatch(expected) is None:
                    raise Refused(Refusal("invalid-input", "invalid expected_writer"), invocation_id)
                if writer is None or command not in FENCED_WRITES or cursor is not None:
                    raise Refused(Refusal(
                        "permit-exceeded", "the writer precondition requires a new migration write on science serve"
                    ), invocation_id)
                if expected != writer["actor"]:
                    raise Refused(Refusal(
                        "writer-mismatch", "the serving writer has changed",
                        {"expected": expected, "observed": writer["actor"]},
                    ), invocation_id)
            if admit is not None:
                admit(command, inputs, invocation_id, cursor)
            out = dispatcher.invoke(command, inputs, invocation_id=invocation_id,
                                    cursor=cursor, project=project)
            return {"ok": True, "text": out.text,
                     "invocation_id": out.invocation_id}
    except Refused as caught:
        return refused_reply(caught)


def refused_reply(error):
    reply = {"ok": False, "refusal": envelope(error.refusal)}
    if error.invocation_id is not None:
        reply["invocation_id"] = error.invocation_id
    return reply


def service_server(dispatcher, socket_path: Path, on_close, *, writer=None):
    """The service protocol for `dispatcher` at `socket_path`. Closing removes the
    socket this server bound — only while the path is still that inode, so a file
    someone else put there survives — then calls `on_close`."""

    class Handler(socketserver.StreamRequestHandler):
        def handle(self) -> None:
            for line in self.rfile:
                if not self.server.begin_request():
                    self.wfile.write(json.dumps({"ok": False, "refusal": envelope(Refusal(
                        "permit-exceeded", "the launcher is closing its session; this request did not run",
                    ))}).encode() + b"\n")
                    return
                try:
                    self._answer(line)
                finally:
                    self.server.end_request()

        def _answer(self, line: bytes) -> None:
            try:
                request = json.loads(line)
                reply = answer_request(dispatcher, request, writer=writer)
            except json.JSONDecodeError as caught:
                reply = {"ok": False, "refusal": envelope(
                    Refusal("invalid-input", f"request is not JSON: {caught}"))}
            self.wfile.write(json.dumps(reply).encode() + b"\n")

    class Server(socketserver.ThreadingUnixStreamServer):
        # Without this, `server_close` joins every handler thread, and a
        # handler blocks in its read loop for as long as its client holds
        # the connection open. One idle client would then wedge shutdown
        # indefinitely. Close drains only the requests being answered
        # (`server_close`); an idle reader dies with the process. A write the
        # process dies inside is a designed-for state: the invocation stays
        # claimed and unclosed, so a retry replays as `outcome-unknown`

        daemon_threads = True
        # None until `server_bind` succeeds. `TCPServer.__init__` calls
        # `server_close` on a `server_bind` failure (a lost bind race — something
        # else took the path between `check_socket_path` and `bind`), before this
        # class attribute would otherwise be set on the instance; the class
        # default lets that early `server_close` see "nothing bound" instead of
        # raising `AttributeError` and masking the original `OSError`.
        bound_ident: tuple[int, int] | None = None

        def __init__(self, *args, **kwargs) -> None:
            # Requests a handler is answering, and whether close has begun:
            # close waits for the first to drain before `on_close` closes the
            # session, so an in-flight write finishes, replies and closes its
            # invocation, and a request arriving after close begins is refused
            # without running. Set before `super().__init__`, whose bind
            # failure path calls `server_close`.
            self._requests = threading.Condition()
            self._answering = 0
            self._closing = False
            super().__init__(*args, **kwargs)

        def begin_request(self) -> bool:
            with self._requests:
                if self._closing:
                    return False
                self._answering += 1
                return True

        def end_request(self) -> None:
            with self._requests:
                self._answering -= 1
                self._requests.notify_all()

        def server_bind(self) -> None:
            super().server_bind()
            stat = os.stat(self.server_address)
            self.bound_ident = (stat.st_dev, stat.st_ino)

        def server_close(self) -> None:
            try:
                if self.bound_ident is not None:
                    # Stat and unlink while the server still holds the bound
                    # socket, before `super().server_close()` releases it — once
                    # released, the inode could be recycled and this check would
                    # no longer mean what it says.
                    try:
                        stat = os.stat(socket_path)
                        if (stat.st_dev, stat.st_ino) == self.bound_ident:
                            os.unlink(socket_path)
                    except FileNotFoundError:
                        pass
                super().server_close()
                with self._requests:
                    self._closing = True
                    self._requests.wait_for(lambda: self._answering == 0)
            finally:
                on_close()

    socket_path.parent.mkdir(parents=True, exist_ok=True)
    # No unlink here: check_socket_path already refused an existing one, and if
    # a socket appears in the race window, bind() fails loudly — never clean up.
    return Server(str(socket_path), Handler)


def initial_selection(config: ScienceConfig, read_context: ReadContext, project: str | None):
    """The session's selection at open: the launcher's
    `--project`, by name or address, else the configuration's `default_project`,
    else none."""
    if project is None:
        return config.default_project
    from science.coordination import resolve_project_ref

    return resolve_project_ref(read_context, project)


def serve(config: ScienceConfig, socket_path: Path, declarations=None, handlers=None, stderr=None, project=None):
    """`declarations`/`handlers` default to the production tree; tests inject
    their synthetic set here — production code never imports test modules."""
    from science.session import open_session

    if declarations is None:
        from science.loader import production_tree, resolve_handlers

        declarations = production_tree()
        handlers = resolve_handlers(declarations)
    # Every pre-session refusal happens before the session exists; after it
    # is opened, any constructor failure closes it before propagating.
    check_socket_path(socket_path)
    read_context = ReadContext.open(config)
    selection = initial_selection(config, read_context, project)
    session = open_session(config, project=selection)
    try:
        report_findings(session.findings, reported_by=session.session_id,
                        stream=sys.stderr if stderr is None else stderr)
        dispatcher = Dispatcher(declarations, handlers, read_context,
                                session=session, selection=selection)
        writer = {
            "version": 1,
            "actor": session.actor,
            "configuration_sha256": config.attended_configuration_sha256,
            "world_id": session.world_id,
            "write_corpus_id": session.corpus_id,
            "write_root": str(session.corpus_root),
            "operations_root": str(session.operations_root),
            "store_id": session.store_id,
            "profile_pins": {
                "science_contract": "science:" + config.profile.base_contract_identity,
                "domains": {ns: f"{ns}:{identity}" for ns, identity in config.profile.activated_contracts.items()},
            },
        }
        return service_server(dispatcher, socket_path, on_close=session.close, writer=writer)
    except BaseException:
        session.close()
        raise
