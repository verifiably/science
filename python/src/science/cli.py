"""The science CLI: sessionless reads, service-routed writes."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import socket
import sys
import time
from dataclasses import dataclass, replace
from pathlib import Path

from science.config import ReadContext, load_config, resolve_config_path
from science.dispatch import Dispatcher
from science.loader import production_tree, resolve_handlers
from science.path_inputs import resolve_caller_paths
from science.pretty import COLOR_CHOICES, Presentation, color_enabled, envelope_text, render_pretty, restyle_text
from science.refusal import (
    INVOCATION_ID_RE, SESSION_ACTOR_RE, WORLD_READ_ERRORS, Refusal, Refused, envelope, kernel_refusal, mint_token,
)
from science.report import serialize_block
from science.run_endpoint.handle import Handle
from science.schema import Declaration, DeclarationError
from science.serve import FENCED_WRITES
from science.stop import stop_signals_exit, stop_signals_held

EXIT_OK, EXIT_INTERNAL, EXIT_USAGE, EXIT_REFUSED = 0, 1, 2, 3


_LAUNCHER_PROJECT_HELP = "Open the session under this project, by name or coord: address."


# A declared input named for a shared CLI vocabulary option takes the
# vocabulary's short names too, so the generated surface is the shared option
# See tools/cli.toml for the parser inventory.
_VOCABULARY_ALIASES = {"limit": ("-n",)}
_WORKFLOW_ENV_COMMANDS = frozenset({"derive", "run", "verify"})
# A read whose directory input the attended CLI may write instead: exactly one of the two is given. The option is
# no declared input, so MCP, run handles and cursors never carry it.
_WRITABLE_INPUTS = {"reservation-statement": "check"}
_DETACHED_READS = frozenset({"record", "project-show", "status", "reservation-statement"})


def _add_command(
    subparsers: argparse._SubParsersAction,
    decl: Declaration,
    common: argparse.ArgumentParser,
    name: str | None = None,
) -> None:
    parser = subparsers.add_parser(name or decl.name, help=decl.purpose, parents=[common])
    parser.set_defaults(command=decl.name)
    for spec in decl.inputs:
        kwargs: dict[str, object] = {
            "dest": spec.name,
            "help": spec.doc,
            "required": spec.required,
        }
        match spec.type:
            case "int":
                kwargs["type"] = int
            case "bool":
                kwargs["action"] = argparse.BooleanOptionalAction
            case "enum":
                kwargs["choices"] = spec.choices
            case "list-of-string":
                kwargs["action"] = "append"
        target = parser
        if _WRITABLE_INPUTS.get(decl.name) == spec.name:
            kwargs["required"] = False
            target = parser.add_mutually_exclusive_group(required=True)
            target.add_argument("--write", dest="write_directory", type=Path,
                                help="Directory whose files to replace; attended CLI only.")
        target.add_argument("--" + spec.name.replace("_", "-"), *_VOCABULARY_ALIASES.get(spec.name, ()), **kwargs)

    if decl.name in _WORKFLOW_ENV_COMMANDS:
        parser.add_argument(
            "--workflow-project",
            dest="workflow_project",
            type=Path,
            help="Local workflow project directory (pyproject.toml + uv.lock) to prepare into a workflow environment before dispatch.",
        )

    if decl.selects:
        parser.add_argument(
            "--project", dest="project",
            help="Read through this project, by name or coord: address, for this invocation only.",
        )
    if decl.name in FENCED_WRITES:
        parser.add_argument("--expect-writer", help="Refuse unless this attended actor is serving.")
    if decl.name in _DETACHED_READS:
        parser.add_argument("--detached", action="store_true", help="Read without settling pending transactions.")


def _presentation_options() -> argparse.ArgumentParser:
    """`--pretty` and `--color`, accepted before and after a command. Their defaults are
    suppressed so an absent option after the command keeps the one given before it."""
    shown = argparse.ArgumentParser(add_help=False, argument_default=argparse.SUPPRESS)
    shown.add_argument("--pretty", action="store_true",
                       help="Print text for a person: the whole report laid out for the terminal, and a "
                            "readable line in place of the JSON envelope.")
    shown.add_argument("--color", choices=COLOR_CHOICES, metavar="WHEN",
                       help="Colour pretty output: auto, always or never (default: SCIENCE_COLOR, then never).")
    return shown


def _command_options() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False, parents=[_presentation_options()])
    common.add_argument("--config", type=Path)
    common.add_argument("--invocation-id", dest="invocation_id")
    common.add_argument("--continue", dest="cursor")
    return common


# Attended, detached reads that install verified held bytes in a fresh local directory.
_LOCAL_EXPORTS = frozenset({"export-run", "export-dataset"})
# Sessionless work on resumable acquisition sets, outside any world.
_LOCAL_ACQUISITION = frozenset({"acquire-start", "acquire-resume", "acquire-status", "acquire-check", "acquire-export"})


def build_parser(decls) -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="science", parents=[_presentation_options()])
    parser.add_argument("-V", "--version", action="version", version="science 0.1.0")
    common = _command_options()
    subparsers = parser.add_subparsers(dest="command", required=True, metavar="<command>")
    from science.acquisition.operator import add_local_parsers
    acquire = subparsers.add_parser("acquire", help="Retrieve and accept acquisition sets")
    verbs = acquire.add_subparsers(required=True, metavar="<operation>")
    add_local_parsers(verbs)
    for decl in decls:
        if decl.name in {"acquire-seal", "acquire-import"}:
            _add_command(verbs, decl, common, decl.name.removeprefix("acquire-"))
        else:
            _add_command(subparsers, decl, common)
    export = subparsers.add_parser(
        "export-run", help="Export all held targets of a production run to a new local directory",
        parents=[_presentation_options()],
    )
    selector = export.add_mutually_exclusive_group(required=True)
    selector.add_argument("--run", help="Production run reference.")
    selector.add_argument("--dataset", help="Derived dataset reference with one producing run.")
    export.add_argument("--to", type=Path, required=True, help="New external directory with an existing parent.")
    export.add_argument("--config", type=Path)
    export_dataset = subparsers.add_parser(
        "export-dataset", help="Export one held dataset tree to a new local directory",
        parents=[_presentation_options()],
    )
    export_dataset.add_argument("--dataset", required=True, help="Dataset declaring one held tree resource.")
    export_dataset.add_argument("--to", type=Path, required=True, help="New external directory with an existing parent.")
    export_dataset.add_argument("--config", type=Path)
    subparsers.add_parser(
        "build", help="Check the command declarations, prompts and authored skills, writing nothing"
    )
    epoch = subparsers.add_parser("epoch", help="Publish an epoch over the session's corpora, or report the current one")
    epoch.add_argument("--config", type=Path)
    serve_parser = subparsers.add_parser("serve", help="Serve an attended session or launch a supervised run")
    serve_parser.add_argument("--run", type=Path)
    serve_parser.add_argument("--config", type=Path)
    serve_parser.add_argument("--project", help=_LAUNCHER_PROJECT_HELP)
    writer = subparsers.add_parser("writer", help="Inspect an attended writer and its durable write evidence")
    writer_commands = writer.add_subparsers(dest="writer_command", required=True)
    writer_status = writer_commands.add_parser("status", help="Identify the writer serving the configured socket")
    writer_status.add_argument("--config", type=Path, required=True)
    writer_evidence = writer_commands.add_parser(
        "evidence", help="Verify the prior writer's evidence for an invocation or record",
    )
    writer_evidence.add_argument("--config", type=Path, required=True)
    writer_evidence.add_argument("--actor", required=True)
    lookup = writer_evidence.add_mutually_exclusive_group(required=True)
    lookup.add_argument("--invocation-id")
    lookup.add_argument("--record")
    writer_evidence.add_argument("--before-heads-sha256")
    mcp = subparsers.add_parser("mcp", help="Serve commands over MCP on stdio or bridge to a run endpoint")
    mcp.add_argument("mode", choices=["serve", "bridge"])
    mcp.add_argument("--config", type=Path)
    mcp.add_argument("--project", help=_LAUNCHER_PROJECT_HELP)
    adapters = subparsers.add_parser(
        "adapters", help="Generate the harness plugin from the command prompts and authored skills"
    )
    adapters.add_argument("mode", choices=["build"])
    adapters.add_argument(
        "--out",
        type=Path,
        help="directory to build into (default: the repository's adapters/claude-code)",
    )
    subparsers.add_parser("help", help="Print a command's help").add_argument(
        "words", nargs="*"
    )
    return parser


def _json_line(value: dict[str, object]) -> None:
    sys.stderr.write(json.dumps(value, sort_keys=True, separators=(",", ":")) + "\n")


@dataclass(frozen=True)
class _Shown:
    """Pretty output was asked for: how stdout and stderr are each shown."""
    out: Presentation
    err: Presentation


def _shown(parser: argparse.ArgumentParser, namespace: argparse.Namespace, declarations) -> _Shown | None:
    """The presentation `--pretty` selects, or None for the protocol's report and envelope.
    `--color` alone decorates nothing: protocol output keeps its bytes."""
    pretty = getattr(namespace, "pretty", False)
    flag = getattr(namespace, "color", None)
    if not pretty and flag is None:
        return None
    if namespace.command not in {decl.name for decl in declarations} | _LOCAL_EXPORTS:
        parser.error(f"--pretty and --color apply to commands that print a report; "
                     f"{namespace.command} prints its own output")
    if not pretty:
        return None
    try:
        out = color_enabled(flag, os.environ, isatty=sys.stdout.isatty())
        err = color_enabled(flag, os.environ, isatty=sys.stderr.isatty())
    except ValueError as error:
        parser.error(str(error))
    width = shutil.get_terminal_size((100, 0)).columns if sys.stdout.isatty() else 100
    truecolor = os.environ.get("COLORTERM") in ("truecolor", "24bit")
    return _Shown(Presentation(width, out, truecolor), Presentation(width, err, truecolor))


def _envelope(payload: dict[str, object], shown: _Shown | None, *, acted: bool = False) -> None:
    """The invocation envelope on stderr: the protocol's JSON line, or under `--pretty` a
    readable one, which names a successful invocation only when it `acted`."""
    if shown is None:
        _json_line(payload)
    else:
        sys.stderr.write(envelope_text(payload, shown.err, show_invocation=acted))


def _report_text(report, shown: _Shown | None) -> str:
    if shown is None:
        return "".join(serialize_block(block) for block in report)
    return render_pretty(report, shown.out)


def _bind_invocation_id(value: object) -> str:
    if type(value) is str and INVOCATION_ID_RE.fullmatch(value) is not None:
        return value
    invocation_id = mint_token()
    if value is not None:
        raise Refused(
            Refusal("invalid-input", "invocation_id outside its grammar"),
            invocation_id,
        )
    return invocation_id


_SELECTION_QUERY = b'{"query":"selection"}\n'
_SELECTION_TIMEOUT_SECONDS = 5


def _ambient_selection(config):
    """the live session's selection, asked
    over the service socket, and the configuration's `default_project` only
    when no session is live. A live session's null is the answer. Any failure
    but "nothing listens" propagates: a live session this read could not ask
    is not an absent one."""
    from beliefs.coordination import CoordinationAddress

    from science.serve import MAX_SOCKET_PATH_BYTES

    if config.coordination is None:
        return None  # no resolver: nothing can be selected
    path = str(config.service_socket)
    if len(path.encode()) > MAX_SOCKET_PATH_BYTES:
        return config.default_project  # no launcher can bind it, so none is live
    try:
        deadline = time.monotonic() + _SELECTION_TIMEOUT_SECONDS
        with socket.socket(socket.AF_UNIX) as connection:
            connection.settimeout(max(0, deadline - time.monotonic()))
            connection.connect(path)
            connection.settimeout(max(0, deadline - time.monotonic()))
            connection.sendall(_SELECTION_QUERY)
            response = bytearray()
            while True:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise TimeoutError("the selection query deadline expired")
                connection.settimeout(remaining)
                chunk = connection.recv(4096)
                response.extend(chunk)
                if not chunk or b"\n" in chunk:
                    break
            reply = json.loads(response.partition(b"\n")[0].decode())
    except (FileNotFoundError, ConnectionRefusedError):
        return config.default_project
    if type(reply) is not dict or set(reply) != {"project"}:
        raise RuntimeError("the live session did not answer the selection query")
    if reply["project"] is None:
        return None
    address = CoordinationAddress.parse(reply["project"])
    if address.local is not None or address.revision is not None:
        raise RuntimeError("the live session answered with something other than a project address")
    return address


def main(argv: list[str] | None = None) -> int:
    invocation_id = None
    prepared_environment: str | None = None
    shown: _Shown | None = None
    try:
        declarations = production_tree()
        parser = build_parser(declarations)
        namespace = parser.parse_args(argv)
        if namespace.command == "help":
            build_parser(declarations).parse_args([*namespace.words, "--help"])
            return EXIT_OK
        requested = _shown(parser, namespace, declarations)
        handle = Handle.from_env(os.environ, config=getattr(namespace, "config", None))
        if requested is not None and handle is not None:
            raise Refused(Refusal("handle-mode", "--pretty is unavailable in handle mode"))
        shown = requested
        if namespace.command in _LOCAL_EXPORTS:
            invocation_id = mint_token()
            if handle is not None:
                raise Refused(Refusal("handle-mode", f"{namespace.command} is unavailable in handle mode"))
            cfg = load_config(resolve_config_path(namespace.config))
            with stop_signals_exit():
                ctx = ReadContext.open_detached(cfg)
                if namespace.command == "export-run":
                    from science.commands.export_run import export

                    report = export(ctx, run=namespace.run, dataset=namespace.dataset, destination=namespace.to)
                else:
                    from science.commands.export_dataset import export as export_dataset

                    report = export_dataset(ctx, dataset=namespace.dataset, destination=namespace.to)
            sys.stdout.write(_report_text(report, shown))
            _envelope({"invocation_id": invocation_id}, shown, acted=True)
            return EXIT_OK
        if namespace.command in _LOCAL_ACQUISITION:
            if handle is not None:
                raise Refused(Refusal("handle-mode", "Local acquisition work is unavailable in handle mode"))
            from science.acquisition.operator import operate
            try:
                with stop_signals_exit(ignore_hangup_once_stopping=True):
                    operate(namespace)
            except KeyboardInterrupt:
                # The run has already said what is left; a traceback would bury it.
                raise SystemExit(128 + signal.SIGINT) from None
            return EXIT_OK
        if namespace.command == "mcp" and namespace.mode == "bridge":
            if handle is None:
                raise Refused(Refusal("handle-incomplete", "The MCP bridge requires both handle paths"))
            if namespace.project is not None:
                raise Refused(Refusal("handle-mode", "The supervisor selects the run project"))
            from science.mcp import bridge

            with stop_signals_exit():
                bridge(handle)
            return EXIT_OK
        if namespace.command in {"mcp", "adapters", "build", "serve", "epoch", "writer"}:
            if handle is not None:
                raise Refused(Refusal("handle-mode", f"{namespace.command} is unavailable in handle mode"))
            return _framework_verb(namespace, declarations)
        invocation_id = _bind_invocation_id(namespace.invocation_id)
        namespace.invocation_id = invocation_id
        declaration = next(decl for decl in declarations if decl.name == namespace.command)
        if shown is not None and any(spec.name == "full" for spec in declaration.inputs):
            # A person gets the overview unless they ask for everything; its rows are names alone.
            if getattr(namespace, "full", None) is None:
                namespace.full = False
            shown = replace(shown, out=replace(shown.out, identifiers=namespace.full))
        # A read prints whole under --pretty; a write's report stays paged, so its cursor stays usable.
        if shown is not None and namespace.cursor is not None and declaration.write_class.kind == "read-only":
            raise Refused(
                Refusal("invalid-input", "--pretty prints the whole report and does not combine with --continue"),
                invocation_id,
            )
        inputs = {
            spec.name: value
            for spec in declaration.inputs
            if (value := getattr(namespace, spec.name)) is not None
        }
        workflow_project = getattr(namespace, "workflow_project", None)
        prepared_config = None
        if workflow_project is not None:
            if handle is not None:
                raise Refused(
                    Refusal("handle-mode", "--workflow-project is unavailable in handle mode"),
                    invocation_id,
                )
            if namespace.command not in _WORKFLOW_ENV_COMMANDS:
                raise Refused(
                    Refusal("invalid-input", f"{namespace.command} does not accept --workflow-project"),
                    invocation_id,
                )
            if "workflow_environment" in inputs:
                raise Refused(
                    Refusal("invalid-input", "--workflow-project and --workflow-environment are mutually exclusive"),
                    invocation_id,
                )
            if namespace.cursor is not None:
                raise Refused(
                    Refusal(
                        "invalid-input",
                        "--workflow-project cannot be used with --continue; pass --workflow-environment <key> instead",
                    ),
                    invocation_id,
                )
            from science.workflow_environment import prepare_environment

            prepared_config = load_config(resolve_config_path(namespace.config))
            prepared_environment = prepare_environment(workflow_project, prepared_config.operations_root)
            inputs["workflow_environment"] = prepared_environment
        if getattr(namespace, "write_directory", None) is not None:
            return _write_files(namespace, inputs, handle, invocation_id, shown)
        project = getattr(namespace, "project", None)
        detached = getattr(namespace, "detached", False)
        if handle is not None:
            if detached or getattr(namespace, "expect_writer", None) is not None:
                raise Refused(Refusal("handle-mode", "attended recovery options are unavailable in handle mode"))
            dispatcher = handle
        elif declaration.write_class.kind != "read-only":
            return _via_service(
                namespace,
                declaration,
                inputs,
                prepared_environment=prepared_environment,
                config=prepared_config,
                shown=shown,
            )
        else:
            inputs = _from_caller(declaration, inputs)
            if detached:
                _require_detached_inputs(namespace, inputs, project, invocation_id)
            config = load_config(resolve_config_path(namespace.config))
            if namespace.command in {"heads", "log"}:
                # These handlers inspect the configured chains themselves. Opening
                # an attended world here would settle the pending evidence first.
                ctx = ReadContext(world=None, config=config)
                selection = None
            elif detached:
                ctx = ReadContext.open_detached(config)
                selection = None
            else:
                ctx = ReadContext.open(config)
                selection = None if project is not None else _ambient_selection(config)
            dispatcher = Dispatcher(declarations, resolve_handlers(declarations), ctx, selection=selection)
        presentation: dict[str, object] = {}
        if shown is not None:
            presentation["pretty"] = shown.out
        elif handle is None and sys.stdout.isatty():
            presentation["terminal_width"] = shutil.get_terminal_size((100, 0)).columns
        output = dispatcher.invoke(
            namespace.command,
            inputs,
            invocation_id=invocation_id,
            cursor=namespace.cursor,
            project=project,
            **presentation,
        )
        sys.stdout.write(output.text if output.terminal_text is None else output.terminal_text)
        meta = output.metadata()
        if prepared_environment is not None:
            meta["workflow_environment"] = prepared_environment
        _envelope(meta, shown)
        return EXIT_OK
    except Refused as error:
        payload: dict[str, object] = {"refusal": envelope(error.refusal)}
        bound_id = error.invocation_id or invocation_id
        if bound_id is not None:
            payload["invocation_id"] = bound_id
        if prepared_environment is not None:
            payload["workflow_environment"] = prepared_environment
        _envelope(payload, shown)
        return EXIT_REFUSED
    except DeclarationError as error:
        refusal = Refusal(
            "invalid-input",
            str(error),
            {"path": str(error.path), "field": error.field, "reason": error.reason},
        )
        payload = {"refusal": envelope(refusal)}
        if invocation_id is not None:
            payload["invocation_id"] = invocation_id
        _envelope(payload, shown)
        return EXIT_REFUSED
    except Exception:  # noqa: BLE001 -- CLI last resort
        payload = {"error": {"code": "internal-error", "message": "Internal error"}}
        if invocation_id is not None:
            payload["invocation_id"] = invocation_id
        if prepared_environment is not None:
            payload["workflow_environment"] = prepared_environment
        _envelope(payload, shown)
        return EXIT_INTERNAL


def _framework_verb(namespace, declarations: tuple[Declaration, ...]) -> int:
    if namespace.command == "writer":
        config = load_config(namespace.config)
        if namespace.writer_command == "status":
            result = _query_writer(config)
        else:
            from science.attended_recovery import read_attended_evidence

            result = read_attended_evidence(
                config, actor=namespace.actor, invocation_id=namespace.invocation_id,
                record_id=namespace.record, before_heads_sha256=namespace.before_heads_sha256,
            )
        sys.stdout.write(json.dumps(result, sort_keys=True, separators=(",", ":")) + "\n")
        return EXIT_OK
    if namespace.command == "mcp":
        from science.mcp import serve

        with stop_signals_exit():
            serve(resolve_config_path(namespace.config), project=namespace.project)
        return EXIT_OK
    if namespace.command == "build":
        from science.adapters import preflight_build
        from science.loader import COMMANDS_ROOT, REPO_ROOT

        preflight_build(declarations, COMMANDS_ROOT, REPO_ROOT / "skills")
        sys.stdout.write(f"ok: {len(declarations)} command(s)\n")
        return EXIT_OK
    if namespace.command == "serve":
        if namespace.run is not None:
            if namespace.config is not None or namespace.project is not None or "SCIENCE_CONFIG" in os.environ:
                raise Refused(Refusal("invalid-input", "Run startup takes its configuration and project from the launch file"))
            from science.run_endpoint.launch import read_launch
            from science.run_endpoint.service import serve_run

            return serve_run(read_launch(namespace.run))
        from science.serve import serve as build_server

        config = load_config(resolve_config_path(namespace.config))
        server = None
        with stop_signals_exit(), stop_signals_held() as release:
            try:
                server = build_server(config, config.service_socket, project=namespace.project)
                release()
                server.serve_forever()
            finally:
                if server is not None:
                    with stop_signals_held():
                        server.server_close()
        return EXIT_OK
    if namespace.command == "adapters":
        from science.adapters import build_adapter
        from science.loader import COMMANDS_ROOT, REPO_ROOT

        build_adapter(
            declarations,
            COMMANDS_ROOT,
            REPO_ROOT / "skills",
            namespace.out or REPO_ROOT / "adapters" / "claude-code",
        )
        return EXIT_OK
    if namespace.command == "epoch":
        from science.world_belief import publish_session_epoch

        published = publish_session_epoch(load_config(resolve_config_path(namespace.config)))
        sys.stdout.write(f"{published.state}: {published.packaging_identity}\n")
        sys.stdout.writelines(f"  {corpus_id} {state}\n" for corpus_id, state in published.coverage)
        return EXIT_OK
    raise NotImplementedError(f"{namespace.command} arrives in a later task")


def _from_caller(declaration: Declaration, inputs: dict[str, object]) -> dict[str, object]:
    return resolve_caller_paths(declaration.name, inputs)


def _require_detached_inputs(
    namespace,
    inputs: dict[str, object],
    project: str | None,
    invocation_id: str | None = None,
) -> None:
    if namespace.config is None:
        raise Refused(Refusal("invalid-input", "detached reads require --config"), invocation_id)
    if namespace.command == "project-show" and project is None:
        raise Refused(Refusal("invalid-input", "detached project-show requires --project"), invocation_id)
    if (namespace.command == "reservation-statement"
            and getattr(namespace, "write_directory", None) is None
            and inputs.get("as_of") is None
            and project is None):
        raise Refused(Refusal(
            "invalid-input",
            "detached current-head reservation-statement --check requires --project",
        ), invocation_id)


def _write_files(namespace, inputs: dict[str, object], handle, invocation_id: str, shown: _Shown | None) -> int:
    """`reservation-statement --write`: render in this process and replace the two files."""
    if handle is not None:
        raise Refused(Refusal("handle-mode", "--write is unavailable in handle mode"), invocation_id)
    checked = sorted({"block_on", "all_considered"} & set(inputs))
    if namespace.cursor is not None or checked:
        refused = ", ".join("--" + name.replace("_", "-") for name in (*checked, *(("continue",) if namespace.cursor else ())))
        raise Refused(Refusal("invalid-input", f"--write does not combine with {refused}"), invocation_id)
    detached = getattr(namespace, "detached", False)
    if detached:
        _require_detached_inputs(namespace, inputs, namespace.project, invocation_id)
    from science.commands.reservation_statement import write
    from science.coordination import resolve_project_ref

    config = load_config(resolve_config_path(namespace.config))
    ctx = ReadContext.open_detached(config) if detached else ReadContext.open(config)
    if namespace.project is not None:
        selection = resolve_project_ref(ctx, namespace.project)
    elif detached:
        selection = None
    else:
        selection = _ambient_selection(config)
    try:
        result = write(replace(ctx, selection=selection), directory=namespace.write_directory.absolute(), **inputs)
    except WORLD_READ_ERRORS as caught:
        raise Refused(kernel_refusal(caught), invocation_id) from caught
    sys.stdout.write(_report_text(result.report, shown))
    _envelope({"invocation_id": invocation_id, "data": result.data}, shown, acted=True)
    return EXIT_OK


def _via_service(
    namespace,
    declaration: Declaration,
    inputs: dict[str, object],
    *,
    prepared_environment: str | None = None,
    config=None,
    shown: _Shown | None = None,
) -> int:
    """Any write-class command goes over the service socket, preserving the
    read path's public wire: text on stdout, one JSON line on stderr. The reply
    carries the report as text, not blocks, so `--pretty` keeps its layout and
    only mutes its identifiers."""
    invocation_id = namespace.invocation_id or mint_token()
    inputs = _from_caller(declaration, inputs)

    def _meta(payload: dict[str, object]) -> dict[str, object]:
        if prepared_environment is not None:
            payload["workflow_environment"] = prepared_environment
        return payload

    try:
        resolved_config = config if config is not None else load_config(resolve_config_path(namespace.config))
        request = {
            "command": declaration.name,
            "inputs": inputs,
            "invocation_id": invocation_id,
            "cursor": namespace.cursor,
        }
        expected = getattr(namespace, "expect_writer", None)
        if expected is not None:
            request["expected_writer"] = expected
        with socket.socket(socket.AF_UNIX) as connection:
            connection.connect(str(resolved_config.service_socket))
            connection.sendall(json.dumps(request).encode() + b"\n")
            reply = json.loads(connection.makefile().readline())
    except (FileNotFoundError, ConnectionRefusedError):
        refusal = Refusal("permit-exceeded",
                          "no writer service; start one with: science serve")
        _envelope(_meta({"invocation_id": invocation_id, "refusal": envelope(refusal)}), shown)
        return EXIT_REFUSED
    except Refused as error:
        _envelope(_meta({"invocation_id": error.invocation_id or invocation_id,
                         "refusal": envelope(error.refusal)}), shown)
        return EXIT_REFUSED
    if reply["ok"]:
        sys.stdout.write(reply["text"] if shown is None else restyle_text(reply["text"], shown.out))
        _envelope(_meta({"invocation_id": reply["invocation_id"]}), shown, acted=True)
        return EXIT_OK
    _envelope(_meta({"invocation_id": reply.get("invocation_id", invocation_id),
                     "refusal": reply["refusal"]}), shown)
    return EXIT_REFUSED


def _query_writer(config) -> dict:
    try:
        with socket.socket(socket.AF_UNIX) as connection:
            connection.settimeout(_SELECTION_TIMEOUT_SECONDS)
            connection.connect(str(config.service_socket))
            connection.sendall(b'{"query":"writer"}\n')
            with connection.makefile("rb") as stream:
                reply = json.loads(stream.readline(65536))
    except (OSError, ValueError) as error:
        raise Refused(Refusal("read-unavailable", f"cannot read the serving writer: {error}")) from error
    required = {"version", "actor", "world_id", "write_corpus_id", "write_root",
                "operations_root", "store_id", "profile_pins", "configuration_sha256"}
    if (type(reply) is not dict or set(reply) != required or reply["version"] != 1
            or type(reply["actor"]) is not str or not SESSION_ACTOR_RE.fullmatch(reply["actor"])
            or any(type(reply[key]) is not str for key in ("world_id", "write_corpus_id", "write_root", "operations_root"))
            or (reply["store_id"] is not None and type(reply["store_id"]) is not str)
            or type(reply["configuration_sha256"]) is not str
            or type(reply["profile_pins"]) is not dict):
        raise Refused(Refusal("read-unavailable", "the socket did not return a valid attended writer"))
    if reply["configuration_sha256"] != config.attended_configuration_sha256:
        raise Refused(Refusal("writer-mismatch", "the serving writer loaded a different configuration"))
    return reply


if __name__ == "__main__":
    raise SystemExit(main())
