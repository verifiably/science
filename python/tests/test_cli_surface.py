"""science's parser surface equals its rows in tools/cli.toml; help, version, and usage
errors follow the CLI vocabulary. science is a protocol CLI: its envelope and exit-3
refusals are covered by test_cli.py and are not under the general output contract."""
import importlib.util
import io
import os
import tempfile
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from helpers.world import write_cli_config
from science.cli import build_parser, main, production_tree

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("cli_surface", ROOT / "tools" / "cli_surface.py")
cli_surface = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cli_surface)
TABLE = ROOT / "tools" / "cli.toml"
COMMANDS = sorted(row[1] for row in cli_surface.table_rows(TABLE, "science") if row[0] == "command")


def run(*args):
    with tempfile.TemporaryDirectory() as home:
        return subprocess.run([sys.executable, "-m", "science.cli", *args], capture_output=True, text=True,
                              env={"PATH": os.environ["PATH"], "HOME": home, "PYTHONDONTWRITEBYTECODE": "1"})


def invoke(capsys, *args):
    """`main` in-process: help, `-V` and usage errors leave through argparse's SystemExit.
    A spawned interpreter costs about a second under a loaded xdist run, so only
    `test_version`'s `--version` spelling pays for one, to keep the module entry point covered."""
    capsys.readouterr()
    try:
        code = main(list(args))
    except SystemExit as exit:
        code = exit.code
    out = capsys.readouterr()
    return SimpleNamespace(returncode=code, stdout=out.out, stderr=out.err)


def test_surface_equals_table():
    # Science is an automation CLI: its colour option is a declared row, never implied.
    live = cli_surface.argparse_rows(build_parser(production_tree()), tier="automation")
    assert cli_surface.diff(live, cli_surface.table_rows(TABLE, "science")) == []


@pytest.mark.parametrize("path", [()] + COMMANDS, ids=lambda p: " ".join(p) or "root")
def test_help_on_every_command(path, capsys):
    for flag in ("--help", "-h"):
        out = invoke(capsys, *path, flag)
        assert (out.returncode, out.stderr) == (0, "") and out.stdout, (path, flag)
    if path:
        assert invoke(capsys, "help", *path).stdout == invoke(capsys, *path, "--help").stdout


def test_version(capsys):
    long = run("--version")
    short = invoke(capsys, "-V")
    assert (long.returncode, long.stderr) == (0, "") and long.stdout.startswith("science ")
    assert (short.returncode, short.stderr, short.stdout) == (0, "", long.stdout)


@pytest.mark.parametrize("args", [["bogus"], ["status", "--bogus"], ["mcp"], ["help", "bogus"]])
def test_usage_error_exits_two(args, capsys):
    out = invoke(capsys, *args)
    assert out.returncode == 2 and out.stdout == "" and out.stderr.strip()
    assert len(out.stderr.strip().splitlines()) <= 2


def test_enum_baselines_cover_every_enum_row(certified_work, monkeypatch, capsys):
    cfg = str(write_cli_config(certified_work))
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(b"")))
    baselines = {
        (("mcp",), "mode"): ["mcp", "serve", "--config", cfg],          # serve returns at stdin EOF
        (("adapters",), "mode"): ["adapters", "build", "--out", str(certified_work / "adapters")],  # a real build, into the fixture; adapters takes no --config
    }
    table = {(row[1], row[3]) for row in cli_surface.table_rows(TABLE, "science") if row[0] == "arg" and "enum" in row}
    assert set(baselines) == table, "every enum row needs a baseline"
    for (path, _), argv in baselines.items():
        assert main(argv) == 0, argv
        bad = list(argv); bad[len(path)] = "__not_in_set__"
        out = invoke(capsys, *bad)
        assert out.returncode == 2 and "mode" in out.stderr and "__not_in_set__" in out.stderr, bad


def test_native_spec_inputs_and_belief_key_parse_with_required_repeating_fields():
    parser = build_parser(production_tree())
    base = ["spec", "--target", "proposition:p1", "--dataset", "dataset:d1", "--estimand", "estimand.json",
            "--standing", "empirical", "--evidence-mode", "observation", "--rule-procedures", "rule=procedure:p1",
            "--method", "fit", "--assumptions", "iid", "--falsification", "null", "--interpretation-rule", "rule",
            "--equivalence-rule", "equivalence"]
    namespace = parser.parse_args(base + ["--rule-procedures", "equivalence=procedure:p2",
                                        "--registers", "register:a", "--registers", "register:b"])
    assert namespace.estimand == "estimand.json"
    assert namespace.rule_procedures == ["rule=procedure:p1", "equivalence=procedure:p2"]
    assert namespace.registers == ["register:a", "register:b"]
    for flag in ("--estimand", "--standing", "--evidence-mode", "--rule-procedures"):
        missing = base.copy()
        index = missing.index(flag)
        del missing[index:index+2]
        with pytest.raises(SystemExit) as caught:
            parser.parse_args(missing)
        assert caught.value.code == 2
    for mode in ("observation", "annotation", "simulation", "derivation", "literature-extraction"):
        args = base.copy()
        args[args.index("--evidence-mode") + 1] = mode
        assert parser.parse_args(args).evidence_mode == mode
    assert parser.parse_args(["belief", "--proposition", "proposition:p1", "--key", "target-key"]).key == "target-key"


