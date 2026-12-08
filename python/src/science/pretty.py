"""Text for a person: a whole report laid out for a terminal, with decoration added last.

Pretty output is presentation only. It carries no budget, cursor or digest and is never
evidence; the canonical report in `science.report` and `science.render` stays the wire.
Layout and colour precedence follow ops `docs/cli-conventions.md`; the status roles come
from hq's palette, kept byte-identical at `tools/palette.toml`."""
from __future__ import annotations

import json
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from functools import cache
from typing import Any

from science.loader import REPO_ROOT
from science.render import display_cells, omitted_line
from science.report import (
    ArtifactBlock, ConfirmationBlock, Finding, Heading, KeyVals, PinBlock, RecordBlock, Report, SelectionBlock, Text,
    evidence_block_rows,
)

__all__ = ["COLOR_CHOICES", "Presentation", "color_enabled", "envelope_text", "render_pretty", "restyle_text"]

COLOR_CHOICES = ("auto", "always", "never")
_PALETTE_PATH = REPO_ROOT / "tools" / "palette.toml"
_PALETTE_VERSION = 1
_HEADING_SGR = "1"
# A word that carries a 32-hex run: a uid, a coordination address, a stored id, a digest.
_IDENTIFIER = re.compile(r"\S*[0-9a-f]{32}\S*")
_COUNT = re.compile(r"-?\d[\d,.]*")
_CONTINUATION = "      "

# A physical line and the role that paints all of it; None paints only its identifiers.
_Line = tuple[str, str | None]


@dataclass(frozen=True)
class Presentation:
    """How one stream is shown: its usable width in display cells, whether to paint, and
    whether rows a handler marked `named` keep their identifiers beside the name."""
    width: int = 100
    color: bool = False
    truecolor: bool = False
    identifiers: bool = True


def color_enabled(flag: str | None, environ: Mapping[str, str], *, isatty: bool) -> bool:
    """Whether to paint, by the shared precedence: an explicit `always` or `never` wins, a
    nonempty `NO_COLOR` then suppresses, and otherwise `SCIENCE_COLOR` and the `never`
    default decide, with `auto` painting only on a terminal."""
    setting = environ.get("SCIENCE_COLOR") or "never"
    if setting not in COLOR_CHOICES:
        raise ValueError(f"SCIENCE_COLOR must be one of {', '.join(COLOR_CHOICES)}, not {setting!r}")
    if flag in ("always", "never"):
        return flag == "always"
    if environ.get("NO_COLOR"):
        return False
    choice = flag or setting
    return choice == "always" or (choice == "auto" and isatty)


@cache
def _roles() -> Mapping[str, Mapping[str, Any]]:
    with _PALETTE_PATH.open("rb") as stream:
        palette = tomllib.load(stream)
    if palette.get("version") != _PALETTE_VERSION:
        raise ValueError(f"{_PALETTE_PATH}: unsupported palette version {palette.get('version')!r}")
    return palette["role"]


def _sgr(role: str, truecolor: bool) -> str:
    if role == "heading":
        return _HEADING_SGR
    entry = _roles()[role]
    codes = [entry["sgr"]] if entry["sgr"] else []
    if truecolor and "rgb" in entry:
        codes.append("38;2;" + ";".join(str(int(entry["rgb"][index:index + 2], 16)) for index in (1, 3, 5)))
    elif "xterm" in entry:
        codes.append(f"38;5;{entry['xterm']}")
    return ";".join(codes)


def _paint(text: str, role: str, presentation: Presentation) -> str:
    if not presentation.color or not text:
        return text
    return f"\x1b[{_sgr(role, presentation.truecolor)}m{text}\x1b[0m"


def _decorate(line: str, role: str | None, presentation: Presentation) -> str:
    if not presentation.color:
        return line
    if role is None:
        return _IDENTIFIER.sub(lambda match: _paint(match.group(), "muted", presentation), line)
    body = line.lstrip(" ")
    return line[:len(line) - len(body)] + _paint(body, role, presentation)


