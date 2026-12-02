"""views: the shared views a selected project shows and why, every standing view with
nothing selected, or (`--of`) the projects that show one view."""
from __future__ import annotations

from science.coordination import kind_at, parse_unpinned, selected_project, tip_nodes
from science.placement import CAPTURE_KINDS, SAMPLE_SIZE, SHARED_KINDS, Forward, Reverse, ViewRow, forward, reverse
from science.refusal import Refusal, Refused
from science.report import Heading, KeyVals, Report, Text

__all__ = ["forward_sections", "handle", "label", "stamp_pairs"]


def _refuse(message: str, **data):
    raise Refused(Refusal("invalid-input", message, data))


def label(tips) -> str:
    """A row's name at the revision it was read: `name @uid`, or every tip of a divergent one."""
    if not tips:
        return "no standing revision"
    if len(tips) > 1:
        return "divergent: " + "; ".join(f"{name} @{uid}" for uid, name in tips)
    ((uid, name),) = tips
    return f"{name} @{uid}"


def stamp_pairs(capture) -> tuple[tuple[str, str], ...]:
    """What every row was read at: the capture's completeness and its stamp."""
    stamp = capture.stamp
    pairs = [("complete", "true" if capture.complete else "false"),
             ("absent", ", ".join(stamp.absent) or "none"),
             ("world", stamp.world_id)]
    pairs += [(f"mounted {corpus_id}", state) for corpus_id, state in stamp.mounted]
    pairs += [(f"live {corpus_id}", state) for corpus_id, state in stamp.live]
    return tuple(pairs)


def _witnesses(pair) -> str:
    shown = ", ".join(pair.sample)
    more = ", …" if len(pair.witnesses) > SAMPLE_SIZE else ""
    return f"{len(pair.witnesses)} shared: {shown}{more}"


def _refusals(side) -> str:
    return "; ".join(f"@{r.uid} refused ({r.reason}{': ' + ', '.join(r.refs) if r.refs else ''})"
                     for r in side.refusals)


def forward_sections(listing: Forward) -> list[KeyVals]:
    """The forward read's sections, each row once per §6.3's table, by kind then name."""
    shown, unevaluated, undetermined, lapsed = [], [], [], []
    for row in sorted(listing.rows, key=lambda row: (SHARED_KINDS.index(row.kind), label(row.tips), str(row.address))):
        pair, entry = row.pair, f"{row.kind} {label(row.tips)}{_forked(row)}"
        assert pair is not None
        if pair.overlap == "yes":
            shown.append((str(row.address), f"{entry} — {_witnesses(pair)}"))
        elif pair.effect == "in-effect":
            shown.append((str(row.address), f"{entry} — included"))
        if row.side.refusals:
            note = {"undetermined-refused": "; the project includes it",
                    "lapsed": "; its inclusion has lapsed"}.get(pair.effect, "")
            unevaluated.append((str(row.address), f"{entry} — {_refusals(row.side)}{note}"))
        elif pair.effect == "undetermined-incomplete":
            undetermined.append((str(row.address), f"{entry} — included; effect undetermined, the capture is incomplete"))
        if pair.effect == "lapsed" and pair.overlap == "no":
            lapsed.append((str(row.address), f"{entry} — its subject now lies outside the project's region"))
    sections = [KeyVals(title, tuple(rows)) for title, rows in
                (("shown", shown), ("unevaluated", unevaluated), ("effect undetermined", undetermined),
                 ("lapsed inclusions", lapsed)) if rows]
    if listing.unresolved:
        sections.append(KeyVals("unresolved inclusions", tuple(
            (item.target, f"included by {item.address}; no standing view at the target")
            for item in sorted(listing.unresolved, key=lambda item: item.target))))
    return sections


def _forward(ctx, project, kinds) -> Report:
    capture = ctx.coordination_capture(CAPTURE_KINDS)
    listing = forward(capture, ctx.selection, kinds)
    uid, name = listing.project
    blocks: list = [Heading("Views"),
                    KeyVals("selection", (("project", str(ctx.selection.pinned(uid))), ("name", name),
                                          *stamp_pairs(capture)))]
    sections = forward_sections(listing)
    return tuple(blocks + sections) if sections else (*blocks, Text("No shared view shows under this project."))


