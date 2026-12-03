"""`--pretty` and `--color` at the CLI: opt-in text for a person; the default wire is untouched."""
from __future__ import annotations

import json
import re

import pytest

from helpers.world import write_cli_config


@pytest.fixture(autouse=True)
def _plain_environment(monkeypatch):
    for name in ("NO_COLOR", "SCIENCE_COLOR", "COLORTERM"):
        monkeypatch.delenv(name, raising=False)


def test_pretty_prints_the_report_for_a_person_before_or_after_the_command(certified_work, capsys):
    from science.cli import main

    cfg = str(write_cli_config(certified_work))
    assert main(["status", "--config", cfg, "--pretty"]) == 0
    after = capsys.readouterr()
    assert after.out.startswith("World status\n") and "## " not in after.out and "\x1b[" not in after.out
    assert after.err == ""

    assert main(["--pretty", "status", "--config", cfg]) == 0
    assert capsys.readouterr() == after


def test_the_default_report_and_envelope_ignore_the_new_options(certified_work, capsys, monkeypatch):
    from science.cli import main

    cfg = str(write_cli_config(certified_work))
    assert main(["status", "--config", cfg]) == 0
    default = capsys.readouterr()
    assert default.out.startswith("## World status\n")
    assert re.fullmatch(r'\{"invocation_id":"[0-9a-f]{32}"\}\n', default.err)

    monkeypatch.setenv("SCIENCE_COLOR", "sometimes")
    assert main(["status", "--config", cfg, "--color", "always"]) == 0
    colored = capsys.readouterr()
    assert colored.out == default.out
    assert re.fullmatch(r'\{"invocation_id":"[0-9a-f]{32}"\}\n', colored.err)


def test_color_paints_pretty_output_by_flag_and_by_setting(certified_work, capsys, monkeypatch):
    from science.cli import main

    cfg = str(write_cli_config(certified_work))
    assert main(["status", "--config", cfg, "--pretty", "--color", "always"]) == 0
    assert "\x1b[1mWorld status\x1b[0m\n" in capsys.readouterr().out

    monkeypatch.setenv("SCIENCE_COLOR", "always")
    assert main(["--color", "never", "status", "--config", cfg, "--pretty"]) == 0
    assert "\x1b[" not in capsys.readouterr().out
    assert main(["status", "--config", cfg, "--pretty"]) == 0
    assert "\x1b[1mWorld status\x1b[0m\n" in capsys.readouterr().out
    monkeypatch.setenv("NO_COLOR", "0")
    assert main(["status", "--config", cfg, "--pretty"]) == 0
    assert "\x1b[" not in capsys.readouterr().out


def test_an_unknown_color_setting_is_a_usage_error_under_pretty(certified_work, capsys, monkeypatch):
    from science.cli import main

    monkeypatch.setenv("SCIENCE_COLOR", "sometimes")
    with pytest.raises(SystemExit) as caught:
        main(["status", "--config", str(write_cli_config(certified_work)), "--pretty"])
    assert caught.value.code == 2
    assert "SCIENCE_COLOR" in capsys.readouterr().err


def test_a_refusal_under_pretty_is_a_sentence_not_a_json_line(capsys, monkeypatch):
    from science.cli import main

    monkeypatch.delenv("SCIENCE_CONFIG", raising=False)
    assert main(["status", "--pretty", "--invocation-id", "caller_id"]) == 3
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "refused (invalid-input): no --config and no SCIENCE_CONFIG\n  invocation caller_id\n"


def test_pretty_prints_the_whole_report_so_it_refuses_a_cursor(certified_work, capsys):
    from science.cli import main

    assert main(["status", "--config", str(write_cli_config(certified_work)), "--pretty",
                 "--invocation-id", "caller_id", "--continue", "scur1.garbage"]) == 3
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        "refused (invalid-input): --pretty prints the whole report and does not combine with --continue\n"
        "  invocation caller_id\n")


def test_a_write_keeps_its_cursor_under_pretty(certified_work, capsys):
    """A write's report stays canonical and paged under `--pretty`, so its next page stays reachable."""
    from science.cli import main

    assert main(["note", "--name", "n", "--body", "b", "--config", str(write_cli_config(certified_work)),
                 "--pretty", "--invocation-id", "caller_id", "--continue", "scur1.garbage"]) == 3
    captured = capsys.readouterr()
    assert captured.err.startswith("refused (permit-exceeded): no writer service")