def test_source_coreference_requires_addresses_stance_and_grounds():
    parser = build_parser(production_tree())
    args = ["source-coreference", "--left", "source:left", "--right", "source:right",
            "--stance", "same", "--grounds", "Publisher and index agree"]
    assert parser.parse_args(args).stance == "same"
    assert parser.parse_args([*args[:6], "distinct", *args[7:]]).stance == "distinct"
    for index in (1, 3, 5, 7):
        with pytest.raises(SystemExit) as caught:
            parser.parse_args(args[:index] + args[index + 2:])
        assert caught.value.code == 2


def test_acquire_requires_a_subcommand_and_confines_plan_to_start():
    import pytest
    from science.cli import build_parser
    from science.loader import production_tree
    parser = build_parser(production_tree())
    for args in (["acquire"], ["acquire", "--plan", "f", "resume", "--set", "x"]):
        with pytest.raises(SystemExit):
            parser.parse_args(args)
    assert parser.parse_args(["acquire", "seal", "--set", "x"]).command == "acquire-seal"
    exported = parser.parse_args(["acquire", "export", "--set", "x", "--to", "out"])
    assert (exported.command, exported.allow_missing) == ("acquire-export", False)
    for args in (["acquire", "export", "--set", "x"], ["acquire", "export", "--to", "out"]):
        with pytest.raises(SystemExit):
            parser.parse_args(args)
    assert parser.parse_args(["acquire", "status", "--set", "x"]).files is False
    limits = parser.parse_args(["acquire", "start", "--plan", "f", "--max-retry-seconds", "9", "--timeout-seconds", "5"])
    assert (limits.max_retry_seconds, limits.timeout_seconds) == (9, 5)


REPO_ROOT = Path(__file__).resolve().parents[2]


def test_no_command_copies_a_view():
    """S7: `reuse` is absent from the declarations, the parser, the MCP tools, the endpoint
    policy and the vocabulary; and only the ask commands mint a view, from their own inputs."""
    import ast
    import tomllib

    from science.cli import build_parser
    from science.loader import production_tree
    from science.mcp import tool_schema
    from science.run_endpoint import policy

    declarations = production_tree()
    names = {declaration.name for declaration in declarations}
    assert "reuse" not in names and {"views", "include"} <= names
    parser = build_parser(declarations)
    with pytest.raises(SystemExit):
        parser.parse_args(["reuse", "--source", "coord:" + "a" * 32])
    assert all(tool_schema(declaration)["name"] != "reuse" for declaration in declarations)
    assert "reuse" not in policy.ORDINARY | policy.CONFINED | policy.REFUSED
    assert {"views", "include"} <= policy.ORDINARY
    rows = tomllib.loads((REPO_ROOT / "tools" / "cli.toml").read_text())["cli"]["science"]["commands"]
    assert ["reuse"] not in [row["path"] for row in rows]
    commands = REPO_ROOT / "python" / "src" / "science" / "commands"
    minting = {}
    for module in sorted(commands.glob("*.py")):
        for call in ast.walk(ast.parse(module.read_text())):
            if (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                    and call.func.attr == "mint_coordination" and call.args
                    and isinstance(call.args[0], ast.Constant)):
                minting.setdefault(call.args[0].value, set()).add(module.stem)
    views_minted = {kind: modules for kind, modules in minting.items()
                    if kind in {"question", "hypothesis", "topic", "theme"}}
    assert views_minted == {"question": {"question"}, "hypothesis": {"hypothesis"}, "topic": {"topic"}}


def test_import_accepts_tree_name():
    parser = build_parser(production_tree())
    args = parser.parse_args(["acquire", "import", "--log", "log", "--members", "files",
                             "--journals", "journals", "--title", "test", "--locator", "accession:test",
                             "--tree-name", "provider"])
    assert args.tree_name == "provider"


def test_chain_belongs_to_belief_only_among_the_two_readers():
    parser = build_parser(production_tree())
    args = parser.parse_args(["belief", "--proposition", "proposition:x", "--chain", "trial"])
    assert args.chain == "trial"
    with pytest.raises(SystemExit):
        parser.parse_args(["record", "--address", "assessment:x", "--chain", "trial"])