_NO_SELECTION = ("No project is selected, so every standing view is listed without reasons. "
                 "Select one with `project-select`, or name one with `--project`, to see which views it shows.")


def _unselected(ctx, kinds) -> Report:
    """Coordination state alone: no capture, no query evaluation, no reasons."""
    resolver = ctx.coordination()
    rows = []
    for kind in kinds:
        for address, resolved in resolver.standing(kind).items():
            tips = tuple((node.uid, node.title) for node in tip_nodes(resolver, resolved))
            rows.append((SHARED_KINDS.index(kind), label(tips), str(address), kind))
    notice = Text(_NO_SELECTION)
    if not rows:
        return (Heading("Views"), notice, Text("No shared views stand in the configured corpora."))
    return (Heading("Views"), notice, KeyVals("views", tuple((address, f"{kind} {name}")
                                                             for _, name, address, kind in sorted(rows))))


def _forked(row: ViewRow) -> str:
    return " (inclusion divergent)" if row.inclusion_divergent else ""


def _project_entry(row: ViewRow) -> str:
    return f"project {label(row.tips)}{_forked(row)}"


def _reverse_sections(listing: Reverse) -> list[KeyVals]:
    shows, included, undetermined, effect, lapsed = [], [], [], [], []
    for row in sorted(listing.rows, key=lambda row: (label(row.tips), str(row.address))):
        pair, entry = row.pair, _project_entry(row)
        assert pair is not None
        if pair.overlap == "yes":
            shows.append((str(row.address), f"{entry} — {_witnesses(pair)}"))
        elif pair.effect == "in-effect":
            included.append((str(row.address), f"{entry} — included"))
        elif pair.effect == "undetermined-incomplete":
            effect.append((str(row.address), f"{entry} — includes it; effect undetermined, the capture is incomplete"))
        elif pair.effect == "lapsed" and pair.shows == "no":
            lapsed.append((str(row.address), f"{entry} — its inclusion has lapsed"))
        if row.side.refusals or pair.shows == "undetermined" and pair.effect != "undetermined-incomplete":
            reason = _refusals(row.side) or _refusals(listing.view.side)
            note = {"undetermined-refused": "; includes the view", "lapsed": "; its inclusion has lapsed",
                    "in-effect": "; includes the view, in effect"}.get(pair.effect, "")
            undetermined.append((str(row.address), f"{entry} — {reason}{note}"))
    return [KeyVals(title, tuple(rows)) for title, rows in
            (("shows", shows), ("included", included), ("effect undetermined", effect),
             ("lapsed inclusions", lapsed), ("undetermined", undetermined)) if rows]


def _reverse(ctx, of, kind) -> Report:
    address = parse_unpinned(of)
    found = kind_at(ctx, address)
    if found is None:
        _refuse(f"{address} names no standing coordination record in the configured corpora", reason="unresolved")
    if found not in SHARED_KINDS:
        _refuse(f"{address} is a {found}; `views --of` takes a question, hypothesis, topic or theme",
                reason="not-a-view", kind=found)
    if kind is not None and kind != found:
        _refuse(f"{address} is a {found}, not a {kind}", reason="kind-mismatch", kind=found)
    capture = ctx.coordination_capture(CAPTURE_KINDS)
    listing = reverse(capture, address)
    view = listing.view
    pairs = [("address", str(address)), ("kind", view.kind), ("name", label(view.tips))]
    if view.side.refusals:
        pairs.append(("refused tips", _refusals(view.side)))
    pairs += [("examined", f"{len(listing.rows)} standing projects"), *stamp_pairs(capture)]
    blocks: list = [Heading(f"Projects showing {address}"), KeyVals("view", tuple(pairs))]
    sections = _reverse_sections(listing)
    if not sections:
        blocks.append(Text("No standing project shows this view."))
    return tuple(blocks + sections)


def handle(ctx, *, kind=None, of=None) -> Report:
    if kind is not None and kind not in SHARED_KINDS:
        _refuse(f"--kind takes one of {', '.join(SHARED_KINDS)}", reason="kind")
    if of is not None:
        return _reverse(ctx, of, kind)
    kinds = SHARED_KINDS if kind is None else (kind,)
    project = selected_project(ctx)
    if project is None:
        return _unselected(ctx, kinds)
    return _forward(ctx, project, kinds)
