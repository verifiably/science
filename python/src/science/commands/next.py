"""next: the derived work queue, computed at read time."""
from __future__ import annotations

from beliefs import stored
from beliefs.admission import Admitted, admit
from beliefs.dataset import Held, admission_state
from beliefs.errors import InputOutsideCorpus

from science.acceptance import acceptance_inputs, counts
from science.coordination import live_selection, selected_project
from science.holdings import dataset_at
from science.refusal import Refusal, Refused
from science.report import Heading, KeyVals, Report
from science.world_belief import EPOCH_CODES

CLASSES = ("ready", "not-ready", "assessed-unevaluated", "assessed-not-admitted", "admitted")


def _targeting_specs(mounts, proposition):
    """Every session corpus's specs targeting `proposition`, each decoded under
    its holder's profile."""
    return [spec for mount in mounts for node in mount.view.iter_stored() if node.kind == "analysis-spec"
            for spec in (stored.analysis_spec_value(node, profile=mount.profile),) if spec.target == proposition]


def _assessed(ctx, mounts, proposition) -> bool:
    """Whether an assessment the reader's accept policy counts assesses `proposition`: an assessment belief
    never reads leaves the proposition as unassessed as it finds it."""
    inputs = acceptance_inputs(ctx)
    return any(node.kind == "assessment" and counts(inputs, mount.corpus_id, node.id)
               and stored.assessment_value(node, profile=mount.profile).proposition == proposition
               for mount in mounts for node in mount.view.iter_stored())


def _inputs_held(ctx, mounts, spec) -> bool:
    observations = ctx.observations()
    views = tuple((mount.corpus_id, mount.view) for mount in mounts)
    for role in spec.input_roles:
        # One world record, in whichever mount declared it.
        found = dataset_at(views, role.dataset)
        if found is None:
            return False
        _, node = found
        if not isinstance(admission_state(stored.dataset_declaration(node), observations.get(role.dataset, ())), Held):
            return False
    return True


def _classify(ctx, proposition: str) -> tuple[str, str | None, tuple[str, ...]]:
    """The class rule, and the reason an assessed row is unevaluated.
    A mounted session scans every session corpus and judges
    admission at the current epoch. Without read mounts the rule is today's,
    over the proposition's own corpus."""
    holder = ctx.mount_holding(proposition)  # refuses an absent proposition or differing copies
    mounts = ctx.session_mounts() if ctx.has_read_mounts() else (holder,)
    if not _assessed(ctx, mounts, proposition):
        everywhere = ctx.mounts()
        held = any(_inputs_held(ctx, everywhere, spec) for spec in _targeting_specs(mounts, proposition))
        return ("ready" if held else "not-ready"), None, ()
    try:
        discovered = ctx.claim_view(proposition)
        keys = tuple(sorted(discovered.beliefs))
        if len(keys) > 1:
            return "assessed-unevaluated", "multiple-assessed-propositions", keys
        if not keys:
            if discovered.claim_answer is not None and discovered.claim_answer.reason.startswith(("unavailable-", "input-outside-corpus")):
                return "assessed-unevaluated", discovered.claim_answer.reason, ()
            return "assessed-not-admitted", None, ()
        inputs = ctx.gather_inputs(proposition, key=keys[0])
    except Refused as caught:
        if caught.refusal.code in EPOCH_CODES:
            return "assessed-unevaluated", caught.refusal.code, ()
        raise
    except InputOutsideCorpus:
        # Cross-corpus evidence read where the session has no read mounts
        # cannot see the lineage through the corpus-local read.
        return "assessed-unevaluated", "input-outside-corpus", ()
    observations = ctx.evaluation_observations(proposition)
    for assessment in inputs.assessments:
        run = inputs.runs.get(assessment.run)
        if run is not None and isinstance(admit(assessment, run, observations, inputs.verifications, inputs.dependencies), Admitted):
            return "admitted", None, ()
    return "assessed-not-admitted", None, ()