def _wrap(text: str, width: int, first: str, rest: str) -> list[str]:
    """`text` behind `first`, whole when it fits; otherwise broken between words with
    `rest` before each continuation. A word wider than the line overflows intact."""
    if display_cells(first + text) <= width:
        return [first + text]
    lines, pending, indent = [], "", first
    for word in text.split():
        joined = f"{pending} {word}" if pending else word
        if pending and display_cells(indent + joined) > width:
            lines.append(indent + pending)
            pending, indent = word, rest
        else:
            pending = joined
    if pending or not lines:
        lines.append(indent + pending)
    return lines


def _labelled(label: str, value: str, width: int) -> list[str]:
    """A single row when it fits, else the label with its value continued beneath it."""
    row = f"{label}  {value}"
    if display_cells(row) <= width:
        return [row]
    return [label.rstrip(), *_wrap(value, width, _CONTINUATION, _CONTINUATION)]


def _named_rows(pairs: tuple[tuple[str, str], ...], width: int, identifiers: bool) -> list[str]:
    """Rows a handler marked `named`: the name each value leads with comes first and the
    address follows it. A value's own identifier joins the address when it carries exactly
    one; a value with several stays whole, so none is parted from what it qualifies.
    Without `identifiers` a row is its name alone, and only a value with several keeps them."""
    split = []
    for key, value in pairs:
        words = value.split()
        carried = [word for word in words if _IDENTIFIER.fullmatch(word)]
        if len(carried) == 1:
            split.append((" ".join(word for word in words if word != carried[0]), f"{key} {carried[0]}"))
        else:
            split.append((value, key))
    if not identifiers:
        return [row for label, address in split for row in _wrap(label or address, width, "  ", _CONTINUATION)]
    label_width = max(display_cells(label) for label, _ in split)
    rows = [f"  {label}{' ' * (label_width - display_cells(label))}  {identifiers}" if label else f"  {identifiers}"
            for label, identifiers in split]
    if all(display_cells(row) <= width for row in rows):
        return rows
    return [line for label, identifiers in split
            for line in ((f"  {label}", _CONTINUATION + identifiers) if label else (f"  {identifiers}",))]


def _keyvals(block: KeyVals, findings: Mapping[str, list[Finding]], presentation: Presentation) -> list[_Line]:
    pairs, width = block.pairs, presentation.width
    lines: list[_Line] = []
    if block.named and pairs:
        lines += [(row, None) for row in _named_rows(pairs, width, presentation.identifiers)]
    else:
        key_width = max((display_cells(key) for key, _ in pairs), default=0)
        value_width = max((display_cells(value) for _, value in pairs), default=0)
        counts = bool(pairs) and all(_COUNT.fullmatch(value) for _, value in pairs)
        for key, value in pairs:
            label = f"  {key}{' ' * (key_width - display_cells(key))}"
            shown = " " * (value_width - display_cells(value)) + value if counts else value
            lines += [(row, None) for row in _labelled(label, shown, width)]
            for finding in findings.get(key, ()) if block.title == "corpora" else ():
                lines += [(row, "caution") for row in _wrap(f"! {finding.text}", width, "    ", _CONTINUATION)]
    if block.omitted:
        lines.append(("  " + omitted_line(block.omitted), "muted"))
    return lines


def _record(block: RecordBlock, width: int) -> list[_Line]:
    lines: list[_Line] = [(row, "heading") for row in _wrap(f"[{block.kind}] {block.title}", width, "", "  ")]
    identity = f"  {block.record_id}  uid={block.uid}"
    lines += [(identity, None)] if display_cells(identity) <= width else [
        (f"  {block.record_id}", None), (f"  uid={block.uid}", None)]
    return lines + [(row, None) for detail in block.detail for row in _wrap(detail, width, "  ", _CONTINUATION)]