def test_a_write_without_a_service_refuses_readably_under_pretty(certified_work, capsys):
    from science.cli import main

    assert main(["note", "--name", "n", "--body", "b", "--config", str(write_cli_config(certified_work)),
                 "--pretty", "--invocation-id", "caller_id"]) == 3
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == (
        "refused (permit-exceeded): no writer service; start one with: science serve\n  invocation caller_id\n")


def test_pretty_is_refused_in_handle_mode_on_the_protocol_envelope(tmp_path, capsys, monkeypatch):
    from science.cli import main

    monkeypatch.delenv("SCIENCE_CONFIG", raising=False)
    monkeypatch.setenv("VERIFIABLY_ENDPOINT", str(tmp_path / "endpoint"))
    monkeypatch.setenv("VERIFIABLY_TOKEN_FILE", str(tmp_path / "token"))
    assert main(["status", "--pretty"]) == 3
    captured = capsys.readouterr()
    assert captured.out == ""
    assert json.loads(captured.err)["refusal"]["code"] == "handle-mode"


@pytest.mark.parametrize("argv", [
    ["--pretty", "build"],
    ["--color", "always", "build"],
    ["--pretty", "writer", "status", "--config", "science.toml"],
    ["--pretty", "acquire", "status", "--set", "token"],
])
def test_the_options_are_usage_errors_on_a_command_that_prints_no_report(argv, capsys):
    from science.cli import main

    with pytest.raises(SystemExit) as caught:
        main(argv)
    assert caught.value.code == 2
    assert "report" in capsys.readouterr().err


def test_a_pretty_read_hands_the_dispatcher_its_presentation(certified_work, capsys, monkeypatch):
    import science.cli as cli
    from science.dispatch import Outcome
    from science.pretty import Presentation

    class Recording:
        def __init__(self, declarations, handlers, context, session=None, selection=None):
            pass

        def invoke(self, command, inputs, *, invocation_id=None, cursor=None, project=None, pretty=None):
            assert pretty == Presentation(width=100, color=False, truecolor=False)
            return Outcome("canonical", invocation_id, terminal_text="for a person\n")

    monkeypatch.setattr(cli, "Dispatcher", Recording)
    assert cli.main(["status", "--config", str(write_cli_config(certified_work)), "--pretty"]) == 0
    assert capsys.readouterr() == ("for a person\n", "")


def test_pretty_shows_the_project_overview_unless_full_is_asked(certified_work, capsys):
    from helpers.world import mint_project, open_rig
    from science.cli import main
    from science.config import load_config

    path = write_cli_config(certified_work)
    with open_rig(load_config(path), ("project", "project-select", "task")) as (dispatcher, _):
        migration = mint_project(dispatcher, "migration")
        dispatcher.invoke("project-select", {"target": "migration"})
        task = re.search(r"task:([0-9a-f]{32})\.([0-9a-f]{32})\.", dispatcher.invoke("task", {"name": "hold"}).text)
    hold = f"coord:{task.group(1)}/{task.group(2)}"
    show = ["project-show", "--project", "migration", "--config", str(path)]

    assert main([*show, "--pretty"]) == 0
    overview = capsys.readouterr().out
    assert overview.startswith(f"Project: migration\n")
    assert f"\nproject\n  address  {migration}\n  revised  " in overview
    assert "\nopen tasks\n  hold\n" in overview and "\nmore\n" in overview and "revision" not in overview
    # The project's own address is the one identifier a person is shown.
    assert hold not in overview and re.findall(r"[0-9a-f]{32}", overview) == [str(migration).removeprefix("coord:")]

    assert main([*show, "--pretty", "--full"]) == 0
    full = capsys.readouterr().out
    assert "\n  revision  " in full and "closed tasks: none\n" in full and "\nmore\n" not in full
    assert f"\nopen tasks\n  open: hold  {hold}\n" in full

    assert main(show) == 0
    canonical = capsys.readouterr().out
    assert "\n  revision: " in canonical and "more:" not in canonical
    assert main([*show, "--full"]) == 0
    assert capsys.readouterr().out == canonical

    assert main([*show, "--no-full"]) == 0
    assert "\nmore:\n  decisions: 0\n" in capsys.readouterr().out