def classify(ctx, proposition: str) -> str:
    return _classify(ctx, proposition)[0]


def _selection_pairs(selection, project, live) -> tuple:
    """What the rows were read through: the project's pinned address and name,
    and the live capture's completeness and stamp."""
    pairs = [
        ("project", str(selection.pinned(project.uid))),
        ("name", project.title),
        ("complete", "true" if live.complete else "false"),
        ("absent", ", ".join(live.absent) or "none"),
        ("world", live.stamp.world_id),
    ]
    pairs += [(f"corpus {corpus_id}", state) for corpus_id, state in live.stamp.coverage]
    return tuple(pairs)


def _unmounted_corpora(world) -> list[str]:
    """The live admitted corpora with no configured carrier, from the world's
    own registry and status: what `corpus_roots` leaves unmounted."""
    admitted = sorted({record.corpus_id for record in world.registry().admissions})
    return [corpus_id for corpus_id in admitted
            if (status := world.status(corpus_id)).live and not status.present]


def _unmounted(ctx, refs) -> Refused:
    corpora = _unmounted_corpora(ctx.world)
    where = f"; the world admits {', '.join(corpora)}, which corpus_roots does not mount" if corpora else ""
    return Refused(Refusal("invalid-input",
                           f"the selection names {', '.join(refs)}, which no corpus in corpus_roots holds{where}"))


def _capture(ctx, project):
    """The live selection. The capture reads the world through the configured
    roots, so an address in an admitted corpus `corpus_roots` does not mount is
    unknown to it: that refusal is the configuration's, and says so.
    Every other kernel refusal passes through."""
    try:
        return live_selection(ctx, project)
    except Refused as caught:
        data = caught.refusal.data
        if (caught.refusal.code == "kernel-refused" and data.get("kind") == "SelectionRefused"
                and data.get("reason") == "address-unknown" and _unmounted_corpora(ctx.world)):
            raise _unmounted(ctx, data["refs"]) from None
        raise


def handle(ctx, *, limit=None) -> Report:
    project = selected_project(ctx)
    blocks: list = [Heading("Next")]
    if project is None:
        nodes = {node.id: node for mount in ctx.mounts() for node in mount.view.iter_stored()
                 if node.kind == "proposition"}.values()
    else:
        # The project's query, denoted over the world as it stands: no epoch
        # mediates seeing a proposition just minted.
        live = _capture(ctx, project)
        # Opened after the capture, never before it: a read view indexes the
        # corpus as it stood when it was opened, so an earlier one would not hold
        # a proposition minted in between, and its row would vanish under
        # `complete: true`.
        mounts = ctx.mounts()
        unmounted = [ref for ref in live.selected if not any(m.view.holds(ref) for m in mounts)]
        if unmounted:
            # A capture naming a record no mounted corpus holds (one wider than
            # corpus_roots, or a view opened short of it) leaves a row this
            # read cannot classify: refused by name, never dropped.
            raise _unmounted(ctx, unmounted)
        blocks.append(KeyVals("selection", _selection_pairs(ctx.selection, project, live)))
        # A selected record that is not a proposition is not a row.
        nodes = [node for node in (next(m.view.get(ref) for m in mounts if m.view.holds(ref))
                                   for ref in live.selected) if node.kind == "proposition"]
    rows = sorted((CLASSES.index(cls), node.id, stored.display_statement(node) or node.title, reason, keys)
                  for node in nodes for cls, reason, keys in (_classify(ctx, node.id),))
    shown = rows[: (limit or 10)]
    blocks.append(KeyVals("propositions",
                          tuple((pid, f"{CLASSES[c]} ({reason}): {statement}" + (f"; keys: {', '.join(keys)}; inspect science belief --proposition {pid} --key <key>" if keys else "") if reason
                                 else f"{CLASSES[c]}: {statement}") for c, pid, statement, reason, keys in shown)
                          or (("none", "no propositions"),), omitted=len(rows) - len(shown)))
    return tuple(blocks)
