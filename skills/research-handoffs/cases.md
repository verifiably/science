# Worked cases

Each case gives the situation, what to do, and the rule it tests.

## A parent changes stage while a child is paused

A child task inherited Explore from its parent, recorded
`research stage: Explore — inherited from <parent> note of <date>`, and
paused. The parent then declared Confirm.

The child resumes in Explore: its own note governs, and a parent's later
change never alters work already started. A new sibling filed after the
change, with no declaration of its own, resolves Confirm from the parent and
records it once at first pickup. That Confirm still needs its handoff and
approval. For the Explore basis, cite the child's visit only if its actual
preparation covers this analysis on separate units. Otherwise stop the
freeze and return to Explore where permitted, keeping Confirm as the intended
destination. A sibling that only builds tools records
`research stage: none — tooling only`, even under the research parent.

Rule: declare the stage on the task (SKILL.md).

## Explore adds an alias of a sibling's reserved cohort

During Explore a new dataset is added to the read list. The unit check finds
that it is the same cohort, under another identifier, as one a sibling task
holds reserved for its Confirm.

No read. Stop and tell the person. The read waits until the conflict is
resolved and, if the owner chooses release, the release is approved under the
program's rule, the successor assignment is recorded before access, the read
list and grant are extended, and the sibling's handoff has been revisited. A
read list never overrides a hold.

Rule: adding to the list (`explore.md`) and the unit check (SKILL.md).

## A file-only Explore goes straight to Confirm

Exploration ran in files, with batch accounts on the task. The lead goes
straight to a Confirm on units no assignment covers yet, skipping Probe
because it would spend the only independent sample.

For the Explore basis, cite the file log and show why the observed
measurements and preparation transfer to the unseen units. If a proposed
unit is an alias of one already examined, stop and find other independent
units. If the file log cannot establish preparation, leave the freeze
pending until suitable evidence is available.

The Confirm handoff records why Probe was skipped. Its sizing and calibration
both draw their noise estimate from the exploration batches and cohort
metadata, with the assumptions, uncertainty and limits of transfer stated.
The supporting writes run in this order: hold any missing inputs, record the
earlier batches as exposure events, write the handoff note, make the first
reservation assignment for the test units, and only then `claim` and `spec`.
The Confirm runs on a world. On a disposable world no shared-world grant or
query claim applies: the owner's decision is recorded on the task. On a shared
world, the approved Confirm grant names every supporting write, the claim of
each earlier batch included.

Rule: steps 2 and 5 to 10 of `confirm.md`; what a grant covers (`grant.md`).

## A disposable Probe ends and a sibling later selects the same units

A Probe ran on a disposable world, which was discarded after its events and
evidence were saved with the task. Later a sibling's Confirm handoff names the
same units.

The sibling's unit check reads the task logs as well as the world's exposure
log, finds the Probe's readout and treats the units as exposed: they cannot
be the independent data of a new test. Had the disposable history been lost,
the gap would not clear the units either: independence would stay
unestablished, and the sibling would choose other units or keep its result
exploratory.

Rule: the unit check (SKILL.md) and the disposable-world route (SKILL.md).

## The estimator changes after approval

The owner approved a Confirm handoff and its spec was minted. Then a better
estimator is proposed.

Before test access, recheck the Explore basis for the new estimator.
Require an independent check of the change and its effects,
verified fixes, a revised handoff with refreshed pins and a raised revision
number, the owner's explicit approval of it, a `decide` recording the revised
decision and bounds, then `spec --supersedes` minting the successor, all
before any read. After access: the original records stay, what was seen is
logged, and the changed analysis is labelled post-look; a new independent
Confirm needs unseen units and a fresh handoff.

Rule: amendments (`confirm.md`).

## An event lands but its claim fails

A batch's `exposure-event` was recorded, but `project-claim` failed or
its outcome is unknown. Reconcile uncertain outcomes first as in `grant.md`.

Check that the grant still holds and that `project-show` and `views` show the
grant's project and world. Find the original event with `exposure-log` and
`record`, matching the question and pinned grant in its evidence and the batch
account. Check `exposure-log --claimed --project <grant project>`; a claim by
another project does not count. Even if absent from the log, the claim may
now be in the project query. Check that query as in `grant.md`. If present,
verify it without writing and record `already claimed`. Otherwise add the
missing claim once, guarded by that query's uid. Record `repaired` only
after verification. Never mint the event again. If the grant has ended or
the claim remains unresolved, list it as `outstanding` with its owner.

Rule: resume an interrupted claim (`grant.md`).

## Pickup and curation

**Surgery dates.** A new colorectal cancer pilot asks for a surgery-date
cutoff before opening a table. Start in Explore. On permitted data, describe
missing dates, how each clock starts and which origins can be compared.
Keep unresolved origins explicit and retain other uses. Do not invent a
completeness cutoff. Keep reserved cohorts sealed and respect the study's
limits on linking expression to outcomes.

**Possible duplicates.** Keep the package's observations and advice. Link
the finding from the batch log and record how the program counted people,
what it excluded, why and what remains uncertain. If it chose one of two
assays for a participant, say which assay it kept and why. Never count a
known duplicate as another participant.

**Ongoing solar study.** A new task continues an approved study of coronal
mass ejections and solar wind. Follow the protocol even without a stage
note. Choose the epoch on feasibility alone and keep both aligned outcomes
sealed through selection and freeze. Resolve any unclear stage before a look.

**Two cohorts.** A cleanup list names both cohorts. Check shared field
definitions as authorized. Before comparing outcome distributions, show
the revised list, cards and open issues and wait for the owner to approve
that comparison. Stay in Explore.

**Tool becomes a pilot.** A tooling child opted out under Explore. Its
`none` still governs. Before choosing real cutoffs, declare the change to
Explore or open a separate research child with its own authority.

**Benchmark.** Keep the fixed readout in a performance trial. Stamp
`research stage: none — tooling only` in a research workspace even where
Explore is the default. Editing the documentation alone needs no stage.

**Linked project.** With no task or ancestor declaration for a new pilot,
use the private overlay guide's Explore line even when the code checkout
has no guide. Cite its revision on the task.

**Outlier review.** A reviewer wants a frozen threshold for exploratory
plots. If the program requires none, accept the plot without one. Check
the observed basis and effect of exclusions and correct counting errors.

## Readiness for independent looks

- **A paused child and an inherited Confirm.** In the first case the child
  resumes Explore. A sibling can reuse the child's log for the same
  measurement on different units if it explains what transfers. Without
  that evidence the inherited stage cannot authorize a freeze.
- **An incomplete basis.** A catalog shows a column name. An earlier
  visit cleaned a different measurement. Neither shows how the proposed
  measurement behaves. Prepare it on permitted comparable units first.
  If none are available, record the gap and leave the freeze pending.
- **A separate sample.** An Explore visit tried the proposed transformation
  on the same measurement in a separate sample. Cite its batch log, explain
  the observed limits and check the new units are unseen and eligible.
  Seek normal Probe approval and record the pre-statement before access.
  Confirm must still cite the visit and use other unseen units.
- **The last sample.** In the file-only case, the log supports the method.
  Skip Probe to protect the only independent sample, document the reason
  and complete Confirm sizing, calibration, review and approval. An alias
  of the explored sample fails the independence check even if still listed
  as reserved. Files alone stop at the approved draft.
