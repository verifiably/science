"""The `bin/science` launcher: the installed command from any directory."""
from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

LAUNCHER = Path(__file__).resolve().parents[2] / "bin" / "science"


def _checkout(tmp_path: Path, *, with_environment: bool) -> Path:
    """A stand-in checkout holding the real launcher and, optionally, a fake entry point."""
    checkout = tmp_path / "checkout"
    (checkout / "bin").mkdir(parents=True)
    shutil.copy(LAUNCHER, checkout / "bin" / "science")
    if with_environment:
        entry = checkout / "python" / ".venv" / "bin" / "science"
        entry.parent.mkdir(parents=True)
        entry.write_text('#!/bin/sh\nprintf "entry %s\\n" "$PWD" "$@"\n')
        entry.chmod(0o755)
    return checkout


def _run_installed(tmp_path: Path, checkout: Path, *args: str) -> subprocess.CompletedProcess[str]:
    """Run the launcher through a link on PATH, from a directory outside the checkout."""
    home = tmp_path / "home"
    installed = home / ".local" / "bin"
    installed.mkdir(parents=True)
    (installed / "science").symlink_to(checkout / "bin" / "science")
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    return subprocess.run(
        ["science", *args], cwd=elsewhere, capture_output=True, text=True, check=False,
        env={"PATH": f"{installed}:/usr/bin:/bin", "HOME": str(home)},
    )


def test_launcher_runs_the_checkout_entry_point_from_another_directory(tmp_path):
    checkout = _checkout(tmp_path, with_environment=True)

    result = _run_installed(tmp_path, checkout, "status", "--config", "a b.toml")

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        f"entry {tmp_path / 'elsewhere'}", "entry status", "entry --config", "entry a b.toml",
    ]


def test_launcher_names_the_remedy_when_the_environment_is_absent(tmp_path):
    checkout = _checkout(tmp_path, with_environment=False)

    result = _run_installed(tmp_path, checkout, "status")

    assert result.returncode == 127
    assert result.stdout == ""
    assert "uv sync --frozen" in result.stderr
    assert str(checkout / "python") in result.stderr
