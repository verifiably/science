"""Declared host-path inputs shared by CLI caller resolution, dispatch validation, and run capture."""
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from types import MappingProxyType

from science.refusal import Refusal, Refused

__all__ = [
    "CALLER_PATH_INPUTS",
    "HOST_PATH_INPUTS",
    "RUN_CAPTURE_INPUTS",
    "PathInputSpec",
    "require_absolute_paths",
    "resolve_caller_paths",
]


@dataclass(frozen=True)
class PathInputSpec:
    """Contract for a command's host filesystem path input(s)."""
    fields: tuple[str, ...]
    caller_relative: bool = True
    run_capture: bool = False


HOST_PATH_INPUTS: Mapping[str, PathInputSpec] = MappingProxyType({
    "acquire-import": PathInputSpec(("log", "members", "journals")),
    "dataset": PathInputSpec(("path",), run_capture=True),
    "derive": PathInputSpec(("code",), run_capture=True),
    "exposure-event": PathInputSpec(("payload",), run_capture=True),
    "fetch": PathInputSpec(("source",), caller_relative=False, run_capture=True),
    "publish": PathInputSpec(("to",), caller_relative=False),
    "publish-preview": PathInputSpec(("to",), caller_relative=False),
    "reservation-assignment": PathInputSpec(("payload",), run_capture=True),
    "reservation-statement": PathInputSpec(("check",)),
    "run": PathInputSpec(("code",), run_capture=True),
    "spec": PathInputSpec(("estimand",), run_capture=True),
    "verify": PathInputSpec(("code",), run_capture=True),
})

CALLER_PATH_INPUTS: Mapping[str, tuple[str, ...]] = MappingProxyType({
    command: spec.fields
    for command, spec in HOST_PATH_INPUTS.items()
    if spec.caller_relative
})

RUN_CAPTURE_INPUTS: Mapping[str, str] = MappingProxyType({
    command: field
    for command, spec in HOST_PATH_INPUTS.items()
    if spec.run_capture
    for (field,) in (spec.fields,)
})


def resolve_caller_paths(command: str, inputs: Mapping[str, object]) -> dict[str, object]:
    """Resolve CLI caller-relative host paths against cwd without following symlinks or expanding ''."""
    resolved = dict(inputs)
    for key in CALLER_PATH_INPUTS.get(command, ()):
        value = resolved.get(key)
        if isinstance(value, str) and value:
            resolved[key] = str(Path(value).absolute())
    return resolved


def require_absolute_paths(command: str, inputs: Mapping[str, object]) -> None:
    """Refuse relative or NUL-bearing host paths for commands without URL alternatives."""
    for key in CALLER_PATH_INPUTS.get(command, ()):
        if key not in inputs:
            continue
        value = inputs[key]
        if not isinstance(value, str) or "\x00" in value or not Path(value).is_absolute():
            raise Refused(Refusal(
                "invalid-input",
                f"{key} {value!r} is not an absolute path",
                {"field": key},
            ))