def _pin(block: PinBlock, width: int) -> list[_Line]:
    facts = (("marker", block.marker), ("artifact", block.artifact), ("world", block.world), ("view", block.view),
             ("source", block.source), ("location", block.location), ("verdict", block.verdict))
    name_width = max(len(name) for name, _ in facts)
    lines: list[_Line] = [(f"[pin] {block.corpus_id} {block.transition}", "heading")]
    lines += [(row, None) for name, value in facts for row in _labelled(f"  {name:<{name_width}}", value, width)]
    if block.transition == "mounted":
        # A session's mounts are fixed at open.
        lines += [(row, None) for row in _wrap("takes effect at the next session open", width, "  ", "  ")]
    return lines


def _lines(report: Report, presentation: Presentation) -> list[_Line]:
    width = presentation.width
    findings: dict[str, list[Finding]] = {}
    for block in report:
        if isinstance(block, Finding) and block.corpus_id is not None:
            findings.setdefault(block.corpus_id, []).append(block)
    lines: list[_Line] = []
    placed: set[str] = set()
    heading = None  # the text of the heading directly above this block, if one is
    for block in report:
        match block:
            case Heading(text):
                lines += ([("", None)] if lines else []) + [(row, "heading") for row in _wrap(text, width, "", "")]
            case KeyVals(title):
                if heading is None or heading.casefold() != title.casefold():
                    lines += ([("", None)] if lines and heading is None else []) + [(title, "heading")]
                lines += _keyvals(block, findings, presentation)
                if title == "corpora" and not block.named:  # only plain rows carry their findings
                    placed.update(key for key, _ in block.pairs)
            case Finding(text, corpus_id):
                if corpus_id not in placed:
                    lines += [(row, "caution") for row in _wrap(f"! {text}", width, "", "  ")]
            case RecordBlock():
                lines += _record(block, width)
            case Text(text):
                # Text can be a stored document: its own lines are its format, so none is reflowed.
                lines += [(row, None) for row in text.removesuffix("\n").split("\n")]
            case SelectionBlock(None, _):
                lines.append(("selected  none", None))
            case SelectionBlock(address, name):
                lines += [(row, None) for row in _labelled("selected", str(name), width)] + [(f"  {address}", None)]
            case PinBlock():
                lines += _pin(block, width)
            case ArtifactBlock() | ConfirmationBlock():
                title, evidence = evidence_block_rows(block)
                lines += [(row, "heading") for row in _wrap(title, width, "", "  ")]
                lines += [(row, None) for key, value in evidence for row in _labelled(f"  {key}", value, width)]
            case _:
                raise TypeError(f"not a block: {block!r}")
        heading = block.text if isinstance(block, Heading) else None
    return lines


def render_pretty(report: Report, presentation: Presentation) -> str:
    """The whole report for a person. Stripping the decoration from a painted rendering
    gives the unpainted one, cell for cell."""
    return "".join(_decorate(line, role, presentation) + "\n" for line, role in _lines(report, presentation))


def restyle_text(text: str, presentation: Presentation) -> str:
    """Canonical report text whose blocks did not reach this process: its bytes, with
    identifiers muted when painting."""
    return "".join(_decorate(line, None, presentation) for line in text.splitlines(keepends=True))


def envelope_text(payload: Mapping[str, object], presentation: Presentation, *, show_invocation: bool) -> str:
    """The invocation envelope as text: a refusal or error as a sentence led by its code,
    its detail beneath it, and the invocation id when it failed or when asked."""
    lines: list[_Line] = []
    failure = payload.get("refusal") or payload.get("error")
    if isinstance(failure, Mapping):
        word = "refused" if "refusal" in payload else "error"
        lines.append((f"{word} ({failure['code']}):", "alert"))
        for key, value in sorted(dict(failure.get("data") or {}).items()):
            lines.append((f"  {key}: {value if isinstance(value, str) else json.dumps(value)}", None))
    indent = "  " if lines else ""
    if "invocation_id" in payload and (lines or show_invocation):
        lines.append((f"{indent}invocation {payload['invocation_id']}", "muted"))
    if "workflow_environment" in payload:
        lines.append((f"{indent}workflow environment {payload['workflow_environment']}", None))
    out = [_decorate(line, role, presentation) for line, role in lines]
    if isinstance(failure, Mapping):
        out[0] += f" {failure['message']}"
    return "".join(line + "\n" for line in out)
